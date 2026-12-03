"""Lightweight, additive schema auto-migration for existing encrypted vaults.

`Base.metadata.create_all` only runs at vault init, so vaults created by an older release
lack tables/columns added later. On every unlock we (1) create any missing tables and
(2) add any missing columns to existing tables (additive only, never destructive).
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from uuid import uuid4

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.schema import CreateColumn

from app.db.models import Base

log = logging.getLogger("fin.migrate")


def ensure_schema(engine: Engine) -> list[str]:
    """Create missing tables and add missing columns. Returns descriptions of changes made."""
    changes: list[str] = []
    with engine.begin() as conn:
        ddl_row = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='plaid_configs'")
        ).scalar_one_or_none()
        if ddl_row is not None and "owner_user_id" not in ddl_row:
            conn.execute(
                text(
                    """
                    CREATE TABLE plaid_configs_new (
                        id VARCHAR(36) NOT NULL PRIMARY KEY,
                        household_id VARCHAR(36) NOT NULL REFERENCES households(id) ON DELETE CASCADE,
                        owner_user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        env VARCHAR(24) NOT NULL,
                        client_id_masked VARCHAR(64) NOT NULL,
                        encrypted_secret_blob BLOB NOT NULL,
                        nonce BLOB NOT NULL,
                        updated_at VARCHAR(40) NOT NULL,
                        CONSTRAINT uq_plaid_config_owner UNIQUE (household_id, owner_user_id)
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO plaid_configs_new (
                        id, household_id, owner_user_id, env, client_id_masked, encrypted_secret_blob, nonce, updated_at
                    )
                    SELECT
                        id,
                        household_id,
                        (SELECT id FROM users WHERE users.household_id = plaid_configs.household_id ORDER BY created_at ASC LIMIT 1),
                        env,
                        client_id_masked,
                        encrypted_secret_blob,
                        nonce,
                        updated_at
                    FROM plaid_configs
                    WHERE EXISTS (SELECT 1 FROM users WHERE users.household_id = plaid_configs.household_id)
                    """
                )
            )
            conn.execute(text("DROP TABLE plaid_configs"))
            conn.execute(text("ALTER TABLE plaid_configs_new RENAME TO plaid_configs"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_plaid_configs_household_id ON plaid_configs (household_id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_plaid_configs_owner_user_id ON plaid_configs (owner_user_id)"))
            changes.append("plaid_configs.owner_user_id")
            log.warning("schema migrated: rebuilt plaid_configs with owner_user_id")

    Base.metadata.create_all(engine)  # creates only missing tables

    insp = inspect(engine)
    dialect = engine.dialect
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                if col.primary_key:
                    continue
                ddl = str(CreateColumn(col).compile(dialect=dialect))
                # SQLite cannot add NOT NULL columns without a default; relax if needed.
                if not col.nullable and col.server_default is None:
                    default = _python_default_sql(col)
                    ddl = f"{ddl} DEFAULT {default}" if default is not None else ddl.replace(" NOT NULL", "")
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN {ddl}'))
                changes.append(f"{table.name}.{col.name}")
                log.warning("schema migrated: added column %s.%s", table.name, col.name)

        # Backfill legacy NULLs safely on upgraded vaults (v0.8.1)
        backfills = [
            "UPDATE accounts SET visibility = 'household' WHERE visibility IS NULL OR visibility = ''",
            "UPDATE accounts SET ownership_scope = 'individual' WHERE ownership_scope IS NULL OR ownership_scope = ''",
            "UPDATE accounts SET currency = 'USD' WHERE currency IS NULL OR currency = ''",
            "UPDATE accounts SET is_suppressed = 0 WHERE is_suppressed IS NULL",
            "UPDATE accounts SET is_active = 1 WHERE is_active IS NULL",
            "UPDATE accounts SET is_hidden = 0 WHERE is_hidden IS NULL",
            "UPDATE accounts SET sync_health = 'manual' WHERE sync_health IS NULL OR sync_health = ''",
            "UPDATE holdings SET cost_basis_method = 'manual' WHERE cost_basis_method IS NULL OR cost_basis_method = ''",
            "UPDATE holdings SET price_is_stale = 0 WHERE price_is_stale IS NULL",
            "UPDATE holdings SET quote_source = 'manual' WHERE quote_source IS NULL OR quote_source = ''",
            "UPDATE transactions SET is_quarantined = 0 WHERE is_quarantined IS NULL",
            "UPDATE transactions SET is_internal_transfer = 0 WHERE is_internal_transfer IS NULL",
            "UPDATE transactions SET is_excluded_from_cashflow = 0 WHERE is_excluded_from_cashflow IS NULL",
            "UPDATE transactions SET is_reviewed = 0 WHERE is_reviewed IS NULL",
            "UPDATE transactions SET currency = 'USD' WHERE currency IS NULL OR currency = ''",
            "UPDATE categorization_rules SET match_combinator = 'AND' WHERE match_combinator IS NULL OR match_combinator = ''",
            "UPDATE institution_connections SET institution_id = 'schwab' WHERE lower(display_name) LIKE '%schwab%' AND institution_id != 'schwab'",
            "UPDATE accounts SET institution_id = 'schwab' WHERE (lower(name) LIKE '%schwab%' OR connection_id IN (SELECT id FROM institution_connections WHERE institution_id = 'schwab')) AND institution_id = 'bofa'",
        ]
        for sql in backfills:
            conn.execute(text(sql))
        existing_rule_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(categorization_rules)"))}
        rule_col_ddls = {
            "account_id": "VARCHAR(36) REFERENCES accounts(id) ON DELETE CASCADE",
            "match_field_2": "VARCHAR(24)",
            "match_operator_2": "VARCHAR(24)",
            "match_value_2": "VARCHAR(256)",
            "match_combinator": "VARCHAR(8) NOT NULL DEFAULT 'AND'",
            "amount_direction": "VARCHAR(16)",
            "stop_processing": "BOOLEAN NOT NULL DEFAULT 1",
        }
        for col_name, col_ddl in rule_col_ddls.items():
            if col_name not in existing_rule_cols:
                conn.execute(text(f'ALTER TABLE categorization_rules ADD COLUMN {col_name} {col_ddl}'))
                changes.append(f"categorization_rules.{col_name}")
        existing_tx_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(transactions)"))}
        tx_col_ddls = {
            "parent_transaction_id": "VARCHAR(36)",
            "tags_json": "TEXT NOT NULL DEFAULT '[]'",
            "receipt_document_id": "VARCHAR(36)",
        }
        for col_name, col_ddl in tx_col_ddls.items():
            if col_name not in existing_tx_cols:
                conn.execute(text(f"ALTER TABLE transactions ADD COLUMN {col_name} {col_ddl}"))
                changes.append(f"transactions.{col_name}")
        existing_paystub_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(paystub_snapshots)"))}
        paystub_col_ddls = {
            "source_document_id": "VARCHAR(36) REFERENCES vault_documents(id) ON DELETE SET NULL",
            "source_document_title": "VARCHAR(240)",
            "ytd_employer_401k_match_minor": "BIGINT NOT NULL DEFAULT 0",
        }
        for col_name, col_ddl in paystub_col_ddls.items():
            if col_name not in existing_paystub_cols:
                conn.execute(text(f"ALTER TABLE paystub_snapshots ADD COLUMN {col_name} {col_ddl}"))
                changes.append(f"paystub_snapshots.{col_name}")
        existing_quote_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(security_quotes)"))}
        if "previous_close_decimal" not in existing_quote_cols:
            conn.execute(text("ALTER TABLE security_quotes ADD COLUMN previous_close_decimal TEXT"))
            changes.append("security_quotes.previous_close_decimal")
        purge_balance_entry_transactions(conn)
        purge_anomalous_historical_snapshots(conn)
        reclassify_credit_card_autopays(conn)
        purge_pdf_txns_covered_by_plaid(conn)
        consolidate_similar_categories(conn)
        deduplicate_existing_transactions(conn)
        unexclude_explicit_rent_and_housing_txns(conn)
        for idx_sql in (
            "CREATE INDEX IF NOT EXISTS ix_tx_account_posted_status ON transactions(account_id, posted_date, status)",
            "CREATE INDEX IF NOT EXISTS ix_bsnap_account_date ON balance_snapshots(account_id, snapshot_date)",
            "CREATE INDEX IF NOT EXISTS ix_holding_account_sec ON holdings(account_id, security_id)",
            "CREATE INDEX IF NOT EXISTS ix_tx_parent_id ON transactions(parent_transaction_id)",
        ):
            conn.execute(text(idx_sql))

        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version TEXT PRIMARY KEY, "
                "applied_at TEXT NOT NULL"
                ")"
            )
        )
        now_mig_iso = datetime.now(UTC).isoformat()
        for mig_ver in ("v3_3_1_baseline", "v3_3_2_review_mitigations"):
            conn.execute(
                text(
                    "INSERT OR IGNORE INTO schema_migrations (version, applied_at) "
                    "VALUES (:ver, :ts)"
                ),
                {"ver": mig_ver, "ts": now_mig_iso},
            )
        _run_alembic_migrations(conn, changes)
    return changes


def _run_alembic_migrations(conn, changes: list[str]) -> None:  # type: ignore[no-untyped-def]
    """Auto-stamp legacy vaults on v3.5.0 baseline and run Alembic upgrade('head') over unlocked SQLCipher conn."""
    backend_dir = Path(__file__).resolve().parents[2]
    alembic_ini = backend_dir / "alembic.ini"
    alembic_dir = backend_dir / "alembic"
    if not alembic_ini.exists() or not alembic_dir.exists():
        return

    cfg = AlembicConfig(str(alembic_ini))
    cfg.set_main_option("script_location", str(alembic_dir))
    cfg.attributes["connection"] = conn

    has_alembic_tbl = (
        conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'")
        ).scalar_one_or_none()
        is not None
    )
    alembic_rows = (
        conn.execute(text("SELECT COUNT(*) FROM alembic_version")).scalar_one()
        if has_alembic_tbl
        else 0
    )
    legacy_count = conn.execute(text("SELECT COUNT(*) FROM schema_migrations")).scalar_one()
    if alembic_rows == 0 and legacy_count > 0:
        alembic_command.stamp(cfg, "0001_v350_baseline")
        changes.append("alembic.stamp:0001_v350_baseline")

    alembic_command.upgrade(cfg, "head")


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


def _python_default_sql(col) -> str | None:  # type: ignore[no-untyped-def]
    d = col.default
    if d is None or not getattr(d, "is_scalar", False):
        return None
    val = d.arg
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, str):
        return "'" + val.replace("'", "''") + "'"
    return None
