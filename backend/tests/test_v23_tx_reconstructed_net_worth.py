"""v2.3.0 tests: Reverse transaction balance reconstruction, 1D range, and market history backfill."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_tx_reconstructed_net_worth_checking_and_credit_card_across_ranges(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v23_tx_nw", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Checking",
                "mask_last4": "1111",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,  # $10,000 today
                "visibility": "household",
            },
        ).json()

        today = date.today()
        d_3d = (today - timedelta(days=3)).isoformat()
        d_10d = (today - timedelta(days=10)).isoformat()

        csv_chk = "\n".join(
            [
                "Transaction Date,Description,Category,Amount",
                f"{d_10d},WHOLE FOODS,Groceries,-500.00",
                f"{d_3d},PAYCHECK,Salary,3000.00",
            ]
        ).encode("utf-8")
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Checking CSV"},
            files={"file": ("chase-checking-1111.csv", csv_chk, "text/csv")},
        )
        assert up.status_code == 201, up.text

        # Check 1M history: today = $10,000, 4d ago = $7,000, 11d ago = $7,500
        h_1m = c.get("/api/v1/net-worth/history?range=1M").json()["points"]
        by_dt = {p["date"]: p["net_worth_minor"] for p in h_1m}
        assert by_dt[today.isoformat()] == 1_000_000
        assert by_dt[(today - timedelta(days=4)).isoformat()] == 700_000
        assert by_dt[(today - timedelta(days=11)).isoformat()] == 750_000

        # Check 1D, 1W, 3M, 1Y all succeed
        for rng in ("1D", "1W", "3M", "1Y"):
            res = c.get(f"/api/v1/net-worth/history?range={rng}")
            assert res.status_code == 200
            assert len(res.json()["points"]) >= 2

        # Add credit card ($1,200 debt today) with -$400 purchase 2 days ago -> $800 debt 3 days ago
        cc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "mask_last4": "4242",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 120_000,
                "visibility": "household",
            },
        ).json()
        d_2d = (today - timedelta(days=2)).isoformat()
        csv_cc = f"Transaction Date,Description,Category,Amount\n{d_2d},DINING,Dining,400.00\n".encode("utf-8")
        up_cc = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Sapphire CSV"},
            files={"file": ("chase-sapphire-4242.csv", csv_cc, "text/csv")},
        )
        assert up_cc.status_code == 201, up_cc.text

        h_1w = c.get("/api/v1/net-worth/history?range=1W").json()["points"]
        liab_by_dt = {
            p["date"][:10]: p["liabilities_minor"]
            for p in h_1w
            if "T" not in p["date"] or p["date"].endswith("T00:00:00")
        }
        assert h_1w[-1]["date"][:10] == today.isoformat()
        assert h_1w[-1]["liabilities_minor"] == 120_000
        assert liab_by_dt[(today - timedelta(days=3)).isoformat()] == 80_000


def test_portfolio_backfill_market_history_preserves_manual_snapshots(tmp_path: Path) -> None:
    today = date.today()
    d_6m = date(today.year - 1, today.month, 1)
    d_1y = date(today.year - 1, 1, 1)

    def fake_history_fetcher(symbols: list[str], start_date: date, end_date: date) -> dict[str, dict[date, Decimal]]:
        return {
            sym: {
                d_1y: Decimal("200.00"),
                d_6m: Decimal("225.00"),
            }
            for sym in symbols
        }

    settings = Settings(data_dir=tmp_path / "v23_backfill", deployment_mode="local")
    app = create_app(settings)
    app.state.history_fetcher = fake_history_fetcher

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
                "current_balance_minor": 2_500_000,
                "visibility": "household",
            },
        ).json()

        # Add 100 shares VTI + a manual snapshot on d_1y ($19,000) that must NOT be overwritten
        c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={
                "snapshot_date": today.isoformat(),
                "balance_minor": 2_500_000,
                "holdings": [
                    {
                        "symbol": "VTI",
                        "name": "Vanguard Total Stock",
                        "asset_class": "us_equity",
                        "quantity_decimal": "100",
                        "unit_price_decimal": "250.00",
                    }
                ],
            },
        )
        c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={"snapshot_date": d_1y.isoformat(), "balance_minor": 1_900_000},
        )

        res = c.post("/api/v1/portfolio/backfill-history?years=2", headers={"X-CSRF-Token": csrf})
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["accounts_backfilled"] == 1
        assert data["snapshots_written"] >= 1
        assert data["tickers_priced"] == 1

        snaps = c.get(f"/api/v1/accounts/{acc['id']}/snapshots").json()["snapshots"]
        by_dt = {s["snapshot_date"]: s for s in snaps}
        assert by_dt[d_1y.isoformat()]["balance_minor"] == 1_900_000
        assert by_dt[d_1y.isoformat()]["source"] in ("manual", "manual_verified")
        assert by_dt[d_6m.isoformat()]["balance_minor"] == 2_250_000
        assert by_dt[d_6m.isoformat()]["source"] == "market_backfill"
