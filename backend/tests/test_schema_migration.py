"""Existing vaults from older releases must auto-migrate on unlock (additive only)."""

from pathlib import Path

from sqlalchemy import inspect, text

from app.db.engine import create_sqlcipher_engine
from app.db.migrate import ensure_schema
from app.db.models import Base


def test_ensure_schema_adds_missing_tables_and_columns(tmp_path: Path) -> None:
    engine = create_sqlcipher_engine(tmp_path / "old.sqlcipher", b"\x01" * 32)
    Base.metadata.create_all(engine)
    # Simulate an older release: drop a newer table and a newer column.
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS advisor_dismissals"))
        conn.execute(text("ALTER TABLE transactions DROP COLUMN is_quarantined"))
    insp = inspect(engine)
    assert not insp.has_table("advisor_dismissals")
    assert "is_quarantined" not in {c["name"] for c in insp.get_columns("transactions")}

    changes = ensure_schema(engine)

    insp = inspect(engine)
    assert insp.has_table("advisor_dismissals")
    assert "is_quarantined" in {c["name"] for c in insp.get_columns("transactions")}
    assert "transactions.is_quarantined" in changes
    assert ensure_schema(engine) == []  # idempotent


def test_legacy_null_backfill_and_incomplete_profile(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from tests.conftest import init_and_get_csrf

    settings = Settings(data_dir=tmp_path / "legacy_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c)

        # Empty/incomplete profile: forecast, tax/estimate, advisor, flex budget all return 200
        tax = c.get("/api/v1/tax/estimate?tax_year=2026")
        assert tax.status_code == 200
        assert tax.json()["status"] == "needs_setup"
        assert "paystub_or_income" in tax.json()["missing"]

        fc = c.get("/api/v1/projections/forecast?scope=household")
        assert fc.status_code == 200
        assert fc.json()["status"] == "needs_setup"

        adv = c.get("/api/v1/advisor/recommendations?scope=household")
        assert adv.status_code == 200
        assert any(r["id"].startswith("tax-setup-paystub") for r in adv.json()["recommendations"])

        # Add an account, then force legacy NULLs in DB and re-run ensure_schema backfill
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Legacy Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 100000,
            },
        ).json()

        engine = app.state.vault_runtime.engine
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE accounts SET visibility = '', ownership_scope = '', currency = '', sync_health = '' WHERE id = :id"),
                {"id": acc["id"]},
            )
        ensure_schema(engine)

        refetched = c.get("/api/v1/accounts?scope=household").json()["accounts"][0]
        assert refetched["visibility"] == "household"
        assert refetched["ownership_scope"] == "individual"
        assert refetched["currency"] == "USD"
        assert refetched["sync_health"] == "manual"
