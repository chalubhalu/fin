"""Document ingestion persistence & account/category post-processing (V36-BE-02)."""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    BalanceSnapshot,
    CashflowModelRecord,
    Category,
    Holding,
    PaystubSnapshot,
    PortfolioStatement,
    Security,
    Transaction,
    User,
    new_uuid,
)
from app.db.repository import ViewerContext
from app.services.import_service import _parse_csv_bytes, compute_idempotency_fingerprint
from app.services.pdf_parser import _money_to_minor, _parse_flexible_date, extract_pdf_layout_and_tables, extract_statement_fields, parse_paystub_pdf
from app.services.portfolio_math import _is_equity_trade_text, _is_rsu_vest_text
from app.services.statement_scanner import (
    _HOLDING_LINE_RE,
    _can_update_live_balance_from_doc,
    _parse_short_date,
    detect_institution,
    detect_statement_kind,
    get_plaid_tx_coverage_start,
    is_balance_or_summary_row,
    is_plaid_linked_account,
    suggest_category,
)
from app.services.transfer_matcher import match_internal_transfers


from app.services.ingestion.extractors import (
    _annualize_paystub_gross,
    _extract_csv_category_map,
    _extract_mask_last4,
    _normalize_cc_amount,
)

def _upsert_cashflow_w2_income(
    db: Session,
    household_id: str,
    partner: User,
    annual_gross_minor: int,
    *,
    tax_year: int | None = None,
    pay_date_iso: str | None = None,
) -> None:
    if annual_gross_minor <= 0:
        return
    # Guard: do not let an older tax year overwrite a newer tax year's W-2 stream
    if tax_year is not None:
        newer_stub = db.scalar(
            select(PaystubSnapshot)
            .where(
                and_(
                    PaystubSnapshot.household_id == household_id,
                    PaystubSnapshot.partner_user_id == partner.id,
                    PaystubSnapshot.tax_year > tax_year,
                )
            )
            .limit(1)
        )
        if newer_stub is not None:
            return

    record = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == household_id))
    if record is None:
        record = CashflowModelRecord(
            household_id=household_id,
            income_streams_json="[]",
            fixed_expenses_json="[]",
            everyday_expenses_json='{"low_minor":0,"typical_minor":0,"high_minor":0,"categories":[]}',
            sporadic_buckets_json="[]",
        )
        db.add(record)
        db.flush()

    streams: list[dict[str, Any]] = json.loads(record.income_streams_json or "[]")
    matched_idx: int | None = None
    for idx, st in enumerate(streams):
        if st.get("owner_user_id") == partner.id and (
            st.get("auto_fed") or "w-2" in str(st.get("name", "")).lower() or "compensation" in str(st.get("name", "")).lower()
        ):
            matched_idx = idx
            break

    if matched_idx is not None:
        prev_yr = streams[matched_idx].get("tax_year")
        if prev_yr is not None and tax_year is not None and int(tax_year) < int(prev_yr):
            return

    entry = {
        "id": streams[matched_idx]["id"] if matched_idx is not None else new_uuid(),
        "name": f"{partner.display_name} W-2",
        "owner_user_id": partner.id,
        "cadence": "annual",
        "amount_minor": annual_gross_minor,
        "is_pretax": False,
        "auto_fed": True,
        "tax_year": tax_year,
        "pay_date": pay_date_iso,
    }
    if matched_idx is not None:
        streams[matched_idx] = entry
    else:
        streams.append(entry)
    record.income_streams_json = json.dumps(streams)


def _upsert_cashflow_everyday_expenses(db: Session, household_id: str, sr: dict[str, Any]) -> None:
    monthly = int(sr.get("monthly_spending_minor") or 0)
    if monthly <= 0:
        return
    record = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == household_id))
    if record is None:
        record = CashflowModelRecord(
            household_id=household_id,
            income_streams_json="[]",
            fixed_expenses_json="[]",
            everyday_expenses_json="{}",
            sporadic_buckets_json="[]",
        )
        db.add(record)
        db.flush()

    ev = json.loads(record.everyday_expenses_json or "{}")
    if int(ev.get("typical_minor", 0)) == 0 or ev.get("auto_fed"):
        record.everyday_expenses_json = json.dumps(
            {
                "low_minor": int(monthly * 0.85),
                "typical_minor": monthly,
                "high_minor": int(monthly * 1.15),
                "categories": sr.get("categories", []),
                "auto_fed": True,
            }
        )


def _resolve_or_create_category(
    db: Session,
    household_id: str,
    cat_name: str,
    is_income: bool,
    cat_cache: dict[str, Category],
) -> Category:
    from app.services.category_normalizer import canonical_category_name

    canon = canonical_category_name(cat_name)
    key = canon.lower()
    if key in cat_cache:
        return cat_cache[key]
    cat = Category(
        household_id=household_id,
        name=canon[:80],
        group_type="income" if is_income else "expense",
    )
    db.add(cat)
    db.flush()
    cat_cache[key] = cat
    return cat


def _ingest_extracted_txs(
    db: Session,
    ctx: ViewerContext,
    acc: Account,
    filename: str,
    extracted_txs: list[tuple[date, str, int, str | None]],
    stmt_kind: str = "bank",
    skip_equity_trades: bool = False,
) -> int:
    """Idempotently insert or update extracted transactions for an owned account."""
    cat_cache = {
        c.name.strip().lower(): c
        for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))
    }
    existing_tx_by_fp = {
        tx.idempotency_fingerprint: tx
        for tx in db.scalars(select(Transaction).where(Transaction.account_id == acc.id))
    }
    inserted_cnt = 0
    for idx, (dt, desc, raw_amt, csv_cat) in enumerate(extracted_txs[:1000]):
        if skip_equity_trades and _is_equity_trade_text(desc):
            continue
        amt = _normalize_cc_amount(raw_amt, desc, stmt_kind) if stmt_kind == "credit_card" else raw_amt
        fp_raw = compute_idempotency_fingerprint(acc.id, dt, raw_amt, desc, idx)
        fp_norm = compute_idempotency_fingerprint(acc.id, dt, amt, desc, idx)
        cat_name = csv_cat or suggest_category(desc, amt)
        cat = _resolve_or_create_category(db, ctx.household_id, cat_name, amt > 0, cat_cache)

        existing_tx = existing_tx_by_fp.get(fp_norm) or existing_tx_by_fp.get(fp_raw)
        if existing_tx is not None:
            if (existing_tx.notes or "").startswith("Auto-fed from "):
                if existing_tx.category_id is None:
                    existing_tx.category_id = cat.id
                if stmt_kind == "credit_card" and existing_tx.amount_minor != amt:
                    existing_tx.amount_minor = amt
            continue

        tx = Transaction(
            household_id=ctx.household_id,
            account_id=acc.id,
            idempotency_fingerprint=fp_norm,
            posted_date=dt,
            amount_minor=amt,
            currency=acc.currency or "USD",
            status="posted",
            merchant_raw=desc,
            merchant_normalized=desc,
            description_raw=desc,
            category_id=cat.id,
            notes=f"Auto-fed from {filename} ({cat.name})",
        )
        db.add(tx)
        existing_tx_by_fp[fp_norm] = tx
        inserted_cnt += 1
    return inserted_cnt


def _match_owned_account(
    db: Session,
    ctx: ViewerContext,
    classes: tuple[str, ...],
    haystack: str,
    linked_account_id: str | None = None,
    *,
    include_hsa_529: bool = False,
) -> Account | None:
    def _is_hsa_529(a: Account) -> bool:
        sub = (a.account_subtype or "").lower()
        hay = f"{a.name} {a.institution_id or ''}".lower()
        return sub in ("hsa", "529") or any(tok in hay for tok in ("hsa", "healthequity", "my529", "529"))

    visible = [
        a
        for a in db.scalars(
            select(Account).where(
                and_(
                    Account.household_id == ctx.household_id,
                    or_(Account.owner_user_id == ctx.user_id, Account.visibility == "household"),
                    Account.is_active.is_(True),
                    Account.is_hidden.is_(False),
                )
            )
        )
        if (a.account_class or "").lower() in classes or (include_hsa_529 and _is_hsa_529(a))
    ]
    if not visible:
        return None
    visible.sort(key=lambda a: (0 if a.owner_user_id == ctx.user_id else 1, a.name.lower()))

    if linked_account_id:
        for acc in visible:
            if acc.id == linked_account_id:
                return acc
    elif "investment" in classes or "retirement" in classes:
        from app.services.portfolio_math import _classify_portfolio_account_type

        low_guard = haystack.lower()
        if any(tok in low_guard for tok in ("my529", "utah educational", "uesp", "529 plan", "college savings")):
            visible = [a for a in visible if _classify_portfolio_account_type(a) == "education"]
        elif any(tok in low_guard for tok in ("healthequity", "health savings")):
            visible = [a for a in visible if _classify_portfolio_account_type(a) == "hsa"]
        if not visible:
            return None

    for acc in visible:
        mask = (acc.mask_last4 or "").strip()
        if len(mask) == 4 and mask.isdigit():
            if re.search(
                rf"(?:ending\s+in|acct|account|card|statements-|x+|\*+|\.\.\.|[_-])\s*{re.escape(mask)}(?:\b|[_-])",
                haystack,
                re.IGNORECASE,
            ) or (f"...{mask}" in haystack or f"*{mask}" in haystack):
                return acc

    low = haystack.lower()
    for acc in visible:
        if acc.name.lower() in low:
            return acc
    inst = detect_institution(haystack)
    for acc in visible:
        if (inst and acc.institution_id and acc.institution_id.lower() == inst) or (
            inst and inst in acc.name.lower()
        ):
            return acc

    if len(visible) == 1:
        return visible[0]
    return None


def _resolve_partner(
    db: Session,
    ctx: ViewerContext,
    filename: str,
    extracted_text: str,
    default_user_id: str | None = None,
) -> User | None:
    users = list(db.scalars(select(User).where(User.household_id == ctx.household_id)))
    if len(users) > 1:
        haystack = f"{filename} {extracted_text[:2000]}"
        for u in users:
            name = (u.display_name or "").strip()
            if name and re.search(rf"\b{re.escape(name)}\b", haystack, re.IGNORECASE):
                return u
    target_id = default_user_id or ctx.user_id
    return next((u for u in users if u.id == target_id), None)


