"""Tests for v3.16.3: Low/Typical/High Scenario Spread & Effective DRIP Compounding Rate (SEC-01 synthetic data)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_flat_everyday_expenses_derive_scenario_spread_and_drip_effective_rate(tmp_path: Path) -> None:
    """Flat everyday spending still yields low < typical < high savings & ending NW; DRIP off lowers effective rate & NW."""
    app = create_app(Settings(data_dir=tmp_path / "vault_v3163", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_r = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Scenario Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert init_r.status_code in (200, 201), init_r.text
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        acc_r = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Synthetic Index Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 50_000_000,
                "visibility": "household",
            },
        )
        assert acc_r.status_code == 201, acc_r.text

        # Seed FLAT everyday expenses (low == typical == high == $3,000) with positive monthly savings
        cf_r = c.put(
            "/api/v1/cashflow/model",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {"name": "Alex Salary", "amount_minor": 1_500_000, "cadence": "monthly", "owner": "Alex"},
                ],
                "fixed_expenses": [{"name": "Housing", "monthly_amount_minor": 300_000}],
                "everyday_expenses": {"low_minor": 300_000, "typical_minor": 300_000, "high_minor": 300_000, "categories": []},
                "sporadic_buckets": [],
            },
        )
        assert cf_r.status_code == 200, cf_r.text

        sim_low = c.post(
            "/api/v1/projections/simulate",
            headers={"X-CSRF-Token": csrf},
            json={"cashflow_scenario": "low", "use_cashflow_savings": True, "horizon_years": 20},
        ).json()
        sim_typ = c.post(
            "/api/v1/projections/simulate",
            headers={"X-CSRF-Token": csrf},
            json={"cashflow_scenario": "typical", "use_cashflow_savings": True, "horizon_years": 20},
        ).json()
        sim_high = c.post(
            "/api/v1/projections/simulate",
            headers={"X-CSRF-Token": csrf},
            json={"cashflow_scenario": "high", "use_cashflow_savings": True, "horizon_years": 20},
        ).json()

        sav_low = sim_low["assumptions_summary"]["effective_monthly_savings_minor"]
        sav_typ = sim_typ["assumptions_summary"]["effective_monthly_savings_minor"]
        sav_high = sim_high["assumptions_summary"]["effective_monthly_savings_minor"]
        assert sav_low < sav_typ < sav_high
        assert (
            sim_low["ending_nominal_net_worth_minor"]
            < sim_typ["ending_nominal_net_worth_minor"]
            < sim_high["ending_nominal_net_worth_minor"]
        )

        # DRIP on vs off: effective_compounding_return_bps and ending NW strictly lower when DRIP is off
        sim_drip_on = c.post(
            "/api/v1/projections/simulate",
            headers={"X-CSRF-Token": csrf},
            json={"horizon_years": 20, "reinvest_dividends": True},
        ).json()
        sim_drip_off = c.post(
            "/api/v1/projections/simulate",
            headers={"X-CSRF-Token": csrf},
            json={"horizon_years": 20, "reinvest_dividends": False},
        ).json()

        rate_on = sim_drip_on["assumptions_summary"]["effective_compounding_return_bps"]
        rate_off = sim_drip_off["assumptions_summary"]["effective_compounding_return_bps"]
        assert rate_off < rate_on
        assert sim_drip_off["ending_nominal_net_worth_minor"] < sim_drip_on["ending_nominal_net_worth_minor"]
