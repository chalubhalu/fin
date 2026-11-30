"""v2.26.4 tests: Timestamp-exact intraday breakdown, SQLCipher QueuePool, and SSE-safe GZip."""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from app.config import Settings
from app.db.engine import VaultRuntime, create_sqlcipher_engine
from app.db.models import BalanceSnapshot, Holding, Security, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.analytics.net_worth import compute_net_worth_date_breakdown
from tests.conftest import init_and_get_csrf


def test_timestamp_exact_intraday_breakdown_quotes_and_interpolation(tmp_path: Path) -> None:
    """Two distinct timestamps on the same day return distinct net_worth_minor and per-account balances/deltas."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 4_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 25_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        today = date.today()
        yest = today - timedelta(days=1)

        with Session(app.state.vault_runtime.engine) as db:
            db.add(BalanceSnapshot(account_id=chk_id, snapshot_date=yest, balance_minor=3_000_000, source="plaid"))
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

            ts1 = f"{today.isoformat()}T10:00:00"
            ts2 = f"{today.isoformat()}T14:00:00"
            bars = {
                "VTI": [
                    (f"{today.isoformat()}T09:30:00", Decimal("245.00")),
                    (ts1, Decimal("246.00")),
                    (ts2, Decimal("249.00")),
                    (f"{today.isoformat()}T16:00:00", Decimal("250.00")),
                ]
            }

            bd1 = compute_net_worth_date_breakdown(
                db, vctx, "household", today, target_timestamp=ts1, intraday_fetcher=lambda _s, _r: bars
            )
            bd2 = compute_net_worth_date_breakdown(
                db, vctx, "household", today, target_timestamp=ts2, intraday_fetcher=lambda _s, _r: bars
            )

            assert bd1["date"] == ts1
            assert bd2["date"] == ts2
            assert bd1["net_worth_minor"] < bd2["net_worth_minor"]

            b1_brok = next(a for a in bd1["accounts"] if a["account_id"] == brok_id)
            b2_brok = next(a for a in bd2["accounts"] if a["account_id"] == brok_id)
            assert b1_brok["source"] == "intraday_quote"
            assert b1_brok["balance_minor"] == 24_600_000
            assert b2_brok["balance_minor"] == 24_900_000
            assert b1_brok["delta_vs_today_minor"] == -400_000
            assert b2_brok["delta_vs_today_minor"] == -100_000

            b1_chk = next(a for a in bd1["accounts"] if a["account_id"] == chk_id)
            b2_chk = next(a for a in bd2["accounts"] if a["account_id"] == chk_id)
            assert b1_chk["source"] == "intraday_interpolated"
            assert b1_chk["balance_minor"] < b2_chk["balance_minor"]

        # HTTP endpoint accepts ISO timestamp & rejects invalid format with 422
        http_res = c.get(f"/api/v1/net-worth/breakdown?date={today.isoformat()}T12:00:00")
        assert http_res.status_code == 200, http_res.text
        assert http_res.json()["date"] == f"{today.isoformat()}T12:00:00"

        bad_res = c.get("/api/v1/net-worth/breakdown?date=not-a-date")
        assert bad_res.status_code == 422


def test_sqlcipher_queue_pool_wal_and_dispose(tmp_path: Path) -> None:
    """create_sqlcipher_engine uses QueuePool, enables WAL + foreign_keys=1, and VaultRuntime.close() disposes cleanly."""
    dek = os.urandom(32)
    db_path = tmp_path / "pool_test.sqlcipher"
    engine = create_sqlcipher_engine(db_path, dek)
    assert isinstance(engine.pool, QueuePool)

    with engine.connect() as conn:
        jm = conn.execute(text("PRAGMA journal_mode")).scalar_one()
        fk = conn.execute(text("PRAGMA foreign_keys")).scalar_one()
        assert str(jm).lower() == "wal"
        assert int(fk) == 1

    rt = VaultRuntime()
    rt.set_unlocked(engine, dek)
    assert rt.is_unlocked
    rt.close()
    assert not rt.is_unlocked
    assert rt.engine is None


def test_gzip_compression_and_api_no_store_headers(tmp_path: Path) -> None:
    """Large JSON responses are GZip-compressed while keeping Cache-Control: no-store on /api/*."""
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
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        )

        res = c.get(
            "/api/v1/net-worth/history?range=1Y",
            headers={"Accept-Encoding": "gzip"},
        )
        assert res.status_code == 200
        assert res.headers.get("cache-control") == "no-store"
        assert len(res.content) > 1024
        assert res.headers.get("content-encoding") == "gzip"
