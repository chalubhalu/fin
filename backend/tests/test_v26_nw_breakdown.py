"""v2.6.0 tests: backfill_portfolio_history partial-ticker dip fix, Net Worth date breakdown, and snapshot/statement deletion."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_backfill_preserves_unpriced_holdings_and_residual_cash(tmp_path: Path) -> None:
    today = date.today()
    d_6m = date(today.year - 1, today.month, 1)

    # Only VTI is returned by history_fetcher; SPAXX/unpriced holding & residual cash must NOT drop to $0!
    def partial_history_fetcher(symbols: list[str], start_date: date, end_date: date) -> dict[str, dict[date, Decimal]]:
        return {"VTI": {d_6m: Decimal("200.00")}}

    settings = Settings(data_dir=tmp_path / "v26_backfill", deployment_mode="local")
    app = create_app(settings)
    app.state.history_fetcher = partial_history_fetcher

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 3_500_000,  # $35k total = $25k VTI + $5k unpriced + $5k residual cash
                "visibility": "household",
            },
        ).json()

        c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={
                "snapshot_date": today.isoformat(),
                "balance_minor": 3_500_000,
                "holdings": [
                    {"symbol": "VTI", "name": "Vanguard Total Stock", "asset_class": "us_equity", "quantity_decimal": "100", "unit_price_decimal": "250.00"},
                    {"symbol": "PRIV529", "name": "Unpriced Fund", "asset_class": "other", "quantity_decimal": "50", "unit_price_decimal": "100.00"},
                ],
            },
        )

        res = c.post("/api/v1/portfolio/backfill-history?years=2", headers={"X-CSRF-Token": csrf})
        assert res.status_code == 200, res.text

        snaps = c.get(f"/api/v1/accounts/{acc['id']}/snapshots").json()["snapshots"]
        snap_6m = next(s for s in snaps if s["snapshot_date"] == d_6m.isoformat())
        # VTI (100 * $200 = $20k) + unpriced ($5k) + residual cash ($5k) = $30,000 (3,000,000 minor)
        assert snap_6m["balance_minor"] == 3_000_000


def test_net_worth_breakdown_pinpoints_bad_snapshot_and_delete_heals_chart(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v26_breakdown", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,  # $100,000
                "visibility": "household",
            },
        ).json()

        bad_date = (date.today() - timedelta(days=28)).isoformat()
        # Inject a bad $10,000 snapshot (causing -$90k dip on bad_date), then restore today's $100k
        c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={"snapshot_date": bad_date, "balance_minor": 1_000_000},
        )
        c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={"snapshot_date": date.today().isoformat(), "balance_minor": 10_000_000},
        )

        bd = c.get(f"/api/v1/net-worth/breakdown?date={bad_date}").json()
        assert bd["net_worth_minor"] == 1_000_000
        assert bd["delta_vs_today_minor"] == -9_000_000
        row = bd["accounts"][0]
        assert row["account_id"] == acc["id"]
        assert row["source"] in ("snapshot:manual", "snapshot:manual_verified")
        snap_id = row["snapshot_id"]
        assert snap_id is not None

        # Delete the bad snapshot -> heals the chart on bad_date
        del_res = c.delete(
            f"/api/v1/accounts/{acc['id']}/snapshots/{snap_id}",
            headers={"X-CSRF-Token": csrf},
        )
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True

        bd_after = c.get(f"/api/v1/net-worth/breakdown?date={bad_date}").json()
        assert bd_after["net_worth_minor"] == 10_000_000
        assert bd_after["delta_vs_today_minor"] == 0
