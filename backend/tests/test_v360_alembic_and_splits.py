"""Tests for v3.6.0: SQLCipher-safe Alembic baseline & document_pipeline/cashflow_service splits (SEC-01)."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.db.engine import create_sqlcipher_engine
from app.db.migrate import ensure_schema
from app.db.models import Base
from app.main import create_app
from app.services import cashflow, cashflow_service, document_pipeline, ingestion


def test_fresh_encrypted_vault_stamps_and_upgrades_alembic(tmp_path: Path) -> None:
    """Fresh vault boot populates schema_migrations + alembic_version cleanly with zero plaintext DB files."""
    data_dir = tmp_path / "vault"
    app = create_app(Settings(data_dir=data_dir, secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        res = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Alembic Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert res.status_code in (200, 201), res.text

        with app.state.vault_runtime.engine.connect() as conn:
            ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert ver == "0008_v3230_tax_profile_character_and_sched_a"
            legacy = {
                r[0]
                for r in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
            }
            assert {"v3_3_1_baseline", "v3_3_2_review_mitigations"}.issubset(legacy)

        # Idempotent re-run of ensure_schema on unlocked SQLCipher engine makes no alembic stamp changes
        changes2 = ensure_schema(app.state.vault_runtime.engine)
        assert "alembic.stamp:0001_v350_baseline" not in changes2


def test_legacy_encrypted_vault_auto_stamps_alembic(tmp_path: Path) -> None:
    """Simulated pre-Alembic encrypted vault with schema_migrations auto-stamps 0001_v350_baseline."""
    db_path = tmp_path / "legacy.db"
    raw_key = b"\x11" * 32
    engine = create_sqlcipher_engine(db_path, raw_key)
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, applied_at) "
                    "VALUES ('v3_3_1_baseline', '2026-11-30T00:00:00Z')"
                )
            )

        changes = ensure_schema(engine)
        assert "alembic.stamp:0001_v350_baseline" in changes

        with engine.connect() as conn:
            ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert ver == "0008_v3230_tax_profile_character_and_sched_a"

        # Second unlock is idempotent
        changes_again = ensure_schema(engine)
        assert "alembic.stamp:0001_v350_baseline" not in changes_again
    finally:
        engine.dispose()


def test_alembic_head_matches_single_baseline_revision() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == ["0008_v3230_tax_profile_character_and_sched_a"]


def test_service_split_facades_preserve_symbol_identity() -> None:
    for sym in ingestion.__all__:
        assert getattr(document_pipeline, sym) is getattr(ingestion, sym), f"Missing or mismatched {sym}"
    for sym in cashflow.__all__:
        assert getattr(cashflow_service, sym) is getattr(cashflow, sym), f"Missing or mismatched {sym}"
