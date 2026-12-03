"""Plaid account balance refresh, incremental /transactions/sync, and PDF-overlap authority."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, BalanceSnapshot, Category, InstitutionConnection, Transaction
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.services.plaid_config import PlaidItemLoginRequired, PlaidTransport, _resolve_category, _to_minor
from app.services.statement_scanner import is_balance_or_summary_row, suggest_category
from app.services.transfer_matcher import tx_texts_match


def sync_plaid_accounts(
    *,
    db: Session,
    ctx: ViewerContext,
    transport: PlaidTransport,
    creds: dict[str, Any],
    access_token: str,
    conn: InstitutionConnection,
    now_iso: str,
    today_dt: date,
) -> tuple[dict[str, Account], int]:
    """Fetch /accounts/get, reconcile linked accounts, and update balances + today's snapshot."""
    acct_res = transport.post_json(
        creds["env"],
        "/accounts/get",
        {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
    )
    conn_accounts = list(
        db.scalars(
            select(Account).where(and_(Account.household_id == ctx.household_id, Account.connection_id == conn.id))
        )
    )
    linked_accounts = {a.external_account_id: a for a in conn_accounts if a.external_account_id}
    plaid_accts = list(acct_res.get("accounts", []))
    matched_acc_ids: set[str] = set()
    accounts_updated = 0

    for pa in plaid_accts:
        ext_id = f"plaid:{pa['account_id']}"
        acc = linked_accounts.get(ext_id)
        if acc is None:
            pa_mask = str(pa.get("mask") or "").strip()
            unmatched = [a for a in conn_accounts if a.id not in matched_acc_ids]
            if pa_mask:
                acc = next((a for a in unmatched if (a.mask_last4 or "").strip() == pa_mask), None)
            if acc is None and len(plaid_accts) == 1 and len(conn_accounts) == 1 and len(unmatched) == 1:
                acc = unmatched[0]
            if acc is not None:
                if acc.external_account_id in linked_accounts:
                    del linked_accounts[acc.external_account_id]
                acc.external_account_id = ext_id
                linked_accounts[ext_id] = acc
        if acc is None:
            continue
        matched_acc_ids.add(acc.id)
        balances = pa.get("balances") or {}
        bal_minor = _to_minor(balances.get("current") if balances.get("current") is not None else balances.get("available"))
        acc.current_balance_minor = bal_minor
        acc.sync_health = "fresh"
        acc.last_synced_at = now_iso
        existing_snap = db.scalar(
            select(BalanceSnapshot).where(and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == today_dt))
        )
        if existing_snap:
            existing_snap.balance_minor = bal_minor
            existing_snap.source = "plaid"
        else:
            db.add(BalanceSnapshot(account_id=acc.id, snapshot_date=today_dt, balance_minor=bal_minor, source="plaid"))
        accounts_updated += 1
    return linked_accounts, accounts_updated


def sync_plaid_transactions(
    *,
    db: Session,
    ctx: ViewerContext,
    transport: PlaidTransport,
    creds: dict[str, Any],
    access_token: str,
    cursor: str | None,
    linked_accounts: dict[str, Account],
    cat_cache: dict[str, Category],
    accounts_updated: int,
    today_dt: date,
) -> tuple[int, str | None, bool]:
    """Run incremental /transactions/sync loop and return (txns_added, next_cursor, partial_mfa_notice)."""
    txns_added = 0
    partial_mfa_notice = False
    try:
        has_more = True
        while has_more:
            sync_payload: dict[str, Any] = {
                "client_id": creds["client_id"],
                "secret": creds["secret"],
                "access_token": access_token,
            }
            if cursor:
                sync_payload["cursor"] = cursor
            tx_res = transport.post_json(creds["env"], "/transactions/sync", sync_payload)

            for ptx in list(tx_res.get("added", [])) + list(tx_res.get("modified", [])):
                ext_acc_id = f"plaid:{ptx['account_id']}"
                acc = linked_accounts.get(ext_acc_id)
                if acc is None:
                    continue
                ext_tx_id = f"plaid:{ptx['transaction_id']}"
                amt_minor = -_to_minor(ptx.get("amount"))
                desc = str(ptx.get("name") or ptx.get("merchant_name") or "Transaction")[:160]
                if is_balance_or_summary_row(desc):
                    continue
                merch = str(ptx.get("merchant_name") or desc)[:160]
                posted_dt = date.fromisoformat(str(ptx.get("date") or today_dt.isoformat()))
                status_val = "pending" if ptx.get("pending") else "posted"

                pfc = ptx.get("personal_finance_category") or {}
                raw_cat = pfc.get("primary") or (ptx.get("category") or [None])[0]
                cat_name = str(raw_cat).replace("_", " ").title() if raw_cat else suggest_category(desc, amt_minor)
                cat = _resolve_category(db, ctx.household_id, cat_name, amt_minor > 0, cat_cache)

                existing_tx = db.scalar(
                    select(Transaction).where(and_(Transaction.account_id == acc.id, Transaction.external_tx_id == ext_tx_id))
                )
                if existing_tx is not None:
                    existing_tx.amount_minor = amt_minor
                    existing_tx.posted_date = posted_dt
                    existing_tx.status = status_val
                    existing_tx.category_id = cat.id
                    existing_tx.merchant_normalized = merch
                    continue

                non_plaid_cands = list(
                    db.scalars(
                        select(Transaction).where(
                            and_(
                                Transaction.account_id == acc.id,
                                Transaction.external_tx_id.is_(None),
                                Transaction.status.notin_(("removed", "split_parent")),
                                Transaction.amount_minor == amt_minor,
                            )
                        )
                    )
                )
                adopted = next(
                    (
                        cand
                        for cand in non_plaid_cands
                        if abs((posted_dt - cand.posted_date).days) <= 3
                        and tx_texts_match(
                            merch or desc,
                            cand.merchant_normalized or cand.description_raw or cand.merchant_raw,
                        )
                    ),
                    None,
                )
                if adopted is not None:
                    adopted.external_tx_id = ext_tx_id
                    adopted.idempotency_fingerprint = ext_tx_id
                    adopted.posted_date = posted_dt
                    adopted.status = status_val
                    adopted.category_id = cat.id
                    adopted.merchant_normalized = merch
                else:
                    db.add(
                        Transaction(
                            household_id=ctx.household_id,
                            account_id=acc.id,
                            external_tx_id=ext_tx_id,
                            idempotency_fingerprint=ext_tx_id,
                            posted_date=posted_dt,
                            amount_minor=amt_minor,
                            currency=acc.currency or "USD",
                            status=status_val,
                            merchant_raw=desc,
                            merchant_normalized=merch,
                            description_raw=desc,
                            category_id=cat.id,
                        )
                    )
                    txns_added += 1

            for rem in tx_res.get("removed", []):
                ext_tx_id = f"plaid:{rem.get('transaction_id')}"
                rem_tx = db.scalar(
                    select(Transaction).where(
                        and_(Transaction.household_id == ctx.household_id, Transaction.external_tx_id == ext_tx_id)
                    )
                )
                if rem_tx is not None:
                    rem_tx.status = "removed"

            cursor = tx_res.get("next_cursor") or cursor
            has_more = bool(tx_res.get("has_more", False))
    except PlaidItemLoginRequired:
        if accounts_updated == 0:
            raise
        partial_mfa_notice = True
    except ApiError:
        pass
    return txns_added, cursor, partial_mfa_notice


def purge_overlapping_pdf_transactions(db: Session, connection_id: str) -> None:
    """Enforce Plaid-first authority by removing overlapping PDF-ingested txns on/after earliest Plaid date."""
    for linked_acc in db.scalars(select(Account).where(Account.connection_id == connection_id)):
        min_plaid_dt = db.scalar(
            select(func.min(Transaction.posted_date)).where(
                and_(
                    Transaction.account_id == linked_acc.id,
                    Transaction.status.notin_(("removed", "split_parent")),
                    or_(
                        Transaction.external_tx_id.like("plaid:%"),
                        Transaction.external_tx_id.like("plaid_inv:%"),
                    ),
                )
            )
        )
        if min_plaid_dt is None:
            continue
        for pdf_tx in db.scalars(
            select(Transaction).where(
                and_(
                    Transaction.account_id == linked_acc.id,
                    Transaction.status.notin_(("removed", "split_parent")),
                    Transaction.external_tx_id.is_(None),
                    Transaction.posted_date >= min_plaid_dt,
                    or_(
                        Transaction.notes.like("Auto-fed from %"),
                        Transaction.notes.like("Statement PDF%"),
                    ),
                )
            )
        ):
            pdf_tx.status = "removed"
            pdf_tx.is_excluded_from_cashflow = True
