"""Tests for v3.9.2: Top-Bar Notifications Center with exponential backoff, capping & recurrence (SEC-01)."""

from __future__ import annotations

from datetime import datetime, timedelta, UTC
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, AuditLog
from app.main import create_app
from app.services.llm_provider import llm_manager


@pytest.fixture()
def notif_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FIN_ACCOUNT_QA_STATE_PATH", str(tmp_path / "last_account_qa.json"))
    llm_manager._set_last_error(None)
    app = create_app(Settings(data_dir=tmp_path / "vault_notif", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        res = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Notif Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert res.status_code in (200, 201), res.text
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        yield app, c, csrf
    llm_manager._set_last_error(None)


def _create_stale_account(app, c: TestClient, csrf: str, name: str, *, days_old: int = 45) -> str:
    acc_res = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "my529",
            "name": name,
            "account_class": "investment",
            "account_subtype": "529",
            "is_liability": False,
            "current_balance_minor": 2_500_000,
            "visibility": "household",
        },
    )
    assert acc_res.status_code in (200, 201), acc_res.text
    acc_id = acc_res.json()["id"]
    stale_iso = (datetime.now(UTC) - timedelta(days=days_old)).isoformat()
    with Session(app.state.vault_runtime.engine) as db:
        acc = db.scalar(select(Account).where(Account.id == acc_id))
        assert acc is not None
        acc.last_synced_at = stale_iso
        acc.created_at = stale_iso
        db.commit()
    return acc_id


def test_stale_account_smart_backoff_auto_mute_escalation_and_restore(notif_env) -> None:
    app, c, csrf = notif_env
    acc_id = _create_stale_account(app, c, csrf, "Synthetic 529 Plan")

    # 1) Stale account appears as active notification
    r0 = c.get("/api/v1/notifications", params={"scope": "household", "include_snoozed": "true"})
    assert r0.status_code == 200, r0.text
    d0 = r0.json()
    assert d0["unread_count"] >= 1
    assert d0["cap_limit"] == 8
    stale_n = next(n for n in d0["notifications"] if n["key"] == f"stale_account:{acc_id}")
    assert stale_n["state"] == "active"
    assert stale_n["cta_action"] == "navigate"
    assert stale_n["cta_route"] == f"/accounts/{acc_id}"
    fp = stale_n["fingerprint"]

    # 2) Smart dismiss 1 -> snoozed (14d for manual stale)
    d1 = c.post(
        f"/api/v1/notifications/{stale_n['key']}/dismiss",
        headers={"X-CSRF-Token": csrf},
        json={"mode": "smart", "fingerprint": fp, "category": "accounts"},
    ).json()
    assert d1["state"] == "snoozed"
    assert d1["dismiss_count"] == 1
    assert d1["snooze_until"] is not None

    r1 = c.get("/api/v1/notifications", params={"include_snoozed": "true"}).json()
    n1 = next(n for n in r1["notifications"] if n["key"] == stale_n["key"])
    assert n1["state"] == "snoozed"
    assert r1["snoozed_count"] >= 1

    # 3) Smart dismiss 2 -> snoozed (30d)
    d2 = c.post(
        f"/api/v1/notifications/{stale_n['key']}/dismiss",
        headers={"X-CSRF-Token": csrf},
        json={"mode": "smart", "fingerprint": fp, "category": "accounts"},
    ).json()
    assert d2["state"] == "snoozed"
    assert d2["dismiss_count"] == 2

    # 4) Smart dismiss 3 -> auto-muted permanently
    d3 = c.post(
        f"/api/v1/notifications/{stale_n['key']}/dismiss",
        headers={"X-CSRF-Token": csrf},
        json={"mode": "smart", "fingerprint": fp, "category": "accounts"},
    ).json()
    assert d3["state"] == "muted"
    assert d3["dismiss_count"] == 3
    assert d3["snooze_until"] is None

    r3 = c.get("/api/v1/notifications", params={"include_snoozed": "true"}).json()
    n3 = next(n for n in r3["notifications"] if n["key"] == stale_n["key"])
    assert n3["state"] == "muted"

    # 5) Fingerprint escalation resurfacing: mutate sync_health from manual -> stale (different fingerprint)
    with Session(app.state.vault_runtime.engine) as db:
        acc = db.scalar(select(Account).where(Account.id == acc_id))
        assert acc is not None
        acc.sync_health = "stale"
        db.commit()
    r_esc = c.get("/api/v1/notifications", params={"include_snoozed": "true"}).json()
    n_esc = next(n for n in r_esc["notifications"] if n["key"] == stale_n["key"])
    assert n_esc["state"] == "active"

    # 6) Mute explicitly, then restore -> resets dismiss_count=0 and resurfaces as active
    c.post(
        f"/api/v1/notifications/{stale_n['key']}/dismiss",
        headers={"X-CSRF-Token": csrf},
        json={"mode": "mute", "fingerprint": n_esc["fingerprint"]},
    )
    res_restore = c.post(f"/api/v1/notifications/{stale_n['key']}/restore", headers={"X-CSRF-Token": csrf})
    assert res_restore.status_code == 200
    assert res_restore.json() == {"key": stale_n["key"], "restored": True}

    r_restored = c.get("/api/v1/notifications", params={"include_snoozed": "true"}).json()
    n_restored = next(n for n in r_restored["notifications"] if n["key"] == stale_n["key"])
    assert n_restored["state"] == "active"
    assert n_restored["dismiss_count"] == 0

    with Session(app.state.vault_runtime.engine) as db:
        actions = [row.action for row in db.scalars(select(AuditLog)).all()]
        assert "notification.dismiss" in actions
        assert "notification.restore" in actions


def test_active_cap_limit_of_8_ai_notification_and_cross_user_isolation(notif_env) -> None:
    app, c, csrf = notif_env

    # Create 10 stale accounts + Local AI down -> 11 active total, capped at 8 returned active
    keys: list[str] = []
    for i in range(10):
        aid = _create_stale_account(app, c, csrf, f"Synthetic Stale Account {i}")
        keys.append(f"stale_account:{aid}")

    llm_manager._set_last_error("mlx runner exited unexpectedly: signal: broken pipe")

    res = c.get("/api/v1/notifications", params={"scope": "household", "include_snoozed": "false"}).json()
    assert res["cap_limit"] == 8
    assert res["unread_count"] >= 11
    active_returned = [n for n in res["notifications"] if n["state"] == "active"]
    assert len(active_returned) == 8
    # High-severity local_ai_down must be sorted first
    assert active_returned[0]["key"] == "local_ai_down"
    assert active_returned[0]["cta_action"] == "restart_ollama"

    # Dismiss-all for Alex does NOT dismiss for partner Sam (per-user NotificationState isolation)
    da = c.post(
        "/api/v1/notifications/dismiss-all",
        headers={"X-CSRF-Token": csrf},
        json={"keys": keys[:3]},
    )
    assert da.status_code == 200
    assert da.json() == {"dismissed": 3}

    c.post(
        "/api/v1/household/members",
        headers={"X-CSRF-Token": csrf},
        json={
            "display_name": "Sam",
            "email": "sam-notif@example.com",
            "passphrase": "partnerpassword123",
            "role": "partner",
        },
    )
    with TestClient(app, base_url="http://127.0.0.1:8420") as c_partner:
        c_partner.post(
            "/api/v1/vault/unlock",
            json={"email": "sam-notif@example.com", "passphrase": "partnerpassword123"},
        )
        p_res = c_partner.get("/api/v1/notifications", params={"include_snoozed": "true"}).json()
        assert p_res["snoozed_count"] == 0
        assert p_res["unread_count"] >= 11
