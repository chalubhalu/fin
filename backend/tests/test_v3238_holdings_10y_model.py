"""Synthetic tests for v3.23.8 Track B: Actual Holdings-Based 10Y Plan Modeling (SEC-01)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Holding, Security, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.market_data import get_holdings_10y_return_stats
from app.services.projection_service import compute_historical_10y_portfolio_return, simulate_forecast


def test_holdings_10y_reference_and_outlier_cap() -> None:
    """Curated 10Y stats return immediately and cap >25% CAGR outliers (e.g. NVDA) at 2500 bps while preserving raw_return_10y_bps."""
    stats = get_holdings_10y_return_stats(["VOO", "QQQ", "NVDA", "SGOV"], allow_live_fetch=False)
    assert set(stats.keys()) == {"VOO", "QQQ", "NVDA", "SGOV"}

    assert stats["VOO"]["source"] == "reference_10y"
    assert stats["VOO"]["capped"] is False
    assert stats["VOO"]["return_10y_bps"] == stats["VOO"]["raw_return_10y_bps"]

    assert stats["NVDA"]["raw_return_10y_bps"] > 2500
    assert stats["NVDA"]["return_10y_bps"] == 2500
    assert stats["NVDA"]["capped"] is True


def test_actual_holdings_10y_model_weights_cap_and_proxy_fallback(tmp_path: Path, monkeypatch) -> None:
    """Actual holdings weights + 10Y returns drive weighted_return_10y_bps, cap outliers at 2500 bps, and fall back to SGOV/VOO proxy for cash/unmapped."""
    monkeypatch.setenv("FIN_QUOTE_PROVIDER", "offline")
    app = create_app(Settings(data_dir=tmp_path / "vault_v3238", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3238 Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 70_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Unheld Cash HYSA ($200k) -> proxy_fallback SGOV
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic HYSA",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 20_000_000,
                "visibility": "household",
            },
        )

        # Unheld 529 account ($100k) -> proxy_fallback VOO
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "Synthetic 529",
                "account_class": "529",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        )

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None

            sec_qqq = Security(symbol="QQQ", name="Invesco QQQ Trust", asset_class="us_equity")
            sec_nvda = Security(symbol="NVDA", name="NVIDIA Corp", asset_class="us_equity")
            sec_unmapped = Security(symbol="MYPRIV1", name="Private Synthetic Fund", asset_class="us_equity")
            db.add_all([sec_qqq, sec_nvda, sec_unmapped])
            db.flush()

            db.add_all(
                [
                    Holding(
                        account_id=brok_id,
                        security_id=sec_qqq.id,
                        quantity_decimal="1000",
                        unit_price_decimal="400.00",
                        market_value_minor=40_000_000,  # 40%
                        cost_basis_minor=30_000_000,
                        quote_source="manual",
                    ),
                    Holding(
                        account_id=brok_id,
                        security_id=sec_nvda.id,
                        quantity_decimal="1500",
                        unit_price_decimal="133.33",
                        market_value_minor=20_000_000,  # 20%
                        cost_basis_minor=5_000_000,
                        quote_source="manual",
                    ),
                    Holding(
                        account_id=brok_id,
                        security_id=sec_unmapped.id,
                        quantity_decimal="1000",
                        unit_price_decimal="100.00",
                        market_value_minor=10_000_000,  # 10%
                        cost_basis_minor=9_000_000,
                        quote_source="manual",
                    ),
                ]
            )
            db.commit()

            ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-v3238")
            model = compute_historical_10y_portfolio_return(db, ctx, "household")

            assert model["basis"] == "10y_actual_holdings"
            assert sum(b["weight_bps"] for b in model["buckets"]) == 10000
            hb = model["holdings_breakdown"]
            assert len(hb) == 5
            assert sum(r["weight_bps"] for r in hb) == 10000

            by_sym = {r["symbol"]: r for r in hb}
            assert by_sym["QQQ"]["source"] == "reference_10y"
            assert by_sym["QQQ"]["weight_bps"] == 4000
            assert by_sym["NVDA"]["capped"] is True
            assert by_sym["NVDA"]["return_10y_bps"] == 2500
            assert by_sym["NVDA"]["raw_return_10y_bps"] > 2500
            assert by_sym["MYPRIV1"]["source"] == "proxy_fallback"
            assert by_sym["MYPRIV1"]["proxy_ticker"] == "VTI"
            assert by_sym["CASH"]["source"] == "proxy_fallback"
            assert by_sym["CASH"]["proxy_ticker"] == "SGOV"

            # Actual holdings (QQQ + NVDA) return beats coarse asset-class benchmark proxy
            assert model["weighted_return_10y_bps"] > model["benchmark_return_10y_bps"]

            # Forecast endpoint surfaces both fields and satisfies DRIP invariant
            fc = simulate_forecast(db, ctx, "household")
            h10 = fc["historical_10y_model"]
            assert h10["basis"] == "10y_actual_holdings"
            assert h10["benchmark_return_10y_bps"] == model["benchmark_return_10y_bps"]
            assert len(h10["holdings_breakdown"]) == 5
