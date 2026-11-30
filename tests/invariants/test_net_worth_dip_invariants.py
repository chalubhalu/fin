"""Cross-endpoint and attribution invariants for historical Net Worth (v2.10.1)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_net_worth_cross_endpoint_consistency_and_growth_inflow_identity(tmp_path: Path) -> None:
    today = date.today()
    d_10 = (today - timedelta(days=10)).isoformat()
    d_5 = (today - timedelta(days=5)).isoformat()

    settings = Settings(data_dir=tmp_path / "inv_nw_dip", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
            },
        ).json()

        engine = app.state.vault_runtime.engine
        assert engine is not None
        with engine.begin() as conn:
            hh_id = conn.execute(text("SELECT id FROM households LIMIT 1")).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO balance_snapshots (id, account_id, snapshot_date, balance_minor, source, created_at) VALUES "
                    "('inv-s1', :aid, :d10, 9000000, 'plaid', '2026-01-01T00:00:00Z'),"
                    "('inv-s2', :aid, :d5, 0, 'market_backfill', '2026-01-01T00:00:00Z')"
                ),
                {"aid": acc["id"], "d10": d_10, "d5": d_5},
            )
            conn.execute(
                text(
                    "INSERT INTO transactions (id, household_id, account_id, external_tx_id, idempotency_fingerprint, "
                    "posted_date, amount_minor, currency, status, merchant_raw, merchant_normalized, description_raw, "
                    "is_internal_transfer, is_excluded_from_cashflow, is_quarantined, is_reviewed, notes, created_at) "
                    "VALUES ('inv-t1', :hh, :aid, NULL, 'fp-inv-t1', :d5, 200000, 'USD', 'posted', 'Contribution', 'Contribution', 'Contribution', 0, 0, 0, 0, '', '2026-01-01T00:00:00Z')"
                ),
                {"hh": hh_id, "aid": acc["id"], "d5": d_5},
            )

        ts = c.get("/api/v1/net-worth/timeseries?range=1M").json()["points"]
        hist = c.get("/api/v1/net-worth/history?range=1M").json()
        bd = c.get(f"/api/v1/net-worth/breakdown?date={d_5}").json()

        ts_d5 = next(p for p in ts if p["date"] == d_5)
        hist_d5 = next(p for p in hist["points"] if p["date"] == d_5)

        assert ts_d5["net_worth_minor"] == hist_d5["net_worth_minor"] == bd["net_worth_minor"]
        assert ts_d5["net_worth_minor"] > 9_000_000
        assert hist["net_inflows_minor"] + hist["organic_growth_minor"] == hist["period_change_minor"]
        assert hist["plaid_snapshot_days"] >= 1


def test_series_circuit_breaker_and_manual_default_zero_cliff_invariant(tmp_path: Path) -> None:
    today = date.today()
    d_10 = (today - timedelta(days=10)).isoformat()
    d_9 = (today - timedelta(days=9)).isoformat()
    d_8 = (today - timedelta(days=8)).isoformat()

    settings = Settings(data_dir=tmp_path / "inv_nw_v2102", deployment_mode="local")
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
                "current_balance_minor": 200_000_000,
            },
        ).json()

        engine = app.state.vault_runtime.engine
        assert engine is not None
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO balance_snapshots (id, account_id, snapshot_date, balance_minor, source, created_at) VALUES "
                    "('inv-m10', :aid, :d10, 200000000, 'manual', '2026-01-01T00:00:00Z'),"
                    "('inv-m9', :aid, :d9, 0, 'manual', '2026-01-01T00:00:00Z'),"
                    "('inv-m8', :aid, :d8, 200000000, 'manual', '2026-01-01T00:00:00Z')"
                ),
                {"aid": acc["id"], "d10": d_10, "d9": d_9, "d8": d_8},
            )

        ts = c.get("/api/v1/net-worth/timeseries?range=1M").json()["points"]
        hist = c.get("/api/v1/net-worth/history?range=1M").json()["points"]
        bd = c.get(f"/api/v1/net-worth/breakdown?date={d_9}").json()
        assert next(p for p in ts if p["date"] == d_9)["net_worth_minor"] == 200_000_000
        assert next(p for p in hist if p["date"] == d_9)["net_worth_minor"] == 200_000_000
        assert bd["net_worth_minor"] == 200_000_000
