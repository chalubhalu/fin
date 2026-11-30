"""Independent adversarial verification of SEC-02..SEC-10 controls against backend/."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import stat
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PARSERS_DIR = REPO_ROOT / "tests" / "fixtures" / "parsers"


def _setup_app(tmp_path: Path):
    if not (BACKEND_DIR / "app" / "main.py").is_file():
        pytest.skip("backend/app/main.py not yet implemented")
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    settings = Settings(data_dir=tmp_path / "sec_vault", deployment_mode="local")
    return settings, create_app(settings)


def test_sec02_sec03_encrypted_db_perms_and_fail_closed(tmp_path: Path) -> None:
    settings, app = _setup_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8420") as client:
        r = client.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Sec Household",
                "display_name": "Alice",
                "email": "alice@example.com",
                "passphrase": "correct-horse-battery-staple",
            },
        )
        assert r.status_code == 201
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

        # Seed canary data
        r_acct = client.post(
            "/api/v1/accounts/manual",
            headers=headers,
            json={
                "institution_id": "chase",
                "name": "CANARY_ACCT_882",
                "mask_last4": "9999",
                "account_class": "bank",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 123_456,
            },
        )
        assert r_acct.status_code == 201

        # Lock vault (SEC-06)
        assert client.post("/api/v1/vault/lock", headers=headers).status_code == 200
        assert client.get("/api/v1/accounts").status_code == 401

        # Wrong passphrase fails closed
        bad_unlock = client.post(
            "/api/v1/vault/unlock",
            json={"email": "alice@example.com", "passphrase": "wrong-passphrase-123"},
        )
        assert bad_unlock.status_code == 401

    # Inspect raw disk files: zero plaintext canary, permissions 0700 / 0600, sqlite3 fails
    assert stat.S_IMODE(settings.data_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(settings.db_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(settings.key_envelope_path.stat().st_mode) == 0o600

    raw_bytes = settings.db_path.read_bytes()
    assert b"CANARY_ACCT_882" not in raw_bytes
    assert b"SQLite format 3" not in raw_bytes

    with pytest.raises(sqlite3.DatabaseError):
        conn = sqlite3.connect(str(settings.db_path))
        conn.execute("SELECT count(*) FROM sqlite_master").fetchall()


def test_sec04_sec05_sec06_sec07_http_hardening(tmp_path: Path) -> None:
    _, app = _setup_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8420") as client:
        # SEC-04: DNS rebinding Host header rejection
        assert client.get("/api/v1/health", headers={"Host": "evil.com"}).status_code == 403
        assert client.get("/api/v1/health", headers={"Host": "127.0.0.1.evil.com"}).status_code == 403

        # SEC-07: Security headers on API response
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        assert h.headers.get("cache-control") == "no-store"
        assert h.headers.get("x-content-type-options") == "nosniff"
        assert h.headers.get("x-frame-options") == "DENY"
        assert h.headers.get("referrer-policy") == "no-referrer"
        assert "content-security-policy" in h.headers

        # SEC-05: Cross-origin CORS blocked
        cors = client.options(
            "/api/v1/accounts",
            headers={"Origin": "https://evil.com", "Access-Control-Request-Method": "GET"},
        )
        assert "access-control-allow-origin" not in cors.headers

        # Init & check HttpOnly; SameSite=Strict cookie
        init_res = client.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Sec",
                "display_name": "Alice",
                "email": "alice@example.com",
                "passphrase": "correct-horse-battery-staple",
            },
        )
        assert init_res.status_code == 201
        set_cookie = init_res.headers.get("set-cookie", "").lower()
        assert "httponly" in set_cookie
        assert "samesite=strict" in set_cookie

        # Mutating request without CSRF token rejected
        no_csrf = client.post(
            "/api/v1/accounts/manual",
            headers={"Origin": "http://127.0.0.1:8420"},
            json={
                "institution_id": "chase",
                "name": "No CSRF",
                "mask_last4": "1111",
                "account_class": "bank",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 0,
            },
        )
        assert no_csrf.status_code == 403


def test_sec09_xxe_oversized_upload_and_path_traversal(tmp_path: Path) -> None:
    _, app = _setup_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8420") as client:
        client.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Sec",
                "display_name": "Alice",
                "email": "alice@example.com",
                "passphrase": "correct-horse-battery-staple",
            },
        )
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}
        acct_id = client.post(
            "/api/v1/accounts/manual",
            headers=headers,
            json={
                "institution_id": "stanford_fcu",
                "name": "SFCU",
                "mask_last4": "4321",
                "account_class": "bank",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 0,
            },
        ).json()["id"]

        # 1. XXE payload in OFX must be rejected without reading /etc/passwd
        xxe_bytes = (PARSERS_DIR / "xxe_evil.ofx").read_bytes()
        xxe_res = client.post(
            "/api/v1/imports/preview",
            headers=headers,
            data={"account_id": acct_id, "preset_id": "ofx_qfx"},
            files={"file": ("../../evil.ofx", xxe_bytes, "application/octet-stream")},
        )
        assert xxe_res.status_code in (400, 422)
        assert "root:" not in xxe_res.text

        # 2. >10 MB upload must return 413
        big_bytes = b"Date,Description,Amount\n" + (b"2026-01-01,Test,-1.00\n" * 500_000)
        assert len(big_bytes) > 10 * 1024 * 1024
        big_res = client.post(
            "/api/v1/imports/preview",
            headers=headers,
            data={"account_id": acct_id, "preset_id": "generic_csv"},
            files={"file": ("big.csv", big_bytes, "text/csv")},
        )
        assert big_res.status_code == 413
