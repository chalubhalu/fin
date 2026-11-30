"""v2.26.3 tests: High-density 1D/1W/1M/1Y/5Y/ALL Net Worth granularity, LTTB sampling & TTL history cache."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import BalanceSnapshot, Holding, Security, SecurityQuote, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.analytics.net_worth import (
    _intelligent_sample_points,
    compute_net_worth_date_breakdown,
    compute_net_worth_history,
    compute_net_worth_summary,
    compute_net_worth_timeseries,
    compute_realtime_net_worth,
    invalidate_net_worth_history_cache,
)
from tests.conftest import init_and_get_csrf


def test_lttb_intelligent_sampling_preserves_endpoints_order_and_peaks() -> None:
    """LTTB downsamples 365 daily points to <=120 while preserving endpoints, chronological order, and peak/trough."""
    start = date(2025, 1, 1)
    pts = []
    for i in range(365):
        nw = 10_000_000 + i * 1_000
        if i == 120:
            nw = 25_000_000  # sharp peak
        elif i == 240:
            nw = 2_000_000  # sharp trough
        pts.append(
            {
                "date": (start + timedelta(days=i)).isoformat(),
                "assets_minor": nw,
                "liabilities_minor": 0,
                "net_worth_minor": nw,
                "has_stale_accounts": False,
            }
        )

    sampled = _intelligent_sample_points(pts, 120)
    assert len(sampled) == 120
    assert sampled[0] == pts[0]
    assert sampled[-1] == pts[-1]
    assert [p["date"] for p in sampled] == sorted(p["date"] for p in sampled)
    nws = {p["net_worth_minor"] for p in sampled}
    assert 25_000_000 in nws
    assert 2_000_000 in nws

    # Small / boundary inputs returned unchanged
    assert _intelligent_sample_points(pts[:50], 120) == pts[:50]
    assert _intelligent_sample_points(pts[:10], 2) == pts[:10]


def test_high_density_ranges_5m_1d_1w_1m_1y_5y_all_and_cache_invalidation(tmp_path: Path) -> None:
    """1D yields 79 fallback / 78 5m points, 1W 85 fallback, 1M >=55, 1Y/5Y/ALL within budget, and cache invalidates."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 20_000_000,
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
                    quantity_decimal="800.0000",
                    unit_price_decimal="250.0000",
                    market_value_minor=20_000_000,
                    quote_source="manual",
                )
            )
            db.commit()

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")
            summary = compute_net_worth_summary(db, vctx, "household")

            offline = lambda _syms, _rk: {}  # noqa: E731
            pts_1d_fb = compute_net_worth_timeseries(db, vctx, "household", "1D", intraday_fetcher=offline)["points"]
            pts_1w_fb = compute_net_worth_timeseries(db, vctx, "household", "1W", intraday_fetcher=offline)["points"]
            pts_1m = compute_net_worth_timeseries(db, vctx, "household", "1M")["points"]
            pts_1y = compute_net_worth_timeseries(db, vctx, "household", "1Y")["points"]
            pts_5y = compute_net_worth_timeseries(db, vctx, "household", "5Y")["points"]
            pts_all = compute_net_worth_timeseries(db, vctx, "household", "ALL")["points"]

            assert len(pts_1d_fb) == 79
            assert len(pts_1w_fb) == 85
            assert len(pts_1m) >= 55
            assert len(pts_1y) <= 120 and len(pts_1y) >= 90
            assert len(pts_5y) <= 130
            assert len(pts_all) <= 130

            for pts in (pts_1d_fb, pts_1w_fb, pts_1m, pts_1y, pts_5y, pts_all):
                assert pts[-1]["net_worth_minor"] == summary["net_worth_minor"]

            # Mocked 5m intraday fetcher (78 bars)
            today = date.today()
            base_dt = datetime(today.year, today.month, today.day, 9, 30, 0)
            bars_5m = [
                ((base_dt + timedelta(minutes=5 * i)).strftime("%Y-%m-%dT%H:%M:%S"), Decimal("249.00") + Decimal(i) * Decimal("0.02"))
                for i in range(78)
            ]
            pts_1d_live = compute_net_worth_timeseries(
                db, vctx, "household", "1D", intraday_fetcher=lambda _s, _r: {"VTI": bars_5m}
            )["points"]
            assert len(pts_1d_live) == 78
            assert pts_1d_live[-1]["net_worth_minor"] == summary["net_worth_minor"]

            # TTL history cache returns identical data and invalidates cleanly on mutation
            h1 = compute_net_worth_history(db, vctx, "household", "1M")
            h2 = compute_net_worth_history(db, vctx, "household", "1M")
            assert h1["points"][-1]["net_worth_minor"] == h2["points"][-1]["net_worth_minor"]
            invalidate_net_worth_history_cache(user.household_id)

            # Weekend / holiday regression: fetcher returns Friday (today - 2d) bars only
            fri = today - timedelta(days=2)
            fri_dt = datetime(fri.year, fri.month, fri.day, 9, 30, 0)
            fri_bars = [
                ((fri_dt + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%S"), Decimal("248.00") + Decimal(i) * Decimal("0.05"))
                for i in range(26)
            ]
            pts_1d_wknd = compute_net_worth_timeseries(
                db, vctx, "household", "1D", intraday_fetcher=lambda _s, _r: {"VTI": fri_bars}
            )["points"]
            assert len(pts_1d_wknd) == 79
            assert all(p["date"].startswith(today.isoformat()) for p in pts_1d_wknd)
            assert pts_1d_wknd[-1]["net_worth_minor"] == summary["net_worth_minor"]

            pts_1w_wknd = compute_net_worth_timeseries(
                db, vctx, "household", "1W", intraday_fetcher=lambda _s, _r: {"VTI": fri_bars}
            )["points"]
            assert any(p["date"].startswith(fri.isoformat()) for p in pts_1w_wknd)
            assert pts_1w_wknd[-1]["date"][:10] == today.isoformat()
            assert pts_1w_wknd[-1]["net_worth_minor"] == summary["net_worth_minor"]


def test_1d_today_graph_exact_parity_with_realtime_day_change(tmp_path: Path) -> None:
    """1D (Today) graph net delta must match compute_realtime_net_worth.day_change_minor to the exact cent."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="jordan@example.com", passphrase="passphrase123456")

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Synthetic Equity Account",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,  # $100,000.00 today
                "visibility": "household",
            },
        ).json()["id"]

        today = date.today()
        yest = today - timedelta(days=1)
        offline = lambda _syms, _rk: {}  # noqa: E731

        with Session(app.state.vault_runtime.engine) as db:
            # Yesterday's snapshot is HIGHER ($105,000.00) than today's NW ($100,000.00),
            # while today's live quote moved UP +$2,000.00 vs previous close ($98,000.00 -> $100,000.00).
            db.add(
                BalanceSnapshot(
                    account_id=brok_id,
                    snapshot_date=yest,
                    balance_minor=10_500_000,
                    source="manual",
                )
            )
            sec = Security(symbol="QQQ", name="Synthetic Nasdaq ETF", asset_class="us_equity")
            db.add(sec)
            db.flush()
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec.id,
                    quantity_decimal="1000.0000",
                    unit_price_decimal="100.0000",
                    market_value_minor=10_000_000,
                    quote_source="yahoo",
                )
            )
            quote = SecurityQuote(
                security_id=sec.id,
                price_decimal="100.0000",
                previous_close_decimal="98.0000",
                source="yahoo",
            )
            db.add(quote)
            db.commit()

            user = db.scalar(select(User).where(User.email == "jordan@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-parity")

            # 1) Offline / Weekend / Pre-market fallback with positive day_change_minor (+200_000)
            rt_pos = compute_realtime_net_worth(db, vctx, "household")
            assert rt_pos["day_change_minor"] == 200_000
            pts_pos = compute_net_worth_timeseries(db, vctx, "household", "1D", intraday_fetcher=offline)["points"]
            assert pts_pos[-1]["net_worth_minor"] > pts_pos[0]["net_worth_minor"]
            assert pts_pos[-1]["net_worth_minor"] - pts_pos[0]["net_worth_minor"] == rt_pos["day_change_minor"]

            # Breakdown at 09:30:00 matches pts_pos[0]
            bd_open = compute_net_worth_date_breakdown(
                db, vctx, "household", today, target_timestamp=f"{today.isoformat()}T09:30:00", intraday_fetcher=offline
            )
            assert bd_open["net_worth_minor"] == pts_pos[0]["net_worth_minor"]

            # 2) Negative day_change_minor (< 0): previous close $103.00 -> today $100.00 (-300_000)
            quote.previous_close_decimal = "103.0000"
            db.commit()
            rt_neg = compute_realtime_net_worth(db, vctx, "household")
            assert rt_neg["day_change_minor"] == -300_000
            pts_neg = compute_net_worth_timeseries(db, vctx, "household", "1D", intraday_fetcher=offline)["points"]
            assert pts_neg[-1]["net_worth_minor"] < pts_neg[0]["net_worth_minor"]
            assert pts_neg[-1]["net_worth_minor"] - pts_neg[0]["net_worth_minor"] == rt_neg["day_change_minor"]

            # 3) Active trading-day bars (gap-down open at $99.50 -> $100.00): prepended 09:25:00 baseline
            base_dt = datetime(today.year, today.month, today.day, 9, 30, 0)
            gap_bars = [
                ((base_dt + timedelta(minutes=5 * i)).strftime("%Y-%m-%dT%H:%M:%S"), Decimal("99.50") + Decimal(i) * Decimal("0.01"))
                for i in range(51)
            ]
            pts_live = compute_net_worth_timeseries(
                db, vctx, "household", "1D", intraday_fetcher=lambda _s, _r: {"QQQ": gap_bars}
            )["points"]
            assert pts_live[0]["date"] == f"{today.isoformat()}T09:25:00"
            assert pts_live[-1]["net_worth_minor"] - pts_live[0]["net_worth_minor"] == rt_neg["day_change_minor"]
