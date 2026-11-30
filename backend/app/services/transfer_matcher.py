"""Internal transfer & credit card payment netting service (ADR-003)."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, Category, Transaction
from app.db.repository import ViewerContext


def _norm_tx_text(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def tx_texts_match(a_text: str | None, b_text: str | None) -> bool:
    """Return True when two normalized transaction descriptions have a substring or >=50% token overlap."""
    na = _norm_tx_text(a_text)
    nb = _norm_tx_text(b_text)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    ta = set(na.split())
    tb = set(nb.split())
    overlap = len(ta & tb)
    return overlap >= 1 and overlap * 2 >= min(len(ta), len(tb))


def _parse_iso_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def deduplicate_transactions(db: Session, ctx: ViewerContext) -> int:
    """Remove duplicate transactions across Plaid (pending/posted/re-linked) and statement imports."""
    from app.db.migrate import purge_balance_entry_transactions

    purged = purge_balance_entry_transactions(db.connection())

    rows = list(
        db.scalars(
            select(Transaction)
            .join(Account, Transaction.account_id == Account.id)
            .where(
                and_(
                    Account.household_id == ctx.household_id,
                    Account.is_suppressed.is_(False),
                    or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
                    Transaction.status.notin_(("removed", "split_parent")),
                )
            )
            .order_by(Transaction.account_id.asc(), Transaction.posted_date.asc(), Transaction.created_at.asc())
        )
    )

    by_account: dict[str, list[Transaction]] = {}
    for tx in rows:
        by_account.setdefault(tx.account_id, []).append(tx)

    removed = 0
    for acc_txs in by_account.values():
        plaid_rows = [t for t in acc_txs if (t.external_tx_id or "").startswith("plaid:")]
        other_rows = [t for t in acc_txs if not (t.external_tx_id or "").startswith("plaid:")]

        # Case A: Plaid vs non-Plaid overlap within +/- 3 days
        for ptx in plaid_rows:
            p_desc = ptx.merchant_normalized or ptx.description_raw or ptx.merchant_raw
            for npx in other_rows:
                if npx.status == "removed":
                    continue
                if npx.amount_minor != ptx.amount_minor:
                    continue
                if abs((ptx.posted_date - npx.posted_date).days) > 3:
                    continue
                n_desc = npx.merchant_normalized or npx.description_raw or npx.merchant_raw
                if tx_texts_match(p_desc, n_desc):
                    if npx.notes and not ptx.notes:
                        ptx.notes = npx.notes
                    ptx.is_reviewed = bool(ptx.is_reviewed or npx.is_reviewed)
                    npx.status = "removed"
                    npx.is_excluded_from_cashflow = True
                    removed += 1

        # Case B: Duplicate non-Plaid rows (same posted_date, amount_minor, matching merchant/description)
        seen: list[Transaction] = []
        for npx in other_rows:
            if npx.status == "removed":
                continue
            n_desc = npx.merchant_normalized or npx.description_raw or npx.merchant_raw
            dup_of = next(
                (
                    prev
                    for prev in seen
                    if prev.posted_date == npx.posted_date
                    and prev.amount_minor == npx.amount_minor
                    and tx_texts_match(prev.merchant_normalized or prev.description_raw or prev.merchant_raw, n_desc)
                ),
                None,
            )
            if dup_of is not None:
                if npx.notes and not dup_of.notes:
                    dup_of.notes = npx.notes
                dup_of.is_reviewed = bool(dup_of.is_reviewed or npx.is_reviewed)
                npx.status = "removed"
                npx.is_excluded_from_cashflow = True
                removed += 1
            else:
                seen.append(npx)

        # Case C: Plaid vs Plaid duplicates (pending+posted and re-linked items)
        sorted_plaid = sorted(
            plaid_rows,
            key=lambda t: (0 if t.status == "posted" else 1, t.created_at or "", t.id),
        )
        kept_plaid: list[Transaction] = []
        for ptx in sorted_plaid:
            if ptx.status == "removed":
                continue
            cur_desc = ptx.merchant_normalized or ptx.description_raw or ptx.merchant_raw
            if ptx.status == "pending":
                superseded = any(
                    prev.status == "posted"
                    and prev.amount_minor == ptx.amount_minor
                    and abs((prev.posted_date - ptx.posted_date).days) <= 3
                    and tx_texts_match(prev.merchant_normalized or prev.description_raw or prev.merchant_raw, cur_desc)
                    for prev in kept_plaid
                )
                if superseded:
                    ptx.status = "removed"
                    ptx.is_excluded_from_cashflow = True
                    removed += 1
                    continue
            elif ptx.status == "posted":
                dt_cur = _parse_iso_dt(ptx.created_at)
                cur_norm = _norm_tx_text(cur_desc)
                dup_of = next(
                    (
                        prev
                        for prev in kept_plaid
                        if prev.status == "posted"
                        and prev.posted_date == ptx.posted_date
                        and prev.amount_minor == ptx.amount_minor
                        and _norm_tx_text(prev.merchant_normalized or prev.description_raw or prev.merchant_raw) == cur_norm
                        and dt_cur is not None
                        and (dt_prev := _parse_iso_dt(prev.created_at)) is not None
                        and abs((dt_cur - dt_prev).total_seconds()) >= 60
                    ),
                    None,
                )
                if dup_of is not None:
                    if ptx.notes and not dup_of.notes:
                        dup_of.notes = ptx.notes
                    dup_of.is_reviewed = bool(dup_of.is_reviewed or ptx.is_reviewed)
                    ptx.status = "removed"
                    ptx.is_excluded_from_cashflow = True
                    removed += 1
                    continue
            kept_plaid.append(ptx)

    if removed > 0 or purged > 0:
        db.commit()
    return removed


_LOAN_REJECT_TOKENS = (
    "mortgage",
    "auto loan",
    "car loan",
    "student loan",
    "nelnet",
    "mohela",
    "navient",
    "personal loan",
    "heloc",
    "escrow",
    "hoa",
    "rent",
    "lease",
    "landlord",
    "apartment",
    "property",
    "bilt rent",
    "biltprotect",
)
_CC_PAYMENT_PATTERNS = (
    "credit crd",
    "credit card",
    "crd autopay",
    "card autopay",
    "chase credit",
    "amex epayment",
    "american express ach",
    "citi autopay",
    "citi card online",
    "capital one crcardpmt",
    "capital one mobile pmt",
    "discover e-payment",
    "applecard gsbank",
    "apple card gsbank",
    "barclaycard",
    "bilt card",
    "cardmember serv",
    "automatic payment",
    "payment thank you",
    "autopay thank you",
    "online payment thank you",
    "mobile payment thank you",
    "autopay payment",
)
_CC_ISSUERS = (
    "chase",
    "amex",
    "american express",
    "citi",
    "capital one",
    "discover",
    "apple",
    "bilt",
    "barclays",
    "wells fargo",
    "bank of america",
    "us bank",
    "robinhood gold",
)
_CC_AUTOPAY_TOKENS = ("autopay", "card pmt", "epayment")
_RECLASSIFIABLE_CC_CATS = frozenset({
    "loan payments",
    "loan payment",
    "debt",
    "uncategorized",
    "transfer out",
    "bills & utilities",
    "credit card payment",
})


def _is_credit_card_payment_text(desc: str, credit_acc_names: list[str] | None = None) -> bool:
    """Return True when description is a credit card autopay/payment (never a real loan)."""
    low = (desc or "").lower()
    if not low:
        return False
    norm = re.sub(r"[^a-z0-9]+", " ", low).strip()
    haystacks = (low, norm) if norm and norm != low else (low,)

    if any(tok in h for h in haystacks for tok in _LOAN_REJECT_TOKENS):
        return False
    if any(pat in h for h in haystacks for pat in _CC_PAYMENT_PATTERNS):
        return True
    if any(tok in h for h in haystacks for tok in _CC_AUTOPAY_TOKENS):
        if any(issuer in h for h in haystacks for issuer in _CC_ISSUERS):
            return True
        if credit_acc_names:
            for name in credit_acc_names:
                n_low = (name or "").strip().lower()
                if len(n_low) >= 3 and any(n_low in h for h in haystacks):
                    return True
    return False


def _is_robinhood_depository_debit_transfer(
    desc: str,
    acc_or_name: Account | str | None,
    acc_class: str | None = None,
    institution_id: str | None = None,
) -> bool:
    """Return True for 'Debit' / 'ACH Debit' transfer outflows on Robinhood depository accounts."""
    if isinstance(acc_or_name, Account):
        eff_class = (acc_or_name.account_class or "").lower()
        eff_name = (acc_or_name.name or "").lower()
        eff_inst = (acc_or_name.institution_id or "").lower()
    else:
        eff_class = (acc_class or "").lower()
        eff_name = (acc_or_name or "").lower()
        eff_inst = (institution_id or "").lower()

    if eff_class != "depository" or ("robinhood" not in eff_inst and "robinhood" not in eff_name):
        return False

    low = (desc or "").strip().lower()
    if not low or "debit card purchase" in low or "debit card" in low:
        return False
    if low == "debit":
        return True
    if re.match(r"^(?:ach\s+|instant\s+|internal\s+)?debit(?:\s*[-:]|\s+transfer|\s+withdrawal|\s+from|\s+to|\s*$)", low):
        return True
    if "debit" in low and len(low.split()) <= 4:
        return True
    return False


def match_internal_transfers(db: Session, ctx: ViewerContext, max_days: int = 7) -> int:
    """Pair unmatched opposite-sign transactions across visible household accounts within +/- max_days.

    Privacy invariant (ADR-003 / SEC-25): Strictly filters to accounts visible to ctx
    (`visibility == 'household'` OR `owner_user_id == ctx.user_id`), never pairing or
    cross-correlating against a partner's `private` account.
    """
    candidates = list(
        db.scalars(
            select(Transaction)
            .join(Account, Transaction.account_id == Account.id)
            .where(
                and_(
                    Account.household_id == ctx.household_id,
                    Account.is_suppressed.is_(False),
                    or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
                    Transaction.transfer_pair_tx_id.is_(None),
                    Transaction.status.notin_(("removed", "split_parent")),
                )
            )
            .order_by(Transaction.posted_date.asc(), Transaction.id.asc())
        )
    )

    used_ids: set[str] = set()
    matched_pairs = 0

    for i, tx_a in enumerate(candidates):
        if tx_a.id in used_ids or tx_a.amount_minor == 0:
            continue
        for tx_b in candidates[i + 1 :]:
            if tx_b.id in used_ids:
                continue
            if tx_a.account_id == tx_b.account_id:
                continue
            if tx_a.amount_minor != -tx_b.amount_minor:
                continue
            if abs((tx_a.posted_date - tx_b.posted_date).days) > max_days:
                continue

            tx_a.transfer_pair_tx_id = tx_b.id
            tx_b.transfer_pair_tx_id = tx_a.id
            tx_a.is_internal_transfer = True
            tx_b.is_internal_transfer = True
            tx_a.is_excluded_from_cashflow = True
            tx_b.is_excluded_from_cashflow = True
            used_ids.add(tx_a.id)
            used_ids.add(tx_b.id)
            matched_pairs += 1
            break

    credit_accs = list(
        db.scalars(
            select(Account).where(
                and_(
                    Account.household_id == ctx.household_id,
                    Account.is_suppressed.is_(False),
                    or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
                    or_(
                        func.lower(Account.account_class).in_(("credit", "credit_card")),
                        Account.account_subtype == "credit_card",
                    ),
                )
            )
        )
    )
    credit_acc_names: list[str] = []
    for ca in credit_accs:
        if ca.name:
            credit_acc_names.append(ca.name)
        if ca.institution_id:
            credit_acc_names.append(ca.institution_id)

    from app.services.category_normalizer import canonical_category_name

    canon_transfer_name = canonical_category_name("Internal Transfer")
    cat_rows = list(db.scalars(select(Category).where(Category.household_id == ctx.household_id)))
    cat_name_by_id = {c.id: c.name for c in cat_rows}
    transfer_cat = next(
        (c for c in cat_rows if c.name.strip().lower() in ("internal transfer", "transfer")),
        None,
    )

    cc_candidates = list(
        db.execute(
            select(Transaction, Account)
            .join(Account, Transaction.account_id == Account.id)
            .where(
                and_(
                    Account.household_id == ctx.household_id,
                    Account.is_suppressed.is_(False),
                    or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
                    Transaction.status.notin_(("removed", "split_parent")),
                    Transaction.is_internal_transfer.is_(False),
                    or_(
                        and_(func.lower(Account.account_class) == "depository", Transaction.amount_minor < 0),
                        or_(
                            func.lower(Account.account_class).in_(("credit", "credit_card")),
                            Account.account_subtype == "credit_card",
                        ),
                    ),
                )
            )
        ).all()
    )

    reclassified = 0
    for tx, acc in cc_candidates:
        desc = tx.description_raw or tx.merchant_raw or tx.merchant_normalized or ""
        is_rh_debit = _is_robinhood_depository_debit_transfer(desc, acc)
        is_cc_pmt = _is_credit_card_payment_text(desc, credit_acc_names)
        if not is_rh_debit and not is_cc_pmt:
            continue
        if transfer_cat is None:
            transfer_cat = Category(
                household_id=ctx.household_id,
                name=canon_transfer_name,
                group_type="transfer",
                color="#64748B",
                is_system=True,
            )
            db.add(transfer_cat)
            db.flush()
            cat_name_by_id[transfer_cat.id] = transfer_cat.name

        tx.is_internal_transfer = True
        tx.is_excluded_from_cashflow = True
        curr_cat_name = (cat_name_by_id.get(tx.category_id or "", "")).strip().lower()
        if is_rh_debit or tx.category_id is None or curr_cat_name in _RECLASSIFIABLE_CC_CATS:
            tx.category_id = transfer_cat.id
        reclassified += 1

    if matched_pairs > 0 or reclassified > 0:
        db.commit()
    return matched_pairs
