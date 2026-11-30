"""v2.26.0 tests: High-resolution 1D/1W/1M/1Y Net Worth series & exact final-point parity."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Holding, Security, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.analytics.net_worth import (
    compute_net_worth_history,
    compute_net_worth_summary,
    compute_net_worth_timeseries,
)
from tests.conftest import init_and_get_csrf


def test_1d_mocked_intraday_bars_and_summary_parity(tmp_path: Path) -> None:
    """1D with mocked 15m intraday bars yields >=20 intraday points reflecting ticker shifts & exact summary parity."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 5_000_000,  # $50,000 constant base
                "visibility": "household",
            },
        )
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 25_000_000,  # $250,000 live holdings
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            sec = Security(symbol="VTI", name="Vanguard Total Stock Market ETF", asset_class="us_equity")
            db.add(sec)
            db.flush()
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec.id,
                    quantity_decimal="1000.0000",
                    unit_price_decimal="250.0000",
                    market_value_minor=25_000_000,
                    quote_source="manual",
                )
            )
            db.commit()

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")

            today = date.today()
            base_dt = datetime(today.year, today.month, today.day, 9, 30, 0)
            mock_bars = [
                (
                    (base_dt + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%S"),
                    Decimal("248.00") + Decimal(i) * Decimal("0.10"),
                )
                for i in range(26)
            ]

            def _mock_intraday(symbols: list[str], rk: str) -> dict[str, list[tuple[str, Decimal]]]:
                assert "VTI" in symbols
                assert rk == "1D"
                return {"VTI": mock_bars}

            summary = compute_net_worth_summary(db, vctx, "household")
            ts_1d = compute_net_worth_timeseries(db, vctx, "household", "1D", intraday_fetcher=_mock_intraday)
            hist_1d = compute_net_worth_history(db, vctx, "household", "1D", intraday_fetcher=_mock_intraday)

            pts_ts = ts_1d["points"]
            pts_hist = hist_1d["points"]
            assert len(pts_ts) >= 20
            assert len(pts_hist) >= 20
            assert "T" in pts_ts[0]["date"]
            # First point reflects 248.00 * 1000 + 50,000 = 298,000 (29,800,000)
            assert pts_ts[0]["net_worth_minor"] == 29_800_000
            # Final point anchored to guarded summary NW (300,000 = 30,000,000)
            assert pts_ts[-1]["net_worth_minor"] == summary["net_worth_minor"]
            assert pts_hist[-1]["net_worth_minor"] == summary["net_worth_minor"]


def test_offline_range_resolutions_1d_1w_1m_1y(tmp_path: Path) -> None:
    """Offline fallback yields >=12 points for 1D, >=25 for 1W, >=30 for 1M, >=90 for 1Y with exact summary parity."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 12_000_000,
                "visibility": "household",
            },
        )

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")
            summary = compute_net_worth_summary(db, vctx, "household")

            offline = lambda _syms, _rk: {}  # noqa: E731
            ts_1d = compute_net_worth_timeseries(db, vctx, "household", "1D", intraday_fetcher=offline)["points"]
            ts_1w = compute_net_worth_timeseries(db, vctx, "household", "1W", intraday_fetcher=offline)["points"]
            ts_1m = compute_net_worth_timeseries(db, vctx, "household", "1M")["points"]
            ts_1y = compute_net_worth_timeseries(db, vctx, "household", "1Y")["points"]

            assert len(ts_1d) >= 12
            assert len(ts_1w) >= 25
            assert len(ts_1m) >= 30
            assert len(ts_1y) >= 90

            assert ts_1d[-1]["net_worth_minor"] == summary["net_worth_minor"]
            assert ts_1w[-1]["net_worth_minor"] == summary["net_worth_minor"]
            assert ts_1m[-1]["net_worth_minor"] == summary["net_worth_minor"]
            assert ts_1y[-1]["net_worth_minor"] == summary["net_worth_minor"]
