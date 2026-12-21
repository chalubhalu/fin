"""Tests for v3.9.2: WebAuthn / Passkey Biometrics Login & Local AI Chat Error Diagnostics (SEC-01)."""

from __future__ import annotations

import secrets
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.llm_provider import llm_manager
from app.services.webauthn_service import BIO_WRAP_COOKIE_NAME, b64url_encode, challenge_store


@pytest.fixture()
def vault_env(tmp_path: Path):
    challenge_store.clear()
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        res = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Bio Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert res.status_code in (200, 201), res.text
        user_id = res.json()["user"]["id"]
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        yield app, c, csrf, user_id


def _fake_verified_reg(cred_bytes: bytes, pub_key_bytes: bytes, sign_count: int = 1):
    return SimpleNamespace(
        credential_id=cred_bytes,
        credential_public_key=pub_key_bytes,
        sign_count=sign_count,
    )


def _fake_verified_auth(new_sign_count: int = 2):
    return SimpleNamespace(new_sign_count=new_sign_count)


def test_prf_registration_has_passkeys_toggle_and_locked_vault_unlock(vault_env) -> None:
    app, c, csrf, user_id = vault_env

    # Initially has_passkeys is False
    users_before = c.get("/api/v1/vault/users").json()["users"]
    assert len(users_before) == 1
    assert users_before[0]["has_passkeys"] is False

    # Request registration options
    opt_res = c.post(
        "/api/v1/auth/webauthn/register/options",
        headers={"X-CSRF-Token": csrf},
        json={"device_name": "iPhone Face ID"},
    )
    assert opt_res.status_code == 200, opt_res.text
    opt_data = opt_res.json()
    assert opt_data["challenge_id"]
    assert opt_data["prf_salt"]
    assert opt_data["options"]["authenticatorSelection"]["userVerification"] == "required"

    cred_bytes = secrets.token_bytes(32)
    cred_id = b64url_encode(cred_bytes)
    pub_bytes = secrets.token_bytes(65)
    prf_output = b64url_encode(secrets.token_bytes(32))

    # Verify registration in PRF mode
    with patch(
        "app.services.webauthn_service.webauthn.verify_registration_response",
        return_value=_fake_verified_reg(cred_bytes, pub_bytes, sign_count=1),
    ):
        reg_res = c.post(
            "/api/v1/auth/webauthn/register/verify",
            headers={"X-CSRF-Token": csrf},
            json={
                "challenge_id": opt_data["challenge_id"],
                "device_name": "iPhone Face ID",
                "credential": {"id": cred_id, "rawId": cred_id, "type": "public-key", "response": {}},
                "prf_output": prf_output,
            },
        )
    assert reg_res.status_code == 201, reg_res.text
    cred_dto = reg_res.json()["credential"]
    assert cred_dto["id"] == cred_id
    assert cred_dto["mode"] == "prf"
    assert cred_dto["device_name"] == "iPhone Face ID"

    # has_passkeys is now True
    users_after = c.get("/api/v1/vault/users").json()["users"]
    assert users_after[0]["has_passkeys"] is True

    # Credentials list returns our enrolled passkey
    creds_list = c.get("/api/v1/auth/webauthn/credentials").json()["credentials"]
    assert [x["id"] for x in creds_list] == [cred_id]

    # Lock the vault completely
    lock_res = c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})
    assert lock_res.status_code == 200
    assert app.state.vault_runtime.is_unlocked is False
    assert c.get("/api/v1/auth/me").status_code == 401

    # Unlock locked vault via WebAuthn PRF flow
    lo_res = c.post("/api/v1/auth/webauthn/login/options", json={"user_id": user_id})
    assert lo_res.status_code == 200, lo_res.text
    lo_data = lo_res.json()
    assert lo_data["prf_salts"][cred_id] == opt_data["prf_salt"]
    assert lo_data["options"]["userVerification"] == "required"

    with patch(
        "app.services.webauthn_service.webauthn.verify_authentication_response",
        return_value=_fake_verified_auth(new_sign_count=2),
    ):
        lv_res = c.post(
            "/api/v1/auth/webauthn/login/verify",
            json={
                "challenge_id": lo_data["challenge_id"],
                "user_id": user_id,
                "credential": {"id": cred_id, "rawId": cred_id, "type": "public-key", "response": {}},
                "prf_output": prf_output,
            },
        )
    assert lv_res.status_code == 200, lv_res.text
    assert lv_res.json()["user"]["id"] == user_id
    assert app.state.vault_runtime.is_unlocked is True
    assert c.get("/api/v1/auth/me").status_code == 200

    # Replay same challenge -> rejected 401
    with patch(
        "app.services.webauthn_service.webauthn.verify_authentication_response",
        return_value=_fake_verified_auth(new_sign_count=3),
    ):
        replay = c.post(
            "/api/v1/auth/webauthn/login/verify",
            json={
                "challenge_id": lo_data["challenge_id"],
                "user_id": user_id,
                "credential": {"id": cred_id, "rawId": cred_id, "type": "public-key", "response": {}},
                "prf_output": prf_output,
            },
        )
    assert replay.status_code == 401


def test_device_cookie_mode_missing_cookie_rejection_and_cross_user_revoke(vault_env) -> None:
    app, c, csrf, user_id = vault_env

    opt_data = c.post(
        "/api/v1/auth/webauthn/register/options",
        headers={"X-CSRF-Token": csrf},
        json={"device_name": "Mac Touch ID"},
    ).json()

    cred_bytes = secrets.token_bytes(32)
    cred_id = b64url_encode(cred_bytes)
    pub_bytes = secrets.token_bytes(65)

    # Register WITHOUT prf_output -> device_cookie mode sets HttpOnly fin_bio_wrap cookie
    with patch(
        "app.services.webauthn_service.webauthn.verify_registration_response",
        return_value=_fake_verified_reg(cred_bytes, pub_bytes, sign_count=0),
    ):
        reg_res = c.post(
            "/api/v1/auth/webauthn/register/verify",
            headers={"X-CSRF-Token": csrf},
            json={
                "challenge_id": opt_data["challenge_id"],
                "device_name": "Mac Touch ID",
                "credential": {"id": cred_id, "rawId": cred_id, "type": "public-key", "response": {}},
                "prf_output": None,
            },
        )
    assert reg_res.status_code == 201, reg_res.text
    assert reg_res.json()["credential"]["mode"] == "device_cookie"
    assert BIO_WRAP_COOKIE_NAME in reg_res.cookies

    # Add partner and verify cross-user revoke returns 404
    m_res = c.post(
        "/api/v1/household/members",
        headers={"X-CSRF-Token": csrf},
        json={
            "display_name": "Sam",
            "email": "sam-bio@example.com",
            "passphrase": "partnerpassword123",
            "role": "partner",
        },
    )
    assert m_res.status_code in (200, 201)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c_partner:
        c_partner.post(
            "/api/v1/vault/unlock",
            json={"email": "sam-bio@example.com", "passphrase": "partnerpassword123"},
        )
        p_csrf = c_partner.get("/api/v1/auth/csrf").json()["csrf_token"]
        assert c_partner.get("/api/v1/auth/webauthn/credentials").json()["credentials"] == []
        assert (
            c_partner.delete(
                f"/api/v1/auth/webauthn/credentials/{cred_id}",
                headers={"X-CSRF-Token": p_csrf},
            ).status_code
            == 404
        )

    # Lock vault and test missing fin_bio_wrap cookie -> rejected 401
    c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})
    with TestClient(app, base_url="http://127.0.0.1:8420") as c_nocookie:
        lo_bad = c_nocookie.post("/api/v1/auth/webauthn/login/options", json={"user_id": user_id}).json()
        with patch(
            "app.services.webauthn_service.webauthn.verify_authentication_response",
            return_value=_fake_verified_auth(new_sign_count=0),
        ):
            bad_unlock = c_nocookie.post(
                "/api/v1/auth/webauthn/login/verify",
                json={
                    "challenge_id": lo_bad["challenge_id"],
                    "user_id": user_id,
                    "credential": {"id": cred_id, "rawId": cred_id, "type": "public-key", "response": {}},
                },
            )
        assert bad_unlock.status_code == 401

    # Expired challenge -> rejected 401
    lo_exp = c.post("/api/v1/auth/webauthn/login/options", json={"user_id": user_id}).json()
    with challenge_store._lock:
        challenge_store._store[lo_exp["challenge_id"]].expires_at = time.monotonic() - 1.0
    exp_res = c.post(
        "/api/v1/auth/webauthn/login/verify",
        json={
            "challenge_id": lo_exp["challenge_id"],
            "user_id": user_id,
            "credential": {"id": cred_id, "rawId": cred_id, "type": "public-key", "response": {}},
        },
    )
    assert exp_res.status_code == 401

    # Valid unlock with fin_bio_wrap cookie succeeds
    lo_ok = c.post("/api/v1/auth/webauthn/login/options", json={"user_id": user_id}).json()
    with patch(
        "app.services.webauthn_service.webauthn.verify_authentication_response",
        return_value=_fake_verified_auth(new_sign_count=1),
    ):
        ok_res = c.post(
            "/api/v1/auth/webauthn/login/verify",
            json={
                "challenge_id": lo_ok["challenge_id"],
                "user_id": user_id,
                "credential": {"id": cred_id, "rawId": cred_id, "type": "public-key", "response": {}},
            },
        )
    assert ok_res.status_code == 200, ok_res.text
    assert app.state.vault_runtime.is_unlocked is True

    # Owner revokes credential -> has_passkeys returns to False
    new_csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
    del_res = c.delete(f"/api/v1/auth/webauthn/credentials/{cred_id}", headers={"X-CSRF-Token": new_csrf})
    assert del_res.status_code == 200
    assert del_res.json() == {"deleted": True, "id": cred_id}
    users_final = c.get("/api/v1/vault/users").json()["users"]
    alex_sel = next(u for u in users_final if u["id"] == user_id)
    assert alex_sel["has_passkeys"] is False


def test_advisor_chat_fallback_includes_llm_last_error_diagnostic(vault_env) -> None:
    _app, c, csrf, _user_id = vault_env

    llm_manager.update_settings(
        provider="ollama",
        base_url="http://127.0.0.1:11434",
        model="gemma4:e4b",
        timeout_seconds=15.0,
    )
    tid = c.post(
        "/api/v1/advisor/threads",
        headers={"X-CSRF-Token": csrf},
        json={"scope": "household", "context_preset": "all"},
    ).json()["thread"]["id"]

    with patch("app.services.llm_provider.httpx.Client", side_effect=BrokenPipeError("broken pipe")):
        res = c.post(
            f"/api/v1/advisor/threads/{tid}/messages",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Give me a quick financial checkup"},
        )
    assert res.status_code == 200, res.text
    steps = res.json()["assistant_message"]["grounding_steps"]
    fallback_steps = [s for s in steps if s["label"] == "Inference Fallback"]
    assert len(fallback_steps) == 1
    assert "BrokenPipeError" in fallback_steps[0]["detail"]
