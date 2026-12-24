"""Synthetic tests for v3.25.1 Track B: 1-Tap Plan Toggle Between Current Portfolio and SPY (SEC-01)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_v3251_plan_spy_toggle_simulate_and_monte_carlo(tmp_path: Path, monkeypatch) -> None:
    """Verify SPY 10Y fields in historical_10y_model, POST /projections/simulate benchmark_mode='spy' (DRIP ON & OFF), and GET /projections/monte-carlo?benchmark_mode=spy."""
    monkeypatch.setenv("FIN_QUOTE_PROVIDER", "offline")
    app = create_app(Settings(data_dir=tmp_path / "vault_v3251", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3251 Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 50_000_000,
                "visibility": "household",
            },
        )

        # 1. Default forecast exposes spy_10y_return_bps == 1330, spy_dividend_yield_bps == 140, benchmark_mode == "portfolio"
        r_def = c.get("/api/v1/projections/forecast", params={"scope": "household"})
        assert r_def.status_code == 200, r_def.text
        def_body = r_def.json()
        assert def_body["benchmark_mode"] == "portfolio"
        h10 = def_body["historical_10y_model"]
        assert h10["spy_10y_return_bps"] == 1330
        assert h10["spy_dividend_yield_bps"] == 140

        # 2. POST /api/v1/projections/simulate with benchmark_mode="spy" (DRIP ON -> 1330 bps)
        r_spy_on = c.post(
            "/api/v1/projections/simulate",
            headers={"X-CSRF-Token": csrf},
            json={"benchmark_mode": "spy", "reinvest_dividends": True},
        )
        assert r_spy_on.status_code == 200, r_spy_on.text
        spy_on = r_spy_on.json()
        assert spy_on["benchmark_mode"] == "spy"
        assert spy_on["effective_unified_return_bps"] == 1330
        assert spy_on["assumptions_summary"]["effective_compounding_return_bps"] == 1330

        # 3. POST /api/v1/projections/simulate with benchmark_mode="spy" & reinvest_dividends=False -> 1330 - 140 = 1190 bps
        r_spy_off = c.post(
            "/api/v1/projections/simulate",
            headers={"X-CSRF-Token": csrf},
            json={"benchmark_mode": "spy", "reinvest_dividends": False},
        )
        assert r_spy_off.status_code == 200, r_spy_off.text
        spy_off = r_spy_off.json()
        assert spy_off["benchmark_mode"] == "spy"
        assert spy_off["effective_unified_return_bps"] == 1330
        assert spy_off["assumptions_summary"]["effective_compounding_return_bps"] == 1190
        assert spy_off["ending_nominal_net_worth_minor"] < spy_on["ending_nominal_net_worth_minor"]

        # 4. GET /api/v1/projections/monte-carlo?benchmark_mode=spy -> 1330 bps return, 1550 bps volatility
        r_mc_spy = c.get(
            "/api/v1/projections/monte-carlo",
            params={"scope": "household", "years": 20, "benchmark_mode": "spy"},
        )
        assert r_mc_spy.status_code == 200, r_mc_spy.text
        mc_spy = r_mc_spy.json()
        assert mc_spy["benchmark_mode"] == "spy"
        assert mc_spy["effective_return_bps"] == 1330
        assert mc_spy["volatility_bps"] == 1550
