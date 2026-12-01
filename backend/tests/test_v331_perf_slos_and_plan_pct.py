"""Regression tests for v3.3.1: Plan Sankey %, SWR intraday fetch, SQLite lock/headers, and forecast caches (SEC-01)."""

from __future__ import annotations

import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import (
    Account,
    Holding,
    ProjectionSettings,
    Security,
    Transaction,
    User,
)
from app.db.repository import ViewerContext
from app.main import create_app
from app.services import market_data, projection_service
from app.services.analytics import cashflow_sankey, net_worth as nw_mod


@pytest.fixture()
def test_app(tmp_path: Path):
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        res = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Perf Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert res.status_code in (200, 201), res.text
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        yield app, c, csrf


def test_plan_cashflow_sankey_pct_never_exceeds_100(test_app) -> None:
    app, c, csrf = test_app
    # Seed a retirement account and a cashflow plan where expenses + allocs tap savings + employer match
    acc_res = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "fidelity",
            "name": "Synthetic 401k",
            "account_class": "retirement",
            "account_subtype": "401k",
            "is_liability": False,
            "current_balance_minor": 10_000_000,
            "visibility": "household",
        },
    )
    assert acc_res.status_code in (200, 201), acc_res.text
    acc_id = acc_res.json()["id"]

    # Upsert cashflow model with tapped savings and employer match
    cf_res = c.put(
        "/api/v1/cashflow/model",
        headers={"X-CSRF-Token": csrf},
        json={
            "income_streams": [
                {"name": "Salary", "amount_minor": 800_000, "monthly_amount_minor": 800_000, "owner": "Alex"},
            ],
            "fixed_expenses": [
                {"name": "Housing", "monthly_amount_minor": 450_000, "category": "Housing"},
                {"name": "Other Fixed", "monthly_amount_minor": 200_000, "category": "Bills"},
            ],
            "everyday_expenses": {
                "low_minor": 200_000,
                "typical_minor": 250_000,
                "high_minor": 300_000,
                "categories": [],
            },
            "sporadic_reserves": {"monthly_minor": 50_000, "items": []},
            "savings_allocations": [
                {
                    "name": "401k Contrib",
                    "monthly_amount_minor": 150_000,
                    "account_id": acc_id,
                    "source": "employee",
                },
                {
                    "name": "Employer Match",
                    "monthly_amount_minor": 75_000,
                    "account_id": acc_id,
                    "source": "employer_match",
                },
            ],
        },
    )
    assert cf_res.status_code == 200, cf_res.text

    month_str = date.today().strftime("%Y-%m")
    res = c.get("/api/v1/cashflow/summary", params={"month": month_str, "source": "plan"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["data_source"] == "plan"
    assert data["income_total_minor"] >= data["income_minor"]
    nodes = data["sankey_nodes"]
    assert len(nodes) > 0
    for node in nodes:
        assert "pct_of_income_bps" in node
        assert 0 <= node["pct_of_income_bps"] <= 10000, f"Node {node['id']} exceeded 100%: {node['pct_of_income_bps']}"


def test_cashflow_summary_cache_hit_and_invalidation(test_app) -> None:
    app, c, csrf = test_app
    cashflow_sankey._CASHFLOW_SUMMARY_CACHE.clear()

    acc_res = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Synthetic Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 500_000,
            "visibility": "household",
        },
    )
    acc_id = acc_res.json()["id"]
    today = date.today()
    month_str = today.strftime("%Y-%m")

    with Session(app.state.vault_runtime.engine) as db:
        user = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert user is not None
        db.add(
            Transaction(
                household_id=user.household_id,
                account_id=acc_id,
                idempotency_fingerprint="fp-cache-1",
                posted_date=today,
                amount_minor=-5_000,
                merchant_raw="SYNTHETIC GROCERY",
                merchant_normalized="Synthetic Grocery",
                description_raw="SYNTHETIC GROCERY",
                status="posted",
            )
        )
        db.commit()
        ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="test-session")

        res1 = cashflow_sankey.compute_cashflow_summary(db, ctx, "household", month_str)
        assert res1["data_source"] == "actuals"
        assert res1["expense_minor"] == 5_000

        with patch.object(cashflow_sankey, "compute_account_flow_graph", side_effect=AssertionError("Should hit cache")):
            res2 = cashflow_sankey.compute_cashflow_summary(db, ctx, "household", month_str)
            assert res2["expense_minor"] == 5_000

        # Mutate transaction table -> stamp changes -> cache misses and recomputes
        db.add(
            Transaction(
                household_id=user.household_id,
                account_id=acc_id,
                idempotency_fingerprint="fp-cache-2",
                posted_date=today,
                amount_minor=-2_500,
                merchant_raw="SYNTHETIC COFFEE",
                merchant_normalized="Synthetic Coffee",
                description_raw="SYNTHETIC COFFEE",
                status="posted",
            )
        )
        db.commit()
        res3 = cashflow_sankey.compute_cashflow_summary(db, ctx, "household", month_str)
        assert res3["expense_minor"] == 7_500


def test_market_data_ticker_filter_and_swr_intraday(test_app) -> None:
    assert market_data._is_market_ticker("VTI") is True
    assert market_data._is_market_ticker("BRK.B") is True
    assert market_data._is_market_ticker("^GSPC") is True
    assert market_data._is_market_ticker("") is False
    assert market_data._is_market_ticker("CUR:USD") is False
    assert market_data._is_market_ticker("MY529-PLAN") is False
    assert market_data._is_market_ticker("BAD TICKER") is False
    assert market_data._is_market_ticker("TRUST.LONG.CODE") is False

    # Non-market tickers short-circuit without calling yfinance
    assert market_data.default_quote_fetcher(["CUR:USD", "MY529-PLAN"]) == {}

    # SWR intraday: cold cache with allow_blocking=False returns {} immediately and triggers background thread
    with market_data._INTRADAY_CACHE_LOCK:
        market_data._INTRADAY_CACHE.clear()
        market_data._INTRADAY_IN_FLIGHT.clear()

    fake_bars = {"VTI": [(datetime(2026, 4, 1, 10, 0), Decimal("250.00"))]}

    with patch.object(market_data.egress_monitor, "check_outbound", return_value=(True, "ok")), patch.object(
        market_data, "_fetch_intraday_raw_bars", return_value=fake_bars
    ) as mock_fetch:
        t0 = time.perf_counter()
        res_cold = market_data.default_intraday_fetcher(["VTI", "CUR:USD"], "1D", allow_blocking=False)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert res_cold == {}
        assert elapsed_ms < 50.0

        # Wait briefly for daemon thread to finish
        for _ in range(40):
            with market_data._INTRADAY_CACHE_LOCK:
                if ("VTI",) not in market_data._INTRADAY_IN_FLIGHT:
                    break
            time.sleep(0.01)
        assert mock_fetch.call_count == 1

    # Stale cache returns stale data immediately when allow_blocking=False
    with market_data._INTRADAY_CACHE_LOCK:
        market_data._INTRADAY_CACHE[("VTI",)] = (time.monotonic() - 999.0, fake_bars)

    with patch.object(market_data.egress_monitor, "check_outbound", return_value=(False, "blocked")):
        res_stale = market_data.default_intraday_fetcher(["VTI"], "1D", allow_blocking=False)
        assert "VTI" in res_stale
        assert len(res_stale["VTI"]) == 1

    # Blocking fetch clears net_worth._HISTORY_CACHE
    nw_mod._HISTORY_CACHE[("dummy",)] = (time.monotonic(), {"points": []})
    with patch.object(market_data.egress_monitor, "check_outbound", return_value=(True, "ok")), patch(
        "yfinance.download", return_value=None
    ):
        market_data._fetch_intraday_raw_bars(("AAPL",))
        assert nw_mod._HISTORY_CACHE == {}


def test_refresh_portfolio_quotes_releases_db_lock_before_fetch(test_app) -> None:
    app, c, csrf = test_app
    acc_res = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "schwab",
            "name": "Synthetic Brokerage",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 250_000,
            "visibility": "household",
        },
    )
    acc_id = acc_res.json()["id"]

    with Session(app.state.vault_runtime.engine) as db:
        user = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert user is not None
        sec = Security(symbol="VTI", name="Synthetic VTI", asset_class="us_equity")
        db.add(sec)
        db.flush()
        db.add(
            Holding(
                account_id=acc_id,
                security_id=sec.id,
                quantity_decimal="10.0000",
                unit_price_decimal="250.0000",
                market_value_minor=250_000,
                cost_basis_minor=200_000,
                quote_source="manual",
            )
        )
        db.commit()
        ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="test-session")

        in_tx_during_fetch = []

        def _fake_fetcher(syms: list[str]):
            in_tx_during_fetch.append(db.in_transaction())
            return {"VTI": ("255.00", "synthetic", "250.00")}

        out = market_data.refresh_portfolio_quotes(db, ctx, quote_fetcher=_fake_fetcher)
        assert in_tx_during_fetch == [False]
        assert out["updated_count"] == 1


def test_sqlite_busy_timeout_and_cache_headers(test_app) -> None:
    app, c, _csrf = test_app
    with Session(app.state.vault_runtime.engine) as db:
        timeout_ms = db.execute(text("PRAGMA busy_timeout")).scalar()
        assert int(timeout_ms) == 15000

    api_res = c.get("/api/v1/auth/me")
    assert api_res.headers.get("Cache-Control") == "no-store"

    # Non-API, non-assets path (e.g. SPA HTML or docs/404) gets no-cache, no-store, must-revalidate
    spa_res = c.get("/")
    assert spa_res.headers.get("Cache-Control") == "no-cache, no-store, must-revalidate"


def test_projection_forecast_and_monte_carlo_caches(test_app) -> None:
    app, c, csrf = test_app
    projection_service._FORECAST_CACHE.clear()
    projection_service._MONTE_CARLO_CACHE.clear()

    c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "fidelity",
            "name": "Synthetic 401k",
            "account_class": "retirement",
            "account_subtype": "401k",
            "is_liability": False,
            "current_balance_minor": 5_000_000,
            "visibility": "household",
        },
    )

    with Session(app.state.vault_runtime.engine) as db:
        user = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert user is not None
        ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="test-session")

        f1 = projection_service.simulate_forecast(db, ctx, "household")
        mc1 = projection_service.compute_monte_carlo_forecast(db, ctx, "household", years=10, simulations=100)
        assert len(projection_service._FORECAST_CACHE) >= 1
        assert len(projection_service._MONTE_CARLO_CACHE) >= 1

        # Warm calls hit cache without recomputing
        with patch.object(projection_service, "compute_us_benchmark", side_effect=AssertionError("Should hit forecast cache")):
            f2 = projection_service.simulate_forecast(db, ctx, "household")
            assert f2["starting_net_worth_minor"] == f1["starting_net_worth_minor"]

        with patch.object(projection_service, "simulate_forecast", side_effect=AssertionError("Should hit MC cache")):
            mc2 = projection_service.compute_monte_carlo_forecast(db, ctx, "household", years=10, simulations=100)
            assert mc2["final_p50_minor"] == mc1["final_p50_minor"]

        # Mutate ProjectionSettings -> stamp changes -> cache misses
        ps = db.scalar(select(ProjectionSettings).where(ProjectionSettings.household_id == user.household_id))
        assert ps is not None
        ps.inflation_bps = 350
        db.commit()

        f3 = projection_service.simulate_forecast(db, ctx, "household")
        assert f3["assumptions_summary"]["inflation_bps"] == 350
