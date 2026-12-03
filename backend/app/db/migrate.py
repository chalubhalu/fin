"""Vault schema migration runner backed by SQLCipher-safe Alembic revisions.

All new schema changes MUST be authored as Alembic revisions under `backend/alembic/versions/`.
`ensure_schema` retains idempotent pre-Alembic compatibility for older vaults on unlock and
invokes `alembic upgrade head` over the unlocked SQLCipher connection.
"""

from __future__ import annotations

import logging
from datetime import datetime, UTC
from pathlib import Path

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.schema import CreateColumn

from app.db.legacy_backfills import (
    _parse_trailing_money_minor,
    consolidate_similar_categories,
    deduplicate_existing_transactions,
    purge_anomalous_historical_snapshots,
    purge_balance_entry_transactions,
    purge_pdf_txns_covered_by_plaid,
    reclassify_credit_card_autopays,
    unexclude_explicit_rent_and_housing_txns,
)
from app.db.models import Base

__all__ = [
    "_parse_trailing_money_minor",
    "consolidate_similar_categories",
    "deduplicate_existing_transactions",
    "ensure_schema",
    "purge_anomalous_historical_snapshots",
    "purge_balance_entry_transactions",
    "purge_pdf_txns_covered_by_plaid",
    "reclassify_credit_card_autopays",
    "unexclude_explicit_rent_and_housing_txns",
]

log = logging.getLogger("fin.migrate")


def ensure_schema(engine: Engine) -> list[str]:
    """Create missing tables, apply legacy compatibility backfills, and run Alembic upgrade('head')."""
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
                if col.name in existing or col.primary_key:
                    continue
                ddl = str(CreateColumn(col).compile(dialect=dialect))
                if not col.nullable and col.server_default is None:
                    default = _python_default_sql(col)
                    ddl = f"{ddl} DEFAULT {default}" if default is not None else ddl.replace(" NOT NULL", "")
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN {ddl}'))
                changes.append(f"{table.name}.{col.name}")
                log.warning("schema migrated: added column %s.%s", table.name, col.name)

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
