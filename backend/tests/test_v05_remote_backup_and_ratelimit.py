"""v0.5 tests: Fail-closed remote perimeter, HSTS, rate limiting, and encrypted backup/verify."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_remote_mode_fail_closed_config(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        create_app(Settings(data_dir=tmp_path / "v1", deployment_mode="remote", public_origin=None))
    with pytest.raises(RuntimeError):
        create_app(Settings(data_dir=tmp_path / "v2", deployment_mode="remote", public_origin="http://fin.ts.net"))
    with pytest.raises(RuntimeError):
        create_app(
            Settings(
                data_dir=tmp_path / "v3",
                deployment_mode="remote",
                remote_proxy="cloudflare_access",
                public_origin="https://fin.ts.net",
            )
        )


def test_remote_tailscale_perimeter_hsts_and_deployment_status(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "v_remote",
        deployment_mode="remote",
        remote_proxy="tailscale_serve",
        public_origin="https://fin.example.ts.net",
    )
    app = create_app(settings)

    with TestClient(app, base_url="https://fin.example.ts.net") as c:
        csrf = init_and_get_csrf(c)
        status_res = c.get("/api/v1/system/deployment-status")
        assert status_res.status_code == 200
        assert status_res.headers.get("strict-transport-security", "").startswith("max-age=31536000")
        body = status_res.json()
        assert body["deployment_mode"] == "remote"
        assert body["remote_proxy"] == "tailscale_serve"
        assert body["tls_active"] is True

        # Disallowed Origin on mutating request -> 403
        bad_origin = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example.com"},
            json={
                "name": "Test",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 100,
            },
        )
        assert bad_origin.status_code == 403

    with TestClient(app, base_url="https://evil.example.com") as evil_host:
        assert evil_host.get("/api/v1/health").status_code == 403


def test_unlock_rate_limiter_429(client: TestClient) -> None:
    csrf = init_and_get_csrf(client, email="alex@example.com", passphrase="correct-horse-battery-staple")
    client.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})

    for _ in range(5):
        res = client.post("/api/v1/vault/unlock", json={"email": "alex@example.com", "passphrase": "wrong-password"})
        assert res.status_code == 401

    limited = client.post("/api/v1/vault/unlock", json={"email": "alex@example.com", "passphrase": "wrong-password"})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    assert limited.json()["error"]["code"] == "RATE_LIMITED"


def test_encrypted_backup_export_and_verify_tamper_detection(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Chase Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 123456,
        },
    )

    bak = client.post("/api/v1/vault/backup", headers={"X-CSRF-Token": csrf})
    assert bak.status_code == 200
    assert bak.content.startswith(b"FINBK1")
    assert b"SQLite format 3" not in bak.content

    ver = client.post(
        "/api/v1/vault/backup/verify",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("fin-backup.finbackup", bak.content, "application/octet-stream")},
    )
    assert ver.status_code == 200, ver.text
    assert ver.json()["valid"] is True
    assert ver.json()["format_version"] == "fin-backup-v1"
    assert ver.json()["db_size_bytes"] > 0

    # Tampering a byte must fail verification with 422
    tampered = bytearray(bak.content)
    tampered[-10] ^= 0xFF
    bad_ver = client.post(
        "/api/v1/vault/backup/verify",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("tampered.finbackup", bytes(tampered), "application/octet-stream")},
    )
    assert bad_ver.status_code == 422
