"""WebAuthn / Passkey Biometric Authentication Service (Face ID, Touch ID, Android Fingerprint)."""

from __future__ import annotations

import base64
import json
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import webauthn
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.config import Settings
from app.db.engine import VaultRuntime
from app.db.models import AuditLog, Household, User, utc_now_iso
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.crypto import KeyEnvelope
from app.services.vault_service import is_vault_initialized, unlock_vault_with_dek

BIO_WRAP_COOKIE_NAME = "fin_bio_wrap"
CHALLENGE_TTL_SECONDS = 120.0
RP_DISPLAY_NAME = "Fin Personal Wealth"


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(value: str) -> bytes:
    clean = (value or "").strip()
    pad = "=" * ((4 - len(clean) % 4) % 4)
    return base64.urlsafe_b64decode((clean + pad).encode("ascii"))


def decode_bio_wrap_cookie(raw_cookie: str | None) -> dict[str, str]:
    """Decode HttpOnly fin_bio_wrap cookie mapping credential_id -> base64url(device_secret)."""
    if not raw_cookie:
        return {}
    try:
        parsed = json.loads(b64url_decode(raw_cookie).decode("utf-8"))
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items() if isinstance(k, str) and isinstance(v, str)}
    except Exception:
        pass
    return {}


def encode_bio_wrap_cookie(mapping: dict[str, str]) -> str:
    return b64url_encode(json.dumps(mapping, separators=(",", ":")).encode("utf-8"))


@dataclass
class _ChallengeRecord:
    challenge_bytes: bytes
    kind: str  # "register" | "login"
    user_id: str
    rp_id: str
    expected_origins: list[str]
    prf_salt_b64: str | None
    expires_at: float


class WebAuthnChallengeStore:
    """Thread-safe, single-use, 120s-TTL WebAuthn challenge store."""

    def __init__(self, ttl_seconds: float = CHALLENGE_TTL_SECONDS) -> None:
        self._lock = threading.Lock()
        self._ttl = ttl_seconds
        self._store: dict[str, _ChallengeRecord] = {}

    def _prune_locked(self, now: float) -> None:
        expired = [cid for cid, rec in self._store.items() if rec.expires_at <= now]
        for cid in expired:
            self._store.pop(cid, None)

    def issue(
        self,
        *,
        kind: str,
        user_id: str,
        rp_id: str,
        expected_origins: list[str],
        prf_salt_b64: str | None = None,
    ) -> tuple[str, bytes]:
        now = time.monotonic()
        challenge_id = secrets.token_urlsafe(24)
        challenge_bytes = secrets.token_bytes(32)
        with self._lock:
            self._prune_locked(now)
            self._store[challenge_id] = _ChallengeRecord(
                challenge_bytes=challenge_bytes,
                kind=kind,
                user_id=user_id,
                rp_id=rp_id,
                expected_origins=list(expected_origins),
                prf_salt_b64=prf_salt_b64,
                expires_at=now + self._ttl,
            )
        return challenge_id, challenge_bytes

    def consume(self, challenge_id: str, *, expected_kind: str, expected_user_id: str) -> _ChallengeRecord:
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            rec = self._store.pop(challenge_id, None)
        if rec is None or rec.expires_at <= now:
            raise ApiError("UNAUTHORIZED", "Biometric challenge expired or already used. Please try again.", status_code=401)
        if rec.kind != expected_kind or rec.user_id != expected_user_id:
            raise ApiError("UNAUTHORIZED", "Biometric challenge mismatch.", status_code=401)
        return rec

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


challenge_store = WebAuthnChallengeStore()


def resolve_rp_id_and_origins(request: Request, settings: Settings) -> tuple[str, list[str]]:
    """Derive RP ID and allowed origins from public_origin / Host header while honoring Settings."""
    host_header = (request.headers.get("host") or "").strip().lower()
    if settings.deployment_mode == "remote" and settings.public_origin:
        rp_id = (urlparse(settings.public_origin).hostname or "localhost").lower()
    else:
        parsed_host = urlparse(f"http://{host_header}") if host_header else None
        rp_id = (parsed_host.hostname if parsed_host and parsed_host.hostname else "localhost").lower()

    origins: list[str] = list(settings.effective_allowed_origins)
    req_origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if req_origin and settings.is_allowed_origin(req_origin) and req_origin not in origins:
        origins.append(req_origin)

    if host_header and settings.is_allowed_host(host_header):
        trusted_proto = getattr(request.state, "trusted_proto", request.url.scheme or "http")
        candidate = f"{trusted_proto}://{host_header}"
        if candidate not in origins:
            origins.append(candidate)

    if not origins:
        origins.append(f"http://{rp_id}")
    return rp_id, origins


def _slot_to_dto(slot: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(slot["credential_id"]),
        "device_name": str(slot.get("device_name") or "Biometric Device"),
        "rp_id": str(slot.get("rp_id") or "localhost"),
        "mode": str(slot.get("mode") or "device_cookie"),
        "created_at": str(slot.get("created_at") or ""),
        "last_used_at": slot.get("last_used_at"),
    }


def list_user_passkeys(settings: Settings, user_id: str) -> list[dict[str, Any]]:
    if not is_vault_initialized(settings):
        return []
    envelope = KeyEnvelope.load(settings.key_envelope_path)
    return [_slot_to_dto(s) for s in envelope.list_passkey_slots(user_id)]


def create_registration_options(
    *,
    request: Request,
    settings: Settings,
    db: Session,
    ctx: ViewerContext,
) -> dict[str, Any]:
    user = db.scalar(select(User).where(User.id == ctx.user_id))
    if user is None:
        raise ApiError("UNAUTHORIZED", "User not found.", status_code=401)

    rp_id, origins = resolve_rp_id_and_origins(request, settings)
    envelope = KeyEnvelope.load(settings.key_envelope_path)
    existing_slots = envelope.list_passkey_slots(ctx.user_id)
    exclude_creds = [
        PublicKeyCredentialDescriptor(id=b64url_decode(str(s["credential_id"])))
        for s in existing_slots
        if s.get("credential_id")
    ]

    prf_salt_b64 = b64url_encode(secrets.token_bytes(32))
    challenge_id, challenge_bytes = challenge_store.issue(
        kind="register",
        user_id=ctx.user_id,
        rp_id=rp_id,
        expected_origins=origins,
        prf_salt_b64=prf_salt_b64,
    )

    opts = webauthn.generate_registration_options(
        rp_id=rp_id,
        rp_name=RP_DISPLAY_NAME,
        user_id=ctx.user_id.encode("utf-8"),
        user_name=user.email,
        user_display_name=user.display_name,
        challenge=challenge_bytes,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            user_verification=UserVerificationRequirement.REQUIRED,
            resident_key=ResidentKeyRequirement.PREFERRED,
        ),
        exclude_credentials=exclude_creds or None,
    )
    return {
        "challenge_id": challenge_id,
        "options": json.loads(webauthn.options_to_json(opts)),
        "prf_salt": prf_salt_b64,
    }


def verify_and_register_passkey(
    *,
    request: Request,
    settings: Settings,
    runtime: VaultRuntime,
    db: Session,
    ctx: ViewerContext,
    challenge_id: str,
    credential: dict[str, Any],
    device_name: str | None = None,
    prf_output: str | None = None,
) -> tuple[dict[str, Any], str | None]:
    if not runtime.is_unlocked or runtime.dek is None:
        raise ApiError("VAULT_LOCKED", "Vault must be unlocked to register biometrics.", status_code=401)

    rec = challenge_store.consume(challenge_id, expected_kind="register", expected_user_id=ctx.user_id)

    try:
        verified = webauthn.verify_registration_response(
            credential=credential,
            expected_challenge=rec.challenge_bytes,
            expected_rp_id=rec.rp_id,
            expected_origin=rec.expected_origins,
            require_user_presence=True,
            require_user_verification=True,
        )
    except Exception as exc:
        raise ApiError("UNAUTHORIZED", f"Biometric registration verification failed: {exc}", status_code=401)

    cred_id = b64url_encode(verified.credential_id)
    pub_key_b64 = b64url_encode(verified.credential_public_key)
    clean_name = (device_name or "").strip()[:120] or "Biometric Device"
    now_iso = utc_now_iso()

    updated_bio_cookie: str | None = None
    if prf_output and prf_output.strip():
        try:
            wrap_secret = b64url_decode(prf_output)
        except Exception:
            raise ApiError("VALIDATION_ERROR", "Invalid prf_output encoding.", status_code=422)
        if len(wrap_secret) < 16:
            raise ApiError("VALIDATION_ERROR", "Invalid prf_output length.", status_code=422)
        mode = "prf"
        prf_salt_b64 = rec.prf_salt_b64
    else:
        device_secret = secrets.token_bytes(32)
        wrap_secret = device_secret
        mode = "device_cookie"
        prf_salt_b64 = None
        existing_map = decode_bio_wrap_cookie(request.cookies.get(BIO_WRAP_COOKIE_NAME))
        existing_map[cred_id] = b64url_encode(device_secret)
        updated_bio_cookie = encode_bio_wrap_cookie(existing_map)

    envelope = KeyEnvelope.load(settings.key_envelope_path)
    cred_dto = envelope.add_passkey_slot(
        dek=runtime.dek,
        user_id=ctx.user_id,
        credential_id=cred_id,
        public_key_b64=pub_key_b64,
        sign_count=int(verified.sign_count),
        device_name=clean_name,
        rp_id=rec.rp_id,
        mode=mode,
        wrap_secret=wrap_secret,
        prf_salt_b64=prf_salt_b64,
        created_at=now_iso,
    )
    envelope.save(settings.key_envelope_path)

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="auth.webauthn_register",
            target_type="webauthn_credential",
            target_id=cred_id[:64],
            metadata_json=json.dumps({"device_name": clean_name, "rp_id": rec.rp_id, "mode": mode}),
        )
    )
    db.commit()
    return cred_dto, updated_bio_cookie


def revoke_user_passkey(
    *,
    settings: Settings,
    db: Session,
    ctx: ViewerContext,
    credential_id: str,
) -> dict[str, Any]:
    envelope = KeyEnvelope.load(settings.key_envelope_path)
    removed = envelope.remove_passkey_slot(credential_id, user_id=ctx.user_id)
    if not removed:
        raise ApiError("NOT_FOUND", "Biometric credential not found.", status_code=404)
    envelope.save(settings.key_envelope_path)

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="auth.webauthn_revoke",
            target_type="webauthn_credential",
            target_id=credential_id[:64],
            metadata_json="{}",
        )
    )
    db.commit()
    return {"deleted": True, "id": credential_id}


def create_login_options(
    *,
    request: Request,
    settings: Settings,
    user_id: str,
) -> dict[str, Any]:
    if not is_vault_initialized(settings):
        raise ApiError("NOT_FOUND", "Vault is not initialized yet.", status_code=404)

    rp_id, origins = resolve_rp_id_and_origins(request, settings)
    envelope = KeyEnvelope.load(settings.key_envelope_path)
    slots = envelope.list_passkey_slots(user_id, rp_id=rp_id)
    if not slots:
        slots = envelope.list_passkey_slots(user_id)
    if not slots:
        raise ApiError("NOT_FOUND", "No biometric passkeys registered for this user.", status_code=404)

    effective_rp_id = str(slots[0].get("rp_id") or rp_id)
    allow_creds = [
        PublicKeyCredentialDescriptor(id=b64url_decode(str(s["credential_id"])))
        for s in slots
        if s.get("credential_id")
    ]
    prf_salts = {
        str(s["credential_id"]): str(s["prf_salt"])
        for s in slots
        if s.get("mode") == "prf" and s.get("prf_salt") and s.get("credential_id")
    }

    challenge_id, challenge_bytes = challenge_store.issue(
        kind="login",
        user_id=user_id,
        rp_id=effective_rp_id,
        expected_origins=origins,
    )
    opts = webauthn.generate_authentication_options(
        rp_id=effective_rp_id,
        challenge=challenge_bytes,
        allow_credentials=allow_creds,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return {
        "challenge_id": challenge_id,
        "options": json.loads(webauthn.options_to_json(opts)),
        "prf_salts": prf_salts,
    }


def verify_and_unlock_with_passkey(
    *,
    request: Request,
    settings: Settings,
    runtime: VaultRuntime,
    challenge_id: str,
    user_id: str,
    credential: dict[str, Any],
    prf_output: str | None = None,
) -> tuple[User, Household, str]:
    if not is_vault_initialized(settings):
        raise ApiError("NOT_FOUND", "Vault is not initialized yet.", status_code=404)

    rec = challenge_store.consume(challenge_id, expected_kind="login", expected_user_id=user_id)

    cred_id = str(credential.get("id") or credential.get("rawId") or "").strip()
    if not cred_id:
        raise ApiError("UNAUTHORIZED", "Missing credential identifier.", status_code=401)

    envelope = KeyEnvelope.load(settings.key_envelope_path)
    slot = envelope.find_passkey_slot(cred_id, user_id=user_id)
    if slot is None:
        raise ApiError("UNAUTHORIZED", "Unrecognized biometric credential.", status_code=401)

    stored_sign_count = int(slot.get("sign_count") or 0)
    try:
        verified = webauthn.verify_authentication_response(
            credential=credential,
            expected_challenge=rec.challenge_bytes,
            expected_rp_id=str(slot.get("rp_id") or rec.rp_id),
            expected_origin=rec.expected_origins,
            credential_public_key=b64url_decode(str(slot["public_key"])),
            credential_current_sign_count=stored_sign_count,
            require_user_verification=True,
        )
    except Exception as exc:
        raise ApiError("UNAUTHORIZED", f"Biometric assertion verification failed: {exc}", status_code=401)

    new_sign_count = int(verified.new_sign_count)
    if stored_sign_count > 0 and new_sign_count <= stored_sign_count:
        raise ApiError("UNAUTHORIZED", "Biometric authenticator counter anomaly detected.", status_code=401)

    mode = str(slot.get("mode") or "device_cookie")
    if mode == "prf":
        if not prf_output or not prf_output.strip():
            raise ApiError("UNAUTHORIZED", "Missing hardware PRF output for passkey unlock.", status_code=401)
        try:
            wrap_secret = b64url_decode(prf_output)
        except Exception:
            raise ApiError("UNAUTHORIZED", "Invalid PRF output.", status_code=401)
    else:
        bio_map = decode_bio_wrap_cookie(request.cookies.get(BIO_WRAP_COOKIE_NAME))
        raw_secret = bio_map.get(cred_id)
        if not raw_secret:
            raise ApiError(
                "UNAUTHORIZED",
                "This browser is missing its local biometric device key. Unlock with your passphrase and re-enroll this device.",
                status_code=401,
            )
        try:
            wrap_secret = b64url_decode(raw_secret)
        except Exception:
            raise ApiError("UNAUTHORIZED", "Invalid biometric device cookie.", status_code=401)

    dek = envelope.unwrap_passkey_slot(cred_id, wrap_secret, user_id=user_id)
    if dek is None:
        raise ApiError("UNAUTHORIZED", "Unable to unwrap vault key with this biometric credential.", status_code=401)

    user, household, raw_session, _raw_csrf = unlock_vault_with_dek(
        settings=settings,
        runtime=runtime,
        user_id=user_id,
        dek=dek,
        audit_action="auth.webauthn_login",
        audit_metadata={"credential_id": cred_id[:64], "mode": mode, "rp_id": str(slot.get("rp_id") or rec.rp_id)},
    )

    envelope.update_passkey_usage(cred_id, sign_count=new_sign_count, last_used_at=utc_now_iso())
    envelope.save(settings.key_envelope_path)
    return user, household, raw_session
