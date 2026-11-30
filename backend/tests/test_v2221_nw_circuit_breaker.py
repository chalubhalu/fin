"""v2.22.1 tests: Net Worth Stability Circuit Breaker, Non-Destructive Quote Delta, Alarm Bells & 1-Click Anomaly Resolution."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, BalanceSnapshot, Holding, Security, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.market_data import refresh_portfolio_quotes
from tests.conftest import init_and_get_csrf


def test_refresh_portfolio_quotes_applies_delta_without_wiping_cash_or_unquoted_holdings(tmp_path: Path) -> None:
    """refresh_portfolio_quotes on a $500k account ($100k VTI + $400k unquoted/cash) updates balance to $502k on +2% VTI, NEVER $102k."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Mixed Portfolio",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 50_000_000,  # $500,000 total ($100k VTI + $400k cash/private)
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            sec = Security(symbol="VTI", name="Vanguard Total Stock", asset_class="us_equities")
            db.add(sec)
            db.flush()
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec.id,
                    quantity_decimal="1000.0000",
                    unit_price_decimal="100.0000",
                    market_value_minor=10_000_000,  # $100,000
                    quote_source="manual",
                )
            )
            db.commit()

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")
            res = refresh_portfolio_quotes(
                db,
                vctx,
                quote_fetcher=lambda syms: {"VTI": ("102.0000", "yfinance", "100.0000")},
            )
            assert res["updated_count"] == 1

            acc = db.get(Account, brok_id)
            assert acc is not None
            assert acc.current_balance_minor == 50_200_000  # $502,000, NEVER $102,000!


def test_circuit_breaker_holds_net_worth_across_all_4_endpoints_and_surfaces_checklist_action(tmp_path: Path) -> None:
    """Unexplained $500k -> $100k drop holds NW at $500k across summary, realtime, timeseries & history, and creates nw-anomaly-{id} Action Item."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        acc_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401k",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 10_000_000,  # Crashed to $100k today
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            db.add(
                BalanceSnapshot(
                    account_id=acc_id,
                    snapshot_date=date.today() - timedelta(days=1),
                    balance_minor=50_000_000,  # $500k yesterday
                    source="plaid",
                )
            )
            db.commit()

        summ = c.get("/api/v1/net-worth/summary?scope=household").json()
        assert summ["net_worth_minor"] == 50_000_000
        assert len(summ["crash_anomalies"]) == 1
        assert summ["crash_anomalies"][0]["protected_balance_minor"] == 50_000_000
        assert summ["crash_anomalies"][0]["reported_balance_minor"] == 10_000_000

        rt = c.get("/api/v1/net-worth/realtime?scope=household").json()
        assert rt["net_worth_minor"] == 50_000_000
        assert len(rt["crash_anomalies"]) == 1

        ts = c.get("/api/v1/net-worth/timeseries?scope=household&range=1W").json()
        assert ts["points"][-1]["net_worth_minor"] == 50_000_000

        hist = c.get("/api/v1/net-worth/history?scope=household&range=1W").json()
        assert hist["points"][-1]["net_worth_minor"] == 50_000_000

        chk = c.get("/api/v1/checklist").json()
        anom_tasks = [t for t in chk["tasks"] if t["task_key"] == f"nw-anomaly-{acc_id}"]
        assert len(anom_tasks) == 1
        assert anom_tasks[0]["priority"] == "high"
        assert anom_tasks[0]["task_type"] == "decision"


def test_resolve_net_worth_anomaly_restore_prior_and_accept_reported(tmp_path: Path) -> None:
    """POST /api/v1/net-worth/anomalies/{id}/resolve with restore_prior and accept_reported repairs or confirms balance and clears alarm."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        acc1_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Account Restore",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        acc2_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Account Accept",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            db.add_all(
                [
                    BalanceSnapshot(
                        account_id=acc1_id,
                        snapshot_date=date.today() - timedelta(days=1),
                        balance_minor=50_000_000,
                        source="plaid",
                    ),
                    BalanceSnapshot(
                        account_id=acc2_id,
                        snapshot_date=date.today() - timedelta(days=1),
                        balance_minor=50_000_000,
                        source="plaid",
                    ),
                ]
            )
            db.commit()

        # 1. Restore prior on acc1_id
        r1 = c.post(
            f"/api/v1/net-worth/anomalies/{acc1_id}/resolve",
            headers={"X-CSRF-Token": csrf},
            json={"action": "restore_prior"},
        )
        assert r1.status_code == 200, r1.text
        assert r1.json()["balance_minor"] == 50_000_000

        # 2. Accept reported on acc2_id
        r2 = c.post(
            f"/api/v1/net-worth/anomalies/{acc2_id}/resolve",
            headers={"X-CSRF-Token": csrf},
            json={"action": "accept_reported"},
        )
        assert r2.status_code == 200, r2.text
        assert r2.json()["balance_minor"] == 10_000_000

        summ = c.get("/api/v1/net-worth/summary?scope=household").json()
        assert summ["crash_anomalies"] == []
        assert summ["net_worth_minor"] == 60_000_000
