"""Hostile legacy vault regression test (v0.8.1): NULL/legacy columns + empty profile across all 3 scopes."""

from __future__ import annotations

from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def test_v081_hostile_nulls_and_incomplete_profile_all_scopes(tmp_path: Path) -> None:
    """Ensure legacy NULLs & completely unconfigured profiles never 500 or emit NaN/Infinity across all 3 scopes."""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    settings = Settings(data_dir=tmp_path / "hostile_v081", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as client:
        r_init = client.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Legacy Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "correct-horse-battery-staple",
            },
        )
        assert r_init.status_code == 201
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        h = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

        # Seed account, holding with no cost basis, and transaction
        acct = client.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "vanguard",
                "name": "Legacy Vanguard",
                "mask_last4": "0001",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
            },
        ).json()["id"]
        client.post(
            f"/api/v1/accounts/{acct}/snapshots",
            headers=h,
            json={
                "snapshot_date": "2026-01-31",
                "balance_minor": 1_000_000,
                "holdings": [
                    {
                        "symbol": "VTI",
                        "name": "Vanguard Total Stock",
                        "asset_class": "equity",
                        "quantity_decimal": "10",
                        "unit_price_decimal": "100.00",
                        "cost_basis_minor": None,
                    }
                ],
            },
        )

        # Simulate hostile legacy NULLs in newer columns where SQLite allows NULL
        with app.state.vault_runtime.session_factory() as db:
            db.execute(text("UPDATE users SET birth_year = NULL"))
            db.execute(text("UPDATE accounts SET custom_institution_name = NULL, connection_id = NULL, earliest_trusted_sync_date = NULL"))
            db.execute(text("UPDATE holdings SET quote_as_of = NULL, cost_basis_minor = NULL"))
            db.commit()

        # Re-run migrate.ensure_schema (idempotent backfill check)
        from app.db.migrate import ensure_schema  # type: ignore[import-not-found]
        ensure_schema(app.state.vault_runtime.engine)

        # Sweep all scoped endpoints across all 3 scopes (household, mine, partner)
        for scope in ("household", "mine", "partner"):
            for ep in (
                f"/api/v1/accounts?scope={scope}",
                f"/api/v1/net-worth/summary?scope={scope}",
                f"/api/v1/net-worth/history?scope={scope}&range=1Y",
                f"/api/v1/portfolio/summary?scope={scope}",
                f"/api/v1/portfolio/holdings?scope={scope}",
                f"/api/v1/portfolio/performance?scope={scope}",
                f"/api/v1/portfolio/growth-inflows?scope={scope}",
                f"/api/v1/transactions?scope={scope}",
                f"/api/v1/cashflow/summary?scope={scope}&month=2026-11",
                f"/api/v1/budgets/flex?month=2026-11&scope={scope}",
                f"/api/v1/projections/forecast?scope={scope}",
                f"/api/v1/advisor/recommendations?scope={scope}",
            ):
                resp = client.get(ep)
                assert resp.status_code == 200, f"{ep} -> {resp.status_code} {resp.text}"
                assert "NaN" not in resp.text and "Infinity" not in resp.text

        # Sweep unscoped endpoints with zero tax/demographics/connections/rules/milestones configured
        for ep in (
            "/api/v1/connections",
            "/api/v1/rules",
            "/api/v1/tax/profile",
            "/api/v1/tax/paystubs",
            "/api/v1/tax/estimate?tax_year=2026",
            "/api/v1/projections/assumptions",
            "/api/v1/projections/milestones",
            "/api/v1/household/summary",
            "/api/v1/household/demographics",
            "/api/v1/system/deployment-status",
        ):
            resp = client.get(ep)
            assert resp.status_code == 200, f"{ep} -> {resp.status_code} {resp.text}"
            assert "NaN" not in resp.text and "Infinity" not in resp.text
