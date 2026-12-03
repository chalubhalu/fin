"""Tests verifying P0/P1/schema-tracking review mitigations (auth throttling, trusted proxies, CF Access RS256 JWT, MCP version, schema_migrations)."""

from __future__ import annotations

import base64
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AuthSession
from app.main import _extract_trusted_client_ip, create_app
from app.mcp_server import handle_mcp_request
import app.security.cf_access as cf_access_mod
from app.security.cf_access import verify_cloudflare_access_jwt


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _int_b64(val: int) -> str:
    length = (val.bit_length() + 7) // 8
    return _b64url(val.to_bytes(length, "big"))


def _sign_rs256_jwt(priv: rsa.RSAPrivateKey, kid: str, claims: dict) -> str:
    header = {"alg": "RS256", "kid": kid, "typ": "JWT"}
    h_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    c_b64 = _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{c_b64}".encode("ascii")
    sig = priv.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{h_b64}.{c_b64}.{_b64url(sig)}"


def test_auth_session_last_active_throttled_and_idle_timeout_enforced(tmp_path: Path) -> None:
    """Back-to-back GETs avoid writing last_active_at; stale >=60s requests refresh it; expired sessions fail 401."""
    app = create_app(Settings(data_dir=tmp_path / "vault_auth", deployment_mode="local", idle_timeout_seconds=300))
    with TestClient(app, base_url="http://127.0.0.1:8420") as client:
        res = client.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Throttle Test",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "correct-horse-battery-staple",
            },
        )
        assert res.status_code == 201
        assert client.get("/api/v1/auth/me").status_code == 200

        with Session(app.state.vault_runtime.engine) as db:
            sess = db.scalar(select(AuthSession))
            assert sess is not None
            initial_ts = sess.last_active_at

        # Immediate repeat GET should NOT rewrite last_active_at
        assert client.get("/api/v1/auth/me").status_code == 200
        with Session(app.state.vault_runtime.engine) as db:
            sess = db.scalar(select(AuthSession))
            assert sess is not None
            assert sess.last_active_at == initial_ts

            # Push last_active_at 90s into the past (< idle_timeout_seconds=300, >= 60s throttle)
            stale_dt = datetime.now(timezone.utc) - timedelta(seconds=90)
            sess.last_active_at = stale_dt.isoformat()
            db.commit()

        assert client.get("/api/v1/auth/me").status_code == 200
        with Session(app.state.vault_runtime.engine) as db:
            sess = db.scalar(select(AuthSession))
            assert sess is not None
            assert datetime.fromisoformat(sess.last_active_at) > stale_dt + timedelta(seconds=30)

            # Push beyond idle_timeout_seconds=300 -> must revoke & return 401
            sess.last_active_at = (datetime.now(timezone.utc) - timedelta(seconds=400)).isoformat()
            db.commit()

        assert client.get("/api/v1/auth/me").status_code == 401


def test_trusted_proxy_cidrs_and_render_vpc_peer_detection() -> None:
    """Render VPC peers & explicit FIN_TRUSTED_PROXY_CIDRS are trusted; untrusted public peers are rejected."""
    render_cfg = Settings(
        deployment_mode="remote",
        remote_proxy="render",
        public_origin="https://fin-test.onrender.com",
    )
    assert render_cfg.is_trusted_proxy_peer("127.0.0.1") is True
    assert render_cfg.is_trusted_proxy_peer("10.214.5.19") is True
    assert render_cfg.is_trusted_proxy_peer("100.64.12.8") is True
    assert render_cfg.is_trusted_proxy_peer("198.51.100.25") is False
    assert render_cfg.is_trusted_proxy_peer("1.1.1.1") is False

    custom_cfg = Settings(
        deployment_mode="local",
        trusted_proxy_cidrs="203.0.113.0/24, 198.51.100.42/32",
    )
    assert custom_cfg.is_trusted_proxy_peer("203.0.113.7") is True
    assert custom_cfg.is_trusted_proxy_peer("198.51.100.42") is True
    assert custom_cfg.is_trusted_proxy_peer("8.8.8.8") is False


def test_cloudflare_access_jwks_rs256_verifier_and_app_default(tmp_path: Path) -> None:
    """Real RSA-2048 JWKS verification accepts valid tokens and rejects wrong aud/iss/exp/tampered sigs."""
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_nums = priv.public_key().public_numbers()
    kid = "cf-test-key-1"
    jwks = [{"kty": "RSA", "kid": kid, "n": _int_b64(pub_nums.n), "e": _int_b64(pub_nums.e)}]

    now = int(time.time())
    team = "myteam.cloudflareaccess.com"
    aud = "expected-aud-tag-123"

    good_jwt = _sign_rs256_jwt(
        priv,
        kid,
        {"iss": f"https://{team}", "aud": [aud], "exp": now + 300, "nbf": now - 10, "sub": "user@example.com"},
    )
    assert verify_cloudflare_access_jwt(good_jwt, team, aud, jwks_fetcher=lambda _url: jwks, now_ts=now) is True

    # Tampered signature fails
    h, c, s = good_jwt.split(".")
    tampered_s = ("A" if s[0] != "A" else "B") + s[1:]
    assert verify_cloudflare_access_jwt(f"{h}.{c}.{tampered_s}", team, aud, jwks_fetcher=lambda _url: jwks, now_ts=now) is False

    # Wrong audience / issuer / expired exp fail
    bad_aud = _sign_rs256_jwt(priv, kid, {"iss": f"https://{team}", "aud": ["other"], "exp": now + 300})
    bad_iss = _sign_rs256_jwt(priv, kid, {"iss": "https://evil.cloudflareaccess.com", "aud": [aud], "exp": now + 300})
    expired = _sign_rs256_jwt(priv, kid, {"iss": f"https://{team}", "aud": [aud], "exp": now - 120})
    assert verify_cloudflare_access_jwt(bad_aud, team, aud, jwks_fetcher=lambda _url: jwks, now_ts=now) is False
    assert verify_cloudflare_access_jwt(bad_iss, team, aud, jwks_fetcher=lambda _url: jwks, now_ts=now) is False
    assert verify_cloudflare_access_jwt(expired, team, aud, jwks_fetcher=lambda _url: jwks, now_ts=now) is False

    # create_app wires verify_cloudflare_access_jwt by default and validates live HTTP requests
    app = create_app(
        Settings(
            data_dir=tmp_path / "cf_app",
            deployment_mode="remote",
            remote_proxy="cloudflare_access",
            public_origin="https://fin.example.com",
            cf_access_team_domain=team,
            cf_access_aud=aud,
        )
    )
    assert app.state.cf_jwt_verifier is verify_cloudflare_access_jwt
    app.state.cf_jwt_verifier = lambda tok, td, ea: verify_cloudflare_access_jwt(
        tok, td, ea, jwks_fetcher=lambda _url: jwks, now_ts=now
    )
    with TestClient(app, base_url="https://fin.example.com") as client:
        assert client.get("/api/v1/health", headers={"Host": "fin.example.com"}).status_code == 401
        ok = client.get(
            "/api/v1/health",
            headers={"Host": "fin.example.com", "Cf-Access-Jwt-Assertion": good_jwt},
        )
        assert ok.status_code == 200


def test_mcp_version_matches_settings_and_schema_migrations_recorded(tmp_path: Path) -> None:
    """MCP serverInfo.version uses Settings().app_version and ensure_schema populates schema_migrations."""
    init_resp = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["version"] == Settings().app_version

    app = create_app(Settings(data_dir=tmp_path / "mig_check", deployment_mode="local"))
    with TestClient(app, base_url="http://127.0.0.1:8420") as client:
        res = client.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Schema Check",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "correct-horse-battery-staple",
            },
        )
        assert res.status_code == 201
        with Session(app.state.vault_runtime.engine) as db:
            versions = {
                row[0]
                for row in db.execute(text("SELECT version FROM schema_migrations")).fetchall()
            }
            assert {"v3_3_1_baseline", "v3_3_2_review_mitigations"}.issubset(versions)


def test_jwks_force_refresh_cooldown_prevents_unknown_kid_flood(monkeypatch) -> None:
    """Unknown-kid JWT floods cannot bypass the 60s JWKS refresh cooldown."""
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_nums = priv.public_key().public_numbers()
    known_jwks = [{"kty": "RSA", "kid": "known-kid", "n": _int_b64(pub_nums.n), "e": _int_b64(pub_nums.e)}]

    now = int(time.time())
    team = "cooldown.cloudflareaccess.com"
    aud = "cooldown-aud"

    cf_access_mod._JWKS_CACHE.clear()
    cf_access_mod._JWKS_LAST_FETCH.clear()
    fetch_calls = 0

    def _counting_fetch(_url: str):
        nonlocal fetch_calls
        fetch_calls += 1
        return known_jwks

    monkeypatch.setattr(cf_access_mod, "_fetch_jwks", _counting_fetch)

    unknown_kid_jwt = _sign_rs256_jwt(
        priv,
        "attacker-random-kid-1",
        {"iss": f"https://{team}", "aud": [aud], "exp": now + 300},
    )
    for _ in range(5):
        assert verify_cloudflare_access_jwt(unknown_kid_jwt, team, aud, now_ts=now) is False

    # First miss populates cache and hits cooldown; subsequent floods trigger 0 extra fetches
    assert fetch_calls == 1


def test_right_to_left_xff_and_cf_connecting_ip_extraction() -> None:
    """Client IP walks X-Forwarded-For right-to-left skipping proxies, preferring CF-Connecting-IP for cf_access."""
    from starlette.requests import Request

    def _make_req(headers: dict[str, str]) -> Request:
        raw_headers = [(k.lower().encode("ascii"), v.encode("ascii")) for k, v in headers.items()]
        return Request({"type": "http", "headers": raw_headers, "method": "GET", "path": "/api/v1/health", "scheme": "https"})

    render_cfg = Settings(
        deployment_mode="remote",
        remote_proxy="render",
        public_origin="https://fin-test.onrender.com",
    )
    # Attacker sends spoofed leftmost IP 9.9.9.9; Render appends real client 198.51.100.77 and VPC hop 10.0.1.5
    req = _make_req({"x-forwarded-for": "9.9.9.9, 1.1.1.1, 10.0.1.5"})
    assert _extract_trusted_client_ip(req, render_cfg, "10.0.1.5") == "1.1.1.1"

    # Malformed non-IP leftmost token ignored; real right-most non-proxy IP selected
    req_dirty = _make_req({"x-forwarded-for": "spoofed-text, 8.8.4.4, 100.64.0.10"})
    assert _extract_trusted_client_ip(req_dirty, render_cfg, "10.0.1.5") == "8.8.4.4"

    # Empty or all-trusted-proxy XFF falls back to peer_ip
    req_all_proxy = _make_req({"x-forwarded-for": "10.0.0.1, 127.0.0.1"})
    assert _extract_trusted_client_ip(req_all_proxy, render_cfg, "10.0.1.5") == "10.0.1.5"

    # Cloudflare Access prefers CF-Connecting-IP over XFF
    cf_cfg = Settings(
        deployment_mode="remote",
        remote_proxy="cloudflare_access",
        public_origin="https://fin.example.com",
        cf_access_team_domain="myteam.cloudflareaccess.com",
        cf_access_aud="aud-123",
    )
    req_cf = _make_req({"cf-connecting-ip": "8.8.8.8", "x-forwarded-for": "9.9.9.9, 1.1.1.1"})
    assert _extract_trusted_client_ip(req_cf, cf_cfg, "127.0.0.1") == "8.8.8.8"
