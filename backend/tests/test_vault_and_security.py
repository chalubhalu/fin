"""Tests for SQLCipher vault lifecycle, key envelope, CSRF, and host security."""

from __future__ import annotations

import os
import stat

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_vault_init_encrypts_db_and_sets_0600_perms(client: TestClient, test_settings: Settings) -> None:
    health = client.get("/api/v1/health").json()
    assert health["vault_initialized"] is False
    assert health["vault_unlocked"] is False

    csrf = init_and_get_csrf(client)
    assert csrf

    assert test_settings.db_path.exists()
    assert test_settings.key_envelope_path.exists()
    assert stat.S_IMODE(os.stat(test_settings.db_path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(test_settings.key_envelope_path).st_mode) == 0o600

    # Raw bytes must NOT contain SQLite plaintext header or user email
    raw = test_settings.db_path.read_bytes()
    assert not raw.startswith(b"SQLite format 3")
    assert b"alex@example.com" not in raw


def test_vault_lock_and_unlock_flow(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)

    lock_res = client.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})
    assert lock_res.status_code == 200
    assert lock_res.json() == {"locked": True}

    # Protected route must fail with 401 VAULT_LOCKED
    me_res = client.get("/api/v1/auth/me")
    assert me_res.status_code == 401
    assert me_res.json()["error"]["code"] == "VAULT_LOCKED"

    # Wrong passphrase fails
    bad = client.post("/api/v1/vault/unlock", json={"email": "alex@example.com", "passphrase": "wrong-passphrase"})
    assert bad.status_code == 401

    # Correct passphrase unlocks
    good = client.post("/api/v1/vault/unlock", json={"email": "alex@example.com", "passphrase": "correct-horse-battery-staple"})
    assert good.status_code == 200
    assert good.json()["user"]["email"] == "alex@example.com"


def test_csrf_and_host_rebinding_blocked(test_settings: Settings) -> None:
    app = create_app(test_settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c)

        # Missing CSRF token on mutating route -> 403
        no_csrf = c.post(
            "/api/v1/accounts/manual",
            json={
                "institution_id": "chase",
                "name": "Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 50000,
            },
        )
        assert no_csrf.status_code == 403

        # Valid CSRF works
        ok = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 50000,
            },
        )
        assert ok.status_code == 201

    # Invalid Host header (DNS rebinding attempt) -> 403
    with TestClient(app, base_url="http://evil.attacker.com:8420") as evil:
        res = evil.get("/api/v1/health")
        assert res.status_code == 403


def test_concurrent_requests_do_not_hit_closed_db(test_settings: Settings) -> None:
    from concurrent.futures import ThreadPoolExecutor

    app = create_app(test_settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c)
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 100000,
                "visibility": "household",
            },
        )
        endpoints = [
            "/api/v1/accounts?scope=household",
            "/api/v1/net-worth/summary?scope=household",
            "/api/v1/portfolio/summary?scope=household",
            "/api/v1/portfolio/holdings?scope=household",
            "/api/v1/cashflow/summary?scope=household&month=2026-01",
            "/api/v1/transactions?scope=household",
        ] * 3
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda ep: c.get(ep).status_code, endpoints))
        assert all(code == 200 for code in results), results
