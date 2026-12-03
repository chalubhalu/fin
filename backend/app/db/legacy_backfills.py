"""Idempotent legacy vault data-repair backfills (pre-Alembic compatibility)."""

from __future__ import annotations

import re
from datetime import date, datetime, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from uuid import uuid4

from sqlalchemy import text


def unexclude_explicit_rent_and_housing_txns(conn) -> int:  # type: ignore[no-untyped-def]
    """Idempotently un-exclude unpaired Rent / Housing & Utilities outflows so they appear in Cashflow."""
    res = conn.execute(
        text(
            "UPDATE transactions "
            "SET is_internal_transfer = 0, is_excluded_from_cashflow = 0 "
            "WHERE status != 'removed' "
            "AND transfer_pair_tx_id IS NULL "
            "AND amount_minor < 0 "
            "AND (is_internal_transfer = 1 OR is_excluded_from_cashflow = 1) "
            "AND category_id IN ("
            "  SELECT id FROM categories "
            "  WHERE lower(trim(name)) IN ('housing & utilities', 'rent') "
            "     OR (group_type = 'expense' AND lower(trim(name)) != 'uncategorized')"
            ") "
            "AND ("
            "  category_id IN (SELECT id FROM categories WHERE lower(trim(name)) IN ('housing & utilities', 'rent')) "
            "  OR lower(COALESCE(description_raw, '') || ' ' || COALESCE(merchant_raw, '') || ' ' || COALESCE(merchant_normalized, '')) LIKE '%rent%'"
            ")"
        )
    )
    return int(res.rowcount or 0)


def deduplicate_existing_transactions(conn) -> int:  # type: ignore[no-untyped-def]
    """Idempotently deduplicate Plaid (pending/posted/re-linked) and non-Plaid rows per account."""
    from datetime import date as _date

    from app.services.transfer_matcher import _norm_tx_text, _parse_iso_dt, tx_texts_match

    rows = list(
        conn.execute(
            text(
                "SELECT id, account_id, external_tx_id, posted_date, amount_minor, status, "
                "merchant_normalized, description_raw, merchant_raw, notes, is_reviewed, created_at "
                "FROM transactions WHERE status != 'removed' "
                "ORDER BY account_id ASC, posted_date ASC, created_at ASC, id ASC"
            )
        )
    )
    by_account: dict[str, list[dict]] = {}
    for r in rows:
        p_dt = r[3] if isinstance(r[3], _date) else _date.fromisoformat(str(r[3])[:10])
        by_account.setdefault(r[1], []).append(
            {
                "id": r[0],
                "account_id": r[1],
                "external_tx_id": r[2],
                "posted_date": p_dt,
                "amount_minor": int(r[4]),
                "status": r[5],
                "desc": r[6] or r[7] or r[8] or "",
                "notes": r[9],
                "is_reviewed": bool(r[10]),
                "created_at": r[11],
                "removed": False,
            }
        )

    def _mark_removed(dup_row: dict, keep_row: dict) -> None:
        if dup_row["notes"] and not keep_row["notes"]:
            keep_row["notes"] = dup_row["notes"]
            conn.execute(text("UPDATE transactions SET notes = :n WHERE id = :id"), {"n": dup_row["notes"], "id": keep_row["id"]})
        if dup_row["is_reviewed"] and not keep_row["is_reviewed"]:
            keep_row["is_reviewed"] = True
            conn.execute(text("UPDATE transactions SET is_reviewed = 1 WHERE id = :id"), {"id": keep_row["id"]})
        dup_row["removed"] = True
        conn.execute(
            text("UPDATE transactions SET status = 'removed', is_excluded_from_cashflow = 1 WHERE id = :id"),
            {"id": dup_row["id"]},
        )

    removed = 0
    for acc_txs in by_account.values():
        plaid_rows = [t for t in acc_txs if (t["external_tx_id"] or "").startswith("plaid:")]
        other_rows = [t for t in acc_txs if not (t["external_tx_id"] or "").startswith("plaid:")]

        # Case A: Plaid vs non-Plaid +/- 3 days
        for ptx in plaid_rows:
            for npx in other_rows:
                if npx["removed"] or npx["amount_minor"] != ptx["amount_minor"]:
                    continue
                if abs((ptx["posted_date"] - npx["posted_date"]).days) > 3:
                    continue
                if tx_texts_match(ptx["desc"], npx["desc"]):
                    _mark_removed(npx, ptx)
                    removed += 1

        # Case B: Non-Plaid vs Non-Plaid
        seen: list[dict] = []
        for npx in other_rows:
            if npx["removed"]:
                continue
            dup_of = next(
                (
                    prev
                    for prev in seen
                    if prev["posted_date"] == npx["posted_date"]
                    and prev["amount_minor"] == npx["amount_minor"]
                    and tx_texts_match(prev["desc"], npx["desc"])
                ),
                None,
            )
            if dup_of is not None:
                _mark_removed(npx, dup_of)
                removed += 1
            else:
                seen.append(npx)

        # Case C: Plaid pending+posted & re-linked items
        sorted_plaid = sorted(
            plaid_rows,
            key=lambda t: (0 if t["status"] == "posted" else 1, t["created_at"] or "", t["id"]),
        )
        kept_plaid: list[dict] = []
        for ptx in sorted_plaid:
            if ptx["removed"]:
                continue
            if ptx["status"] == "pending":
                superseded = next(
                    (
                        prev
                        for prev in kept_plaid
                        if prev["status"] == "posted"
                        and prev["amount_minor"] == ptx["amount_minor"]
                        and abs((prev["posted_date"] - ptx["posted_date"]).days) <= 3
                        and tx_texts_match(prev["desc"], ptx["desc"])
                    ),
                    None,
                )
                if superseded is not None:
                    ptx["removed"] = True
                    conn.execute(
                        text("UPDATE transactions SET status = 'removed', is_excluded_from_cashflow = 1 WHERE id = :id"),
                        {"id": ptx["id"]},
                    )
                    removed += 1
                    continue
            elif ptx["status"] == "posted":
                dt_cur = _parse_iso_dt(ptx["created_at"])
                cur_norm = _norm_tx_text(ptx["desc"])
                dup_of = next(
                    (
                        prev
                        for prev in kept_plaid
                        if prev["status"] == "posted"
                        and prev["posted_date"] == ptx["posted_date"]
                        and prev["amount_minor"] == ptx["amount_minor"]
                        and _norm_tx_text(prev["desc"]) == cur_norm
                        and dt_cur is not None
                        and (dt_prev := _parse_iso_dt(prev["created_at"])) is not None
                        and abs((dt_cur - dt_prev).total_seconds()) >= 60
                    ),
                    None,
                )
                if dup_of is not None:
                    _mark_removed(ptx, dup_of)
                    removed += 1
                    continue
            kept_plaid.append(ptx)
    return removed


def consolidate_similar_categories(conn) -> int:  # type: ignore[no-untyped-def]
    """Idempotently merge duplicate/alias categories per household into Fin canonical names."""
    from app.services.category_normalizer import canonical_category_name

    rows = list(conn.execute(text("SELECT id, household_id, name FROM categories ORDER BY id ASC")))
    buckets: dict[tuple[str, str], list[tuple[str, str, str]]] = {}
    for cat_id, hh_id, raw_name in rows:
        canon_name = canonical_category_name(raw_name or "")
        if not canon_name:
            continue
        buckets.setdefault((hh_id, canon_name.lower()), []).append((cat_id, raw_name or "", canon_name))

    merged = 0
    for (hh_id, _canon_low), items in buckets.items():
        canon_name = items[0][2]
        exact_match = next((it for it in items if it[1] == canon_name), None)
        canon_id = exact_match[0] if exact_match is not None else items[0][0]
        if exact_match is None and items[0][1] != canon_name:
            conn.execute(
                text("UPDATE categories SET name = :name WHERE id = :id"),
                {"name": canon_name, "id": canon_id},
            )

        for old_id, _old_name, _ in items:
            if old_id == canon_id:
                continue
            conn.execute(
                text("UPDATE transactions SET category_id = :canon WHERE category_id = :old"),
                {"canon": canon_id, "old": old_id},
            )
            conn.execute(
                text("UPDATE categorization_rules SET assign_category_id = :canon WHERE assign_category_id = :old"),
                {"canon": canon_id, "old": old_id},
            )
            old_cfgs = list(
                conn.execute(
                    text(
                        "SELECT id, month, target_minor FROM category_budget_configs "
                        "WHERE household_id = :hh AND category_id = :old"
                    ),
                    {"hh": hh_id, "old": old_id},
                )
            )
            for cfg_id, month, target_minor in old_cfgs:
                existing_id = conn.execute(
                    text(
                        "SELECT id FROM category_budget_configs "
                        "WHERE household_id = :hh AND month = :month AND category_id = :canon"
                    ),
                    {"hh": hh_id, "month": month, "canon": canon_id},
                ).scalar()
                if existing_id is not None:
                    conn.execute(
                        text("UPDATE category_budget_configs SET target_minor = target_minor + :amt WHERE id = :id"),
                        {"amt": int(target_minor or 0), "id": existing_id},
                    )
                    conn.execute(text("DELETE FROM category_budget_configs WHERE id = :id"), {"id": cfg_id})
                else:
                    conn.execute(
                        text("UPDATE category_budget_configs SET category_id = :canon WHERE id = :id"),
                        {"canon": canon_id, "id": cfg_id},
                    )
            conn.execute(text("DELETE FROM categories WHERE id = :old"), {"old": old_id})
            merged += 1
    return merged


def purge_pdf_txns_covered_by_plaid(conn) -> int:  # type: ignore[no-untyped-def]
    """Idempotently remove PDF-ingested transactions on/after Plaid's earliest transaction date."""
    res = conn.execute(
        text(
            "UPDATE transactions "
            "SET status = 'removed', is_excluded_from_cashflow = 1 "
            "WHERE status != 'removed' "
            "AND external_tx_id IS NULL "
            "AND (notes LIKE 'Auto-fed from %' OR notes LIKE 'Statement PDF%') "
            "AND account_id IN ("
            "  SELECT id FROM accounts "
            "  WHERE connection_id IS NOT NULL OR external_account_id LIKE 'plaid:%'"
            ") "
            "AND EXISTS ("
            "  SELECT 1 FROM transactions p "
            "  WHERE p.account_id = transactions.account_id "
            "    AND p.status != 'removed' "
            "    AND (p.external_tx_id LIKE 'plaid:%' OR p.external_tx_id LIKE 'plaid_inv:%')"
            ") "
            "AND posted_date >= ("
            "  SELECT MIN(p.posted_date) FROM transactions p "
            "  WHERE p.account_id = transactions.account_id "
            "    AND p.status != 'removed' "
            "    AND (p.external_tx_id LIKE 'plaid:%' OR p.external_tx_id LIKE 'plaid_inv:%')"
            ")"
        )
    )
    return int(res.rowcount or 0)


def reclassify_credit_card_autopays(conn) -> int:  # type: ignore[no-untyped-def]
    """Idempotently reclassify credit-card autopay/payment rows and Robinhood depository debits as internal transfers."""
    from app.db.models import new_uuid
    from app.services.category_normalizer import canonical_category_name
    from app.services.transfer_matcher import _is_credit_card_payment_text, _is_robinhood_depository_debit_transfer

    canon_transfer_name = canonical_category_name("Internal Transfer")
    replaceable_cats = {
        "loan payments",
        "loan payment",
        "debt",
        "uncategorized",
        "transfer out",
        "bills & utilities",
    }

    credit_names_by_hh: dict[str, list[str]] = {}
    for row in conn.execute(
        text(
            "SELECT household_id, name, institution_id FROM accounts "
            "WHERE lower(account_class) IN ('credit', 'credit_card') OR account_subtype = 'credit_card'"
        )
    ):
        hh_id, name, inst = row[0], row[1], row[2]
        lst = credit_names_by_hh.setdefault(hh_id, [])
        if name:
            lst.append(name)
        if inst:
            lst.append(inst)

    transfer_cat_by_hh: dict[str, str] = {}
    for row in conn.execute(
        text("SELECT id, household_id, lower(trim(name)) FROM categories WHERE lower(trim(name)) IN ('internal transfer', 'transfer')")
    ):
        if row[1] not in transfer_cat_by_hh or row[2] == "internal transfer":
            transfer_cat_by_hh[row[1]] = row[0]

    candidates = list(
        conn.execute(
            text(
                "SELECT t.id, t.household_id, t.description_raw, t.merchant_raw, t.merchant_normalized, "
                "t.is_internal_transfer, t.category_id, lower(trim(c.name)), "
                "a.name, a.account_class, a.institution_id "
                "FROM transactions t "
                "JOIN accounts a ON a.id = t.account_id "
                "LEFT JOIN categories c ON c.id = t.category_id "
                "WHERE t.status != 'removed' AND ("
                "  (lower(a.account_class) = 'depository' AND t.amount_minor < 0) OR "
                "  (lower(a.account_class) IN ('credit', 'credit_card') OR a.account_subtype = 'credit_card')"
                ")"
            )
        )
    )

    updated = 0
    for tx_id, hh_id, desc_raw, merch_raw, merch_norm, is_xfer, cat_id, cat_name_low, acc_name, acc_class, acc_inst in candidates:
        desc = desc_raw or merch_raw or merch_norm or ""
        is_rh_debit = _is_robinhood_depository_debit_transfer(desc, acc_name, acc_class, acc_inst)
        is_cc_pmt = _is_credit_card_payment_text(desc, credit_names_by_hh.get(hh_id))
        if not is_rh_debit and not is_cc_pmt:
            continue
        needs_cat = (cat_name_low or "") not in ("internal transfer", "transfer") and (
            is_rh_debit or cat_id is None or (cat_name_low or "") in replaceable_cats
        )
        if is_xfer and not needs_cat:
            continue

        t_cat_id = transfer_cat_by_hh.get(hh_id)
        if t_cat_id is None and needs_cat:
            t_cat_id = new_uuid()
            conn.execute(
                text(
                    "INSERT INTO categories (id, household_id, name, group_type, color, is_system) "
                    "VALUES (:id, :hh, :name, 'transfer', '#64748B', 1)"
                ),
                {"id": t_cat_id, "hh": hh_id, "name": canon_transfer_name},
            )
            transfer_cat_by_hh[hh_id] = t_cat_id

        if needs_cat and t_cat_id is not None:
            conn.execute(
                text(
                    "UPDATE transactions SET is_internal_transfer = 1, is_excluded_from_cashflow = 1, "
                    "category_id = :cid WHERE id = :id"
                ),
                {"cid": t_cat_id, "id": tx_id},
            )
        else:
            conn.execute(
                text("UPDATE transactions SET is_internal_transfer = 1, is_excluded_from_cashflow = 1 WHERE id = :id"),
                {"id": tx_id},
            )
        updated += 1
    return updated


def purge_anomalous_historical_snapshots(conn) -> int:  # type: ignore[no-untyped-def]
    """Idempotently remove $0 historical snapshots on >=$1k accounts (preserving manual_verified) and $0 statements."""
    res1 = conn.execute(
        text(
            "DELETE FROM balance_snapshots "
            "WHERE snapshot_date < date('now') "
            "AND balance_minor = 0 "
            "AND COALESCE(source, 'manual') != 'manual_verified' "
            "AND account_id IN (SELECT id FROM accounts WHERE current_balance_minor >= 100000)"
        )
    )
    res2 = conn.execute(
        text(
            "DELETE FROM portfolio_statements "
            "WHERE ending_value_minor = 0 AND dividends_minor = 0 "
            "AND (source_type = 'plaid' OR account_id IN (SELECT id FROM accounts WHERE current_balance_minor >= 100000))"
        )
    )
    return int(res1.rowcount or 0) + int(res2.rowcount or 0)


_TRAILING_MONEY_RE = re.compile(r"\s+([+\-]?\(?[+\-]?\$?[\d,]+\.\d{2}\)?)\s*$")


def _parse_trailing_money_minor(raw: str) -> int | None:
    try:
        cleaned = raw.replace("$", "").replace(",", "").replace(" ", "").strip()
        if cleaned.startswith("(") and cleaned.endswith(")"):
            cleaned = "-" + cleaned[1:-1]
        return int((Decimal(cleaned) * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    except Exception:
        return None


def purge_balance_entry_transactions(conn) -> int:  # type: ignore[no-untyped-def]
    """Idempotently remove balance/summary pseudo-transactions, equity-trade plaid_inv rows, and swallowed running-balance rows."""
    from app.services.portfolio_math import _is_equity_trade_text
    from app.services.statement_scanner import is_balance_or_summary_row
    from app.services.transfer_matcher import tx_texts_match

    fixed = 0
    inv_trade_rows = conn.execute(
        text(
            "SELECT id, description_raw FROM transactions "
            "WHERE status != 'removed' AND external_tx_id LIKE 'plaid_inv:%'"
        )
    ).fetchall()
    for tx_id, desc_raw in inv_trade_rows:
        if _is_equity_trade_text(desc_raw):
            conn.execute(
                text("UPDATE transactions SET status = 'removed', is_excluded_from_cashflow = 1 WHERE id = :tid"),
                {"tid": tx_id},
            )
            fixed += 1

    rows = conn.execute(
        text(
            "SELECT id, account_id, posted_date, amount_minor, merchant_raw, merchant_normalized, description_raw, notes "
            "FROM transactions WHERE status != 'removed' AND external_tx_id IS NULL"
        )
    ).fetchall()
    if not rows:
        return fixed

    plaid_rows_by_acc: dict[str, list[tuple[date, int, str]]] = {}
    now_iso = datetime.now(UTC).isoformat()

    for row in rows:
        tx_id, acc_id, pdate_raw, amt_minor, m_raw, m_norm, desc_raw, notes = row
        if is_balance_or_summary_row(m_raw) or is_balance_or_summary_row(desc_raw):
            conn.execute(
                text("UPDATE transactions SET status = 'removed', is_excluded_from_cashflow = 1 WHERE id = :tid"),
                {"tid": tx_id},
            )
            snap_exists = conn.execute(
                text("SELECT 1 FROM balance_snapshots WHERE account_id = :aid AND snapshot_date = :dt"),
                {"aid": acc_id, "dt": str(pdate_raw)},
            ).scalar_one_or_none()
            if snap_exists is None:
                conn.execute(
                    text(
                        "INSERT INTO balance_snapshots (id, account_id, snapshot_date, balance_minor, source, created_at) "
                        "VALUES (:sid, :aid, :dt, :bal, 'statement_balance', :cat)"
                    ),
                    {
                        "sid": str(uuid4()),
                        "aid": acc_id,
                        "dt": str(pdate_raw),
                        "bal": abs(int(amt_minor or 0)),
                        "cat": now_iso,
                    },
                )
            fixed += 1
            continue

        if (notes or "").startswith("Auto-fed from ") and desc_raw:
            m = _TRAILING_MONEY_RE.search(desc_raw)
            if m:
                true_amt = _parse_trailing_money_minor(m.group(1))
                if true_amt is not None:
                    clean_desc = desc_raw[: m.start()].strip()
                    if clean_desc:
                        if acc_id not in plaid_rows_by_acc:
                            p_rows = conn.execute(
                                text(
                                    "SELECT posted_date, amount_minor, COALESCE(merchant_normalized, description_raw, merchant_raw, '') "
                                    "FROM transactions WHERE account_id = :aid AND external_tx_id IS NOT NULL AND status != 'removed'"
                                ),
                                {"aid": acc_id},
                            ).fetchall()
                            plaid_rows_by_acc[acc_id] = [
                                (date.fromisoformat(str(pr[0])[:10]), int(pr[1]), str(pr[2])) for pr in p_rows
                            ]
                        tx_dt = date.fromisoformat(str(pdate_raw)[:10])
                        has_plaid_dup = any(
                            p_amt == true_amt and abs((p_dt - tx_dt).days) <= 3 and tx_texts_match(p_desc, clean_desc)
                            for p_dt, p_amt, p_desc in plaid_rows_by_acc[acc_id]
                        )
                        if has_plaid_dup:
                            conn.execute(
                                text("UPDATE transactions SET status = 'removed', is_excluded_from_cashflow = 1 WHERE id = :tid"),
                                {"tid": tx_id},
                            )
                        else:
                            conn.execute(
                                text(
                                    "UPDATE transactions SET amount_minor = :amt, description_raw = :d, "
                                    "merchant_raw = :d, merchant_normalized = :d WHERE id = :tid"
                                ),
                                {"amt": true_amt, "d": clean_desc[:160], "tid": tx_id},
                            )
                        fixed += 1
    return fixed
