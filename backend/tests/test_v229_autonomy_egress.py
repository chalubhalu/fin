"""v2.29.0 tests: Autonomous Daemon, Multi-Provider Market Data & Privacy Egress Monitor (SEC-01 synthetic/mocked)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import InstitutionConnection
from app.errors import ApiError
from app.main import create_app
from app.services.autonomous_scheduler import AutonomousScheduler, is_plaid_connection_due, is_us_market_open
from app.services.egress_monitor import egress_monitor
from app.services.market_data import _fetch_coingecko_quotes, _fetch_stooq_quotes
from app.services.plaid_service import DefaultPlaidTransport
from tests.conftest import init_and_get_csrf


def test_egress_monitor_allowlist_and_strict_offline_mode(tmp_path: Path) -> None:
    """egress_monitor enforces strict allowlist and blocks all outbound calls in strict_offline_mode."""
    egress_monitor.clear()
    egress_monitor.set_strict_offline_mode(False)

    # Allowlisted hosts succeed
    ok, reason = egress_monitor.check_outbound("https://sandbox.plaid.com/item/get", provider="plaid", method="POST")
    assert ok is True and reason is None
    egress_monitor.record_allowed("https://sandbox.plaid.com/item/get", provider="plaid", method="POST", status_code=200, bytes_received=128)

    # Non-allowlisted host is blocked and logged
    ok2, reason2 = egress_monitor.check_outbound("https://telemetry.example.com/collect", provider="unknown", method="POST")
    assert ok2 is False and reason2 == "host_not_in_allowlist"

    # Strict offline mode blocks even allowlisted hosts before socket opens
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        res_get = c.get("/api/v1/system/privacy-egress")
        assert res_get.status_code == 200
        assert res_get.json()["strict_offline_mode"] is False

        res_put = c.put(
            "/api/v1/system/privacy-egress",
            headers={"X-CSRF-Token": csrf},
            json={"strict_offline_mode": True},
        )
        assert res_put.status_code == 200
        assert res_put.json()["strict_offline_mode"] is True

        transport = DefaultPlaidTransport()
        with pytest.raises(ApiError) as exc_info:
            transport.post_json("sandbox", "/accounts/get", {"access_token": "tok"})
        assert exc_info.value.code == "EGRESS_BLOCKED"

        status = c.get("/api/v1/system/privacy-egress").json()
        assert status["blocked_count"] >= 2
        assert any(r["blocked_reason"] == "strict_offline_mode" and r["provider"] == "plaid" for r in status["recent_requests"])

        # Reset strict_offline_mode
        c.put("/api/v1/system/privacy-egress", headers={"X-CSRF-Token": csrf}, json={"strict_offline_mode": False})


def test_stooq_and_coingecko_mocked_fallbacks() -> None:
    """Stooq CSV and CoinGecko mocked providers parse quotes and respect strict_offline_mode."""
    egress_monitor.clear()
    egress_monitor.set_strict_offline_mode(False)

    def _mock_stooq(_url: str) -> httpx.Response:
        csv_body = "Symbol,Date,Time,Open,High,Low,Close,Volume\nVTI.US,2026-11-27,22:00:00,285.50,287.00,284.00,286.75,100000\n"
        return httpx.Response(200, text=csv_body)

    stooq_res = _fetch_stooq_quotes(["VTI", "BTC-USD"], http_get=_mock_stooq)
    assert "VTI" in stooq_res
    assert "BTC-USD" not in stooq_res
    assert stooq_res["VTI"] == ("286.7500", "stooq", "285.5000")

    def _mock_cg(_url: str) -> httpx.Response:
        return httpx.Response(200, json={"bitcoin": {"usd": 95000.0, "usd_24h_change": 2.5}})

    cg_res = _fetch_coingecko_quotes(["BTC", "VTI"], http_get=_mock_cg)
    assert "BTC" in cg_res
    assert "VTI" not in cg_res
    assert cg_res["BTC"][0] == "95000.0000"
    assert cg_res["BTC"][1] == "coingecko"
    assert cg_res["BTC"][2] is not None

    # In strict offline mode, both return {} immediately without calling http_get
    egress_monitor.set_strict_offline_mode(True)
    assert _fetch_stooq_quotes(["VTI"], http_get=lambda _u: pytest.fail("Should not call network")) == {}
    assert _fetch_coingecko_quotes(["BTC"], http_get=lambda _u: pytest.fail("Should not call network")) == {}
    egress_monitor.set_strict_offline_mode(False)


def test_scheduler_status_market_hours_cooldows_and_lock_pause(tmp_path: Path) -> None:
    """Scheduler reports status, respects market hours & 7-day non-OAuth cooldown, and pauses when locked."""
    # 2026-11-25 is a Wednesday; 15:00 UTC = 10:00 ET (market open)
    assert is_us_market_open(datetime(2026, 11, 25, 15, 0, tzinfo=timezone.utc)) is True
    # 2026-11-28 is a Saturday (market closed)
    assert is_us_market_open(datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)) is False
    # 2026-11-25 22:00 UTC = 17:00 ET (after hours)
    assert is_us_market_open(datetime(2026, 11, 25, 22, 0, tzinfo=timezone.utc)) is False

    now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    # Normal Plaid connection due after 4 hours
    chase_recent = InstitutionConnection(
        household_id="h1",
        owner_user_id="u1",
        connector_type="plaid",
        institution_id="chase",
        display_name="Chase",
        status="healthy",
        last_synced_at=(now - timedelta(hours=5)).isoformat(),
    )
    assert is_plaid_connection_due(chase_recent, now) is True

    # Non-OAuth 2FA institution (my529) respects 7-day cooldown
    my529_recent = InstitutionConnection(
        household_id="h1",
        owner_user_id="u1",
        connector_type="plaid",
        institution_id="my529",
        display_name="my529",
        status="healthy",
        last_synced_at=(now - timedelta(days=3)).isoformat(),
    )
    assert is_plaid_connection_due(my529_recent, now) is False

    my529_due = InstitutionConnection(
        household_id="h1",
        owner_user_id="u1",
        connector_type="plaid",
        institution_id="my529",
        display_name="my529",
        status="healthy",
        last_synced_at=(now - timedelta(days=8)).isoformat(),
    )
    assert is_plaid_connection_due(my529_due, now) is True

    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    sched = AutonomousScheduler(app)
    sched.enabled = True
    app.state.autonomous_scheduler = sched

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        st_unlocked = c.get("/api/v1/system/scheduler-status")
        assert st_unlocked.status_code == 200
        assert st_unlocked.json()["state"] == "active"

        # Lock vault -> scheduler auto-pauses
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})
        assert sched.get_status()["state"] == "paused_locked"


def test_scheduler_plaid_kwargs_reauth_and_display_name_cooldown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Scheduler passes keyword-only args + is_batch_sync=True to sync_plaid_connection and obeys label-based 7d cooldown."""
    from sqlalchemy.orm import Session

    from app.db.models import User

    now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    raw_ins_529 = InstitutionConnection(
        household_id="h1",
        owner_user_id="u1",
        connector_type="plaid",
        institution_id="ins_116535",
        display_name="my529 College Savings",
        status="healthy",
        last_synced_at=(now - timedelta(days=3)).isoformat(),
    )
    assert is_plaid_connection_due(raw_ins_529, now) is False

    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    sched = AutonomousScheduler(app)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")
        with Session(app.state.vault_runtime.engine) as db:
            user = db.query(User).filter(User.email == "alex@example.com").one()
            db.add(
                InstitutionConnection(
                    household_id=user.household_id,
                    owner_user_id=user.id,
                    connector_type="plaid",
                    institution_id="chase",
                    display_name="Chase",
                    encrypted_credentials_blob=b"synthetic-blob",
                    nonce=b"123456789012",
                    status="healthy",
                    last_synced_at=(datetime.now(timezone.utc) - timedelta(hours=6)).isoformat(),
                )
            )
            db.commit()

        calls: list[dict] = []

        def _fake_sync(*, db, ctx, dek, transport, conn, is_batch_sync=False):  # type: ignore[no-untyped-def]
            calls.append({"conn_id": conn.id, "is_batch_sync": is_batch_sync, "has_transport": transport is not None})
            return {"status": "needs_reauth" if len(calls) == 1 else "success"}

        monkeypatch.setattr("app.services.plaid_service.sync_plaid_connection", _fake_sync)

        sched._sync_due_plaid_sync()
        assert len(calls) == 1
        assert calls[0]["is_batch_sync"] is True
        assert calls[0]["has_transport"] is True
        assert sched.last_plaid_sync_at is None

        sched._sync_due_plaid_sync()
        assert len(calls) == 2
        assert sched.last_plaid_sync_at is not None
