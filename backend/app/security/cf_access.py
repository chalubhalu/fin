"""JWKS-backed Cloudflare Access JWT verifier (RS256 via cryptography)."""

from __future__ import annotations

import base64
import json
import threading
import time
from typing import Any
from collections.abc import Callable

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.security.ssrf import validate_https_url_and_resolve
from app.services.egress_monitor import egress_monitor

_JWKS_CACHE: dict[str, tuple[float, dict[str, rsa.RSAPublicKey]]] = {}
_JWKS_LAST_FETCH: dict[str, float] = {}
_JWKS_CACHE_LOCK = threading.Lock()
_JWKS_TTL_SECONDS = 900.0
_JWKS_REFRESH_COOLDOWN_SECONDS = 60.0
_CLOCK_SKEW_SECONDS = 30.0


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _rsa_public_key_from_jwk(jwk: dict[str, Any]) -> rsa.RSAPublicKey | None:
    if jwk.get("kty") != "RSA":
        return None
    n_b64 = jwk.get("n")
    e_b64 = jwk.get("e")
    if not isinstance(n_b64, str) or not isinstance(e_b64, str):
        return None
    try:
        n_int = int.from_bytes(_b64url_decode(n_b64), "big")
        e_int = int.from_bytes(_b64url_decode(e_b64), "big")
        return rsa.RSAPublicNumbers(e_int, n_int).public_key()
    except Exception:
        return None


def _normalize_team_domain(team_domain: str) -> str:
    clean = team_domain.strip().lower()
    if clean.startswith("https://"):
        clean = clean[len("https://") :]
    elif clean.startswith("http://"):
        clean = clean[len("http://") :]
    return clean.rstrip("/")


def _fetch_jwks(certs_url: str) -> list[dict[str, Any]]:
    validate_https_url_and_resolve(certs_url)
    allowed, _reason = egress_monitor.check_outbound(certs_url, provider="cloudflare_access", method="GET")
    if not allowed:
        return []
    with httpx.Client(timeout=5.0, follow_redirects=False) as client:
        resp = client.get(certs_url)
        egress_monitor.record_allowed(
            certs_url,
            provider="cloudflare_access",
            method="GET",
            status_code=resp.status_code,
            bytes_received=len(resp.content or b""),
        )
        if resp.status_code != 200:
            return []
        payload = resp.json()
        keys = payload.get("keys")
        return keys if isinstance(keys, list) else []


def _get_public_keys(
    domain: str,
    *,
    force_refresh: bool = False,
    jwks_fetcher: Callable[[str], list[dict[str, Any]]] | None = None,
) -> dict[str, rsa.RSAPublicKey]:
    now_mono = time.monotonic()
    if jwks_fetcher is None:
        with _JWKS_CACHE_LOCK:
            cached = _JWKS_CACHE.get(domain)
            if not force_refresh and cached is not None and (now_mono - cached[0]) < _JWKS_TTL_SECONDS:
                return cached[1]
            last_fetch = _JWKS_LAST_FETCH.get(domain)
            if last_fetch is not None and (now_mono - last_fetch) < _JWKS_REFRESH_COOLDOWN_SECONDS:
                return cached[1] if cached is not None else {}
            _JWKS_LAST_FETCH[domain] = now_mono

    certs_url = f"https://{domain}/cdn-cgi/access/certs"
    try:
        raw_keys = jwks_fetcher(certs_url) if jwks_fetcher is not None else _fetch_jwks(certs_url)
    except Exception:
        raw_keys = []
    key_map: dict[str, rsa.RSAPublicKey] = {}
    for item in raw_keys:
        if not isinstance(item, dict):
            continue
        kid = str(item.get("kid") or "")
        if not kid:
            continue
        pub = _rsa_public_key_from_jwk(item)
        if pub is not None:
            key_map[kid] = pub

    if key_map and jwks_fetcher is None:
        with _JWKS_CACHE_LOCK:
            _JWKS_CACHE[domain] = (now_mono, key_map)
    return key_map


def verify_cloudflare_access_jwt(
    token: str,
    team_domain: str | None,
    expected_aud: str | None,
    *,
    jwks_fetcher: Callable[[str], list[dict[str, Any]]] | None = None,
    now_ts: float | None = None,
) -> bool:
    """Verify a Cloudflare Access Cf-Access-Jwt-Assertion token using RS256 JWKS keys."""
    if not token or not team_domain or not expected_aud:
        return False
    domain = _normalize_team_domain(team_domain)
    if not domain or "/" in domain:
        return False

    parts = token.split(".")
    if len(parts) != 3:
        return False
    header_b64, payload_b64, sig_b64 = parts

    try:
        header = json.loads(_b64url_decode(header_b64))
        claims = json.loads(_b64url_decode(payload_b64))
        sig_bytes = _b64url_decode(sig_b64)
    except Exception:
        return False

    if not isinstance(header, dict) or not isinstance(claims, dict):
        return False
    if header.get("alg") != "RS256":
        return False
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        return False

    expected_iss = f"https://{domain}"
    if str(claims.get("iss") or "").rstrip("/") != expected_iss:
        return False

    aud = claims.get("aud")
    if isinstance(aud, str):
        aud_ok = aud == expected_aud
    elif isinstance(aud, list):
        aud_ok = expected_aud in aud
    else:
        aud_ok = False
    if not aud_ok:
        return False

    current_time = time.time() if now_ts is None else float(now_ts)
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or current_time > (float(exp) + _CLOCK_SKEW_SECONDS):
        return False
    nbf = claims.get("nbf")
    if nbf is not None and (not isinstance(nbf, (int, float)) or current_time < (float(nbf) - _CLOCK_SKEW_SECONDS)):
        return False

    keys = _get_public_keys(domain, jwks_fetcher=jwks_fetcher)
    pub_key = keys.get(kid)
    if pub_key is None and jwks_fetcher is None:
        keys = _get_public_keys(domain, force_refresh=True)
        pub_key = keys.get(kid)
    if pub_key is None:
        return False

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    try:
        pub_key.verify(sig_bytes, signing_input, padding.PKCS1v15(), hashes.SHA256())
        return True
    except InvalidSignature:
        return False
    except Exception:
        return False
