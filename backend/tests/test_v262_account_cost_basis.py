"""v2.6.2 tests: Account-level cost basis only when complete; hide incomplete portfolio total cost basis."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_mixed_cost_basis_hides_portfolio_totals_and_shows_complete_accounts(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v262_mixed_cb", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        acc_a = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()
        c.post(
            f"/api/v1/accounts/{acc_a['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={
                "snapshot_date": date.today().isoformat(),
                "balance_minor": 10_000_000,
                "holdings": [
                    {
                        "symbol": "VOO",
                        "name": "Vanguard S&P 500 ETF",
                        "asset_class": "us_equity",
                        "quantity_decimal": "200",
                        "unit_price_decimal": "500.00",
                        "cost_basis_minor": 8_000_000,
                    }
                ],
            },
        )

        acc_b = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Fidelity 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 30_000_000,
                "visibility": "household",
            },
        ).json()
        c.post(
            f"/api/v1/accounts/{acc_b['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={
                "snapshot_date": date.today().isoformat(),
                "balance_minor": 30_000_000,
                "holdings": [
                    {
                        "symbol": "VTI",
                        "name": "Vanguard Total Stock Market ETF",
                        "asset_class": "us_equity",
                        "quantity_decimal": "1000",
                        "unit_price_decimal": "300.00",
                        "cost_basis_minor": None,
                    }
                ],
            },
        )

        res = c.get("/api/v1/portfolio/summary?scope=household")
        assert res.status_code == 200
        summary = res.json()

        assert summary["total_value_minor"] == 40_000_000
        assert summary["has_complete_cost_basis"] is False
        assert summary["total_cost_basis_minor"] is None
        assert summary["unrealized_gain_minor"] is None
        assert summary["unrealized_gain_bps"] is None

        summaries = summary["account_summaries"]
        assert len(summaries) == 2

        # Sorted by market_value_minor descending: Fidelity 401(k) ($300k) then Schwab Brokerage ($100k)
        b_sum, a_sum = summaries[0], summaries[1]
        assert b_sum["account_id"] == acc_b["id"]
        assert b_sum["account_name"] == "Fidelity 401(k)"
        assert b_sum["account_type"] == "retirement"
        assert b_sum["market_value_minor"] == 30_000_000
        assert b_sum["weight_bps"] == 7500
        assert b_sum["holdings_count"] == 1
        assert b_sum["has_complete_cost_basis"] is False
        assert b_sum["cost_basis_minor"] is None
        assert b_sum["unrealized_gain_minor"] is None
        assert b_sum["unrealized_gain_bps"] is None

        assert a_sum["account_id"] == acc_a["id"]
        assert a_sum["account_name"] == "Schwab Brokerage"
        assert a_sum["account_type"] == "taxable_brokerage"
        assert a_sum["market_value_minor"] == 10_000_000
        assert a_sum["weight_bps"] == 2500
        assert a_sum["holdings_count"] == 1
        assert a_sum["has_complete_cost_basis"] is True
        assert a_sum["cost_basis_minor"] == 8_000_000
        assert a_sum["unrealized_gain_minor"] == 2_000_000
        assert a_sum["unrealized_gain_bps"] == 2500


def test_complete_cost_basis_populates_portfolio_and_account_totals(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v262_complete_cb", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        acc_a = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()
        c.post(
            f"/api/v1/accounts/{acc_a['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={
                "snapshot_date": date.today().isoformat(),
                "balance_minor": 10_000_000,
                "holdings": [
                    {
                        "symbol": "VOO",
                        "name": "Vanguard S&P 500 ETF",
                        "asset_class": "us_equity",
                        "quantity_decimal": "200",
                        "unit_price_decimal": "500.00",
                        "cost_basis_minor": 8_000_000,
                    }
                ],
            },
        )

        acc_b = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Fidelity Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 30_000_000,
                "visibility": "household",
            },
        ).json()
        c.post(
            f"/api/v1/accounts/{acc_b['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={
                "snapshot_date": date.today().isoformat(),
                "balance_minor": 30_000_000,
                "holdings": [
                    {
                        "symbol": "VTI",
                        "name": "Vanguard Total Stock Market ETF",
                        "asset_class": "us_equity",
                        "quantity_decimal": "1000",
                        "unit_price_decimal": "300.00",
                        "cost_basis_minor": 22_000_000,
                    }
                ],
            },
        )

        res = c.get("/api/v1/portfolio/summary?scope=household")
        assert res.status_code == 200
        summary = res.json()

        assert summary["total_value_minor"] == 40_000_000
        assert summary["has_complete_cost_basis"] is True
        assert summary["total_cost_basis_minor"] == 30_000_000
        assert summary["unrealized_gain_minor"] == 10_000_000
        assert summary["unrealized_gain_bps"] == 3333

        assert len(summary["account_summaries"]) == 2
        assert all(s["has_complete_cost_basis"] is True for s in summary["account_summaries"])
        assert summary["account_summaries"][0]["cost_basis_minor"] == 22_000_000
        assert summary["account_summaries"][0]["unrealized_gain_minor"] == 8_000_000
        assert summary["account_summaries"][1]["cost_basis_minor"] == 8_000_000
        assert summary["account_summaries"][1]["unrealized_gain_minor"] == 2_000_000
