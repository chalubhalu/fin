"""Independent QA & Security verification for v0.5 Remote Perimeter, Rate Limiting, Backups, and Docker (SEC-28..SEC-35)."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _v05_available() -> bool:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    return hasattr(Settings, "model_fields") and "public_origin" in Settings.model_fields


def test_v05_docker_and_gitignore_hardening() -> None:
    """SEC-28, SEC-35: Verify non-root Dockerfile, loopback-only docker-compose, no Docker socket, and .finbackup ignored."""
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "USER " in dockerfile and "USER root" not in dockerfile.splitlines()[-10:]
    assert "127.0.0.1:8420:8420" in compose or "${FIN_DOCKER_BIND:-127.0.0.1}:8420:8420" in compose
    assert "docker.sock" not in compose
    assert "cap_drop" in compose and "ALL" in compose
    assert "no-new-privileges" in compose

    for sample in ["backup.finbackup", "fin-data/vault.sqlcipher"]:
        res = subprocess.run(["git", "check-ignore", "-q", sample], cwd=REPO_ROOT, check=False)
        assert res.returncode == 0, f"{sample} must be ignored by .gitignore"


def test_v05_remote_mode_fail_closed_and_hsts(tmp_path: Path) -> None:
    """SEC-28, SEC-29: Remote mode without https:// public_origin fails closed; valid origin enforces Host & HSTS."""
    if not _v05_available():
        pytest.skip("v0.5 Settings.public_origin not yet implemented")
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    with pytest.raises(Exception):
        create_app(Settings(data_dir=tmp_path / "bad_remote", deployment_mode="remote", public_origin="http://insecure.example"))

    app = create_app(
        Settings(
            data_dir=tmp_path / "ok_remote",
            deployment_mode="remote",
            public_origin="https://fin.tailnet.ts.net",
            remote_proxy="tailscale_serve",
        )
    )
    with TestClient(app, base_url="https://fin.tailnet.ts.net") as client:
        assert client.get("/api/v1/health", headers={"Host": "evil.com"}).status_code == 403
        ok = client.get("/api/v1/health", headers={"Host": "fin.tailnet.ts.net"})
        assert ok.status_code == 200
        assert "max-age=31536000" in ok.headers.get("strict-transport-security", "")


def test_render_remote_proxy_uses_external_url_and_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FIN_REMOTE_PROXY=render auto-resolves HTTPS RENDER_EXTERNAL_URL and fails closed when missing/non-HTTPS."""
    if not _v05_available():
        pytest.skip("v0.5 Settings.public_origin not yet implemented")
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    with pytest.raises(RuntimeError):
        create_app(Settings(data_dir=tmp_path / "render_missing", deployment_mode="remote", remote_proxy="render"))

    monkeypatch.setenv("RENDER_EXTERNAL_URL", "http://insecure.onrender.com")
    with pytest.raises(RuntimeError):
        create_app(Settings(data_dir=tmp_path / "render_http", deployment_mode="remote", remote_proxy="render"))

    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://fin-vault.onrender.com/")
    app = create_app(Settings(data_dir=tmp_path / "render_ok", deployment_mode="remote", remote_proxy="render"))
    with TestClient(app, base_url="https://fin-vault.onrender.com") as client:
        assert client.get("/api/v1/health", headers={"Host": "evil.com"}).status_code == 403
        ok = client.get("/api/v1/health", headers={"Host": "fin-vault.onrender.com"})
        assert ok.status_code == 200
        assert "max-age=31536000" in ok.headers.get("strict-transport-security", "")


def test_v05_unlock_rate_limit_and_encrypted_backup_verify(tmp_path: Path) -> None:
    """SEC-31, SEC-34: Brute-force unlock returns 429; encrypted .finbackup verifies cleanly and rejects tampering."""
    if not _v05_available():
        pytest.skip("v0.5 not yet implemented")
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v05", deployment_mode="local"))

    with TestClient(app, base_url="http://127.0.0.1:8420") as client:
        r_init = client.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Backup Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "correct-horse-battery-staple",
            },
        )
        assert r_init.status_code == 201
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        h = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

        # Seed canary account
        client.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "chase",
                "name": "CANARY_BACKUP_ACCT_777",
                "mask_last4": "7777",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 500_000,
            },
        )

        # Download encrypted backup bundle
        bk = client.post("/api/v1/vault/backup", headers=h)
        assert bk.status_code == 200, bk.text
        bundle = bk.content
        assert len(bundle) > 64
        assert b"CANARY_BACKUP_ACCT_777" not in bundle
        assert b"SQLite format 3" not in bundle

        # Verify valid bundle
        v_ok = client.post(
            "/api/v1/vault/backup/verify",
            headers=h,
            files={"file": ("fin.finbackup", bundle, "application/octet-stream")},
        )
        assert v_ok.status_code == 200, v_ok.text
        assert v_ok.json()["valid"] is True

        # Tampered bundle MUST fail verification
        tampered = bytearray(bundle)
        tampered[-10] ^= 0xFF
        v_bad = client.post(
            "/api/v1/vault/backup/verify",
            headers=h,
            files={"file": ("tampered.finbackup", bytes(tampered), "application/octet-stream")},
        )
        assert v_bad.status_code in (400, 422) or (v_bad.status_code == 200 and v_bad.json()["valid"] is False)

        # Lock and test brute-force 429 rate limiting
        client.post("/api/v1/vault/lock", headers=h)
        statuses = []
        for _ in range(7):
            resp = client.post(
                "/api/v1/vault/unlock",
                json={"email": "alex@example.com", "passphrase": "wrong-password-guess"},
            )
            statuses.append(resp.status_code)
        assert 429 in statuses, f"Expected 429 rate limit after repeated failures, got {statuses}"
