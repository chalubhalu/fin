"""v0.10.0 tests: Member slot sync fix, PNG/JPEG/WebP avatar validation, self-edit authz, and AccountDTO owners."""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.security.crypto import KeyEnvelope
from tests.conftest import init_and_get_csrf

# Valid 1x1 transparent PNG
VALID_1X1_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def test_pre_v04_member_slot_sync_on_unlock(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "sync_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})

        # Simulate pre-v0.4.0 vault.key.json where owner slot lacked display_name
        env = KeyEnvelope.load(settings.key_envelope_path)
        for s in env.slots:
            s.pop("display_name", None)
        env.save(settings.key_envelope_path)

        before = c.get("/api/v1/vault/users").json()["users"]
        assert before[0]["display_name"] == "Member"

        # Unlock syncs real display_name from users table into vault.key.json
        res = c.post(
            "/api/v1/vault/unlock",
            json={"email": "alex@example.com", "passphrase": "alex-passphrase-123"},
        )
        assert res.status_code == 200

        after = c.get("/api/v1/vault/users").json()["users"]
        assert after[0]["display_name"] == "Alex"


def test_rich_profile_avatar_security_and_enriched_accounts(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "profile_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        me_a = c.get("/api/v1/auth/me").json()["user"]

        # Reject SVG XSS vector (SEC-10)
        svg_b64 = base64.b64encode(b"<svg onload=alert(1)></svg>").decode("ascii")
        bad_svg = c.patch(
            f"/api/v1/household/members/{me_a['id']}/profile",
            headers={"X-CSRF-Token": csrf_a},
            json={"avatar_data_url": f"data:image/svg+xml;base64,{svg_b64}"},
        )
        assert bad_svg.status_code == 422

        # Reject spoofed PNG header with non-PNG bytes
        fake_b64 = base64.b64encode(b"NOT_A_PNG_FILE_PAYLOAD").decode("ascii")
        bad_magic = c.patch(
            f"/api/v1/household/members/{me_a['id']}/profile",
            headers={"X-CSRF-Token": csrf_a},
            json={"avatar_data_url": f"data:image/png;base64,{fake_b64}"},
        )
        assert bad_magic.status_code == 422

        # Reject >512 KB image
        big_png = b"\x89PNG\r\n\x1a\n" + (b"A" * (513 * 1024))
        bad_size = c.patch(
            f"/api/v1/household/members/{me_a['id']}/profile",
            headers={"X-CSRF-Token": csrf_a},
            json={"avatar_data_url": f"data:image/png;base64,{base64.b64encode(big_png).decode('ascii')}"},
        )
        assert bad_size.status_code == 413

        # Valid profile update + PNG avatar
        ok = c.patch(
            f"/api/v1/household/members/{me_a['id']}/profile",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "display_name": "Alex",
                "avatar_data_url": f"data:image/png;base64,{VALID_1X1_PNG_B64}",
                "avatar_color": "#4f46e5",
                "employment_status": "employed",
                "employer_name": "Acme Corp",
                "job_title": "Staff Engineer",
                "annual_compensation_minor": 25_000_000,
                "target_retirement_age": 55,
            },
        )
        assert ok.status_code == 200, ok.text
        m = ok.json()["member"]
        assert m["display_name"] == "Alex"
        assert m["avatar_color"] == "#4f46e5"
        assert m["avatar_data_url"].startswith("data:image/png;base64,")
        assert m["annual_compensation_minor"] == 25_000_000

        # AccountDTO includes enriched owner metadata
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "chase",
                "name": "Chase Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 100000,
            },
        ).json()
        assert acc["owner_display_name"] == "Alex"
        assert acc["owner_avatar_color"] == "#4f46e5"
        assert acc["owner_avatar_data_url"].startswith("data:image/png;base64,")

        # Enroll partner Jordan & verify cross-user profile edit returns 403 (SEC-26)
        sam = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={"display_name": "Jordan", "email": "jordan@example.com", "passphrase": "jordan-passphrase-456"},
        ).json()["member"]

        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        c.post("/api/v1/vault/unlock", json={"user_id": sam["id"], "passphrase": "jordan-passphrase-456"})
        csrf_b = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        forbid = c.patch(
            f"/api/v1/household/members/{me_a['id']}/profile",
            headers={"X-CSRF-Token": csrf_b},
            json={"display_name": "Hacked"},
        )
        assert forbid.status_code == 403
