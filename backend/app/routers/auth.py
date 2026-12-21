"""Vault & session authentication endpoints."""

from __future__ import annotations

import secrets

from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.config import Settings, get_app_settings
from app.db.models import AuthSession, Household, User
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.auth import SESSION_COOKIE_NAME, get_db, get_viewer_context
from app.security.crypto import KeyEnvelope, sha256_hex
from app.services.vault_service import init_vault, is_vault_initialized, lock_vault, unlock_vault
from app.services.webauthn_service import (
    BIO_WRAP_COOKIE_NAME,
    create_login_options,
    create_registration_options,
    list_user_passkeys,
    revoke_user_passkey,
    verify_and_register_passkey,
    verify_and_unlock_with_passkey,
)

router = APIRouter(prefix="/api/v1", tags=["auth"])


class VaultInitRequest(BaseModel):
    household_name: str = Field(min_length=1, max_length=120)
    display_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    passphrase: str = Field(min_length=10, max_length=256)
    default_filing_status: str = Field(default="mfj", max_length=16)
    default_tax_state: str = Field(default="CA", max_length=8)


class VaultUnlockRequest(BaseModel):
    user_id: str | None = None
    email: str | None = Field(default=None, min_length=3, max_length=255)
    passphrase: str = Field(min_length=1, max_length=256)


def _user_dto(u: User) -> dict:
    return {
        "id": u.id,
        "household_id": u.household_id,
        "email": u.email,
        "display_name": u.display_name,
        "role": u.role,
        "avatar_data_url": u.avatar_data_url,
        "avatar_color": u.avatar_color,
    }


def _household_dto(h: Household) -> dict:
    return {
        "id": h.id,
        "name": h.name,
        "base_currency": h.base_currency,
        "default_filing_status": h.default_filing_status,
        "default_tax_state": h.default_tax_state,
    }


def _set_session_cookie(response: Response, raw_session: str, settings: Settings, request: Request | None = None) -> None:
    trusted_proto = getattr(request.state, "trusted_proto", "http") if request is not None else "http"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_session,
        httponly=True,
        samesite="strict",
        secure=(settings.deployment_mode != "local" or trusted_proto == "https"),
        path="/",
        max_age=settings.session_ttl_seconds,
    )


@router.get("/auth/csrf")
def get_csrf_token(request: Request) -> dict:
    """Return a CSRF token bound to the current authenticated session (or a pre-auth token)."""
    runtime = request.app.state.vault_runtime
    raw_session = request.cookies.get(SESSION_COOKIE_NAME)
    if runtime.is_unlocked and runtime.session_factory is not None and raw_session:
        with runtime.session_factory() as db:
            auth_sess = db.scalar(
                select(AuthSession).where(
                    and_(AuthSession.token_hash == sha256_hex(raw_session), AuthSession.revoked_at.is_(None))
                )
            )
            if auth_sess is not None:
                raw_csrf = secrets.token_urlsafe(32)
                auth_sess.csrf_token_hash = sha256_hex(raw_csrf)
                db.commit()
                return {"csrf_token": raw_csrf}
    return {"csrf_token": secrets.token_urlsafe(32)}


@router.post("/vault/init", status_code=201)
def post_vault_init(
    payload: VaultInitRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> dict:
    client_ip = getattr(request.state, "trusted_client_ip", "127.0.0.1")
    limiter = request.app.state.rate_limiter
    retry_after = limiter.check_limited(client_ip, payload.email)
    if retry_after is not None:
        return Response(
            status_code=429,
            content='{"error":{"code":"RATE_LIMITED","message":"Too many attempts. Try again later."}}',
            media_type="application/json",
            headers={"Retry-After": str(retry_after)},
        )  # type: ignore[return-value]

    runtime = request.app.state.vault_runtime
    try:
        user, household, raw_session, _raw_csrf = init_vault(
            settings=settings,
            runtime=runtime,
            household_name=payload.household_name,
            display_name=payload.display_name,
            email=payload.email,
            passphrase=payload.passphrase,
            default_filing_status=payload.default_filing_status,
            default_tax_state=payload.default_tax_state,
        )
    except ApiError:
        limiter.record_failure(client_ip, payload.email)
        raise
    limiter.record_success(client_ip, payload.email)
    _set_session_cookie(response, raw_session, settings, request)
    return {"user": _user_dto(user), "household": _household_dto(household)}


@router.get("/vault/users")
def get_vault_users(settings: Settings = Depends(get_app_settings)) -> dict:
    """Return minimal non-sensitive member selector (id, display_name, role) for Vault Unlock."""
    if not is_vault_initialized(settings):
        return {"users": []}
    envelope = KeyEnvelope.load(settings.key_envelope_path)
    return {"users": envelope.list_user_selectors()}


@router.post("/vault/unlock")
def post_vault_unlock(
    payload: VaultUnlockRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> dict:
    client_ip = getattr(request.state, "trusted_client_ip", "127.0.0.1")
    identifier = payload.user_id or payload.email or "unknown"
    limiter = request.app.state.rate_limiter
    retry_after = limiter.check_limited(client_ip, identifier)
    if retry_after is not None:
        return Response(
            status_code=429,
            content='{"error":{"code":"RATE_LIMITED","message":"Too many failed unlock attempts. Try again later."}}',
            media_type="application/json",
            headers={"Retry-After": str(retry_after)},
        )  # type: ignore[return-value]

    runtime = request.app.state.vault_runtime
    try:
        user, household, raw_session, _raw_csrf = unlock_vault(
            settings=settings,
            runtime=runtime,
            email=payload.email,
            user_id=payload.user_id,
            passphrase=payload.passphrase,
        )
    except ApiError:
        limiter.record_failure(client_ip, identifier)
        raise
    limiter.record_success(client_ip, identifier)
    _set_session_cookie(response, raw_session, settings, request)
    return {
        "user": _user_dto(user),
        "household": _household_dto(household),
        "idle_timeout_seconds": settings.idle_timeout_seconds,
    }


@router.post("/vault/lock")
async def post_vault_lock(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> dict:
    runtime = request.app.state.vault_runtime
    if not runtime.is_unlocked or runtime.session_factory is None:
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return {"locked": True}

    with runtime.session_factory() as db:
        try:
            ctx = get_viewer_context(request=request, db=db, settings=settings)
        except ApiError as exc:
            if exc.status_code == 401:
                response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
                return {"locked": True}
            raise
        lock_vault(db, runtime, ctx.user_id, ctx.household_id, ctx.session_id)

    request.app.state.import_store.clear()
    await request.app.state.sse_broker.close_all()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"locked": True}


@router.get("/auth/me")
def get_auth_me(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    user = db.scalar(select(User).where(User.id == ctx.user_id))
    household = db.scalar(select(Household).where(Household.id == ctx.household_id))
    if user is None or household is None:
        raise ApiError("UNAUTHORIZED", "Session user not found.", status_code=401)
    return {"user": _user_dto(user), "household": _household_dto(household)}


class WebAuthnRegisterOptionsRequest(BaseModel):
    device_name: str | None = Field(default=None, max_length=120)


class WebAuthnRegisterVerifyRequest(BaseModel):
    challenge_id: str = Field(min_length=1, max_length=128)
    device_name: str | None = Field(default=None, max_length=120)
    credential: dict[str, Any]
    prf_output: str | None = Field(default=None, max_length=256)


class WebAuthnLoginOptionsRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)


class WebAuthnLoginVerifyRequest(BaseModel):
    challenge_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(min_length=1, max_length=64)
    credential: dict[str, Any]
    prf_output: str | None = Field(default=None, max_length=256)


def _set_bio_wrap_cookie(response: Response, value: str, settings: Settings, request: Request | None = None) -> None:
    trusted_proto = getattr(request.state, "trusted_proto", "http") if request is not None else "http"
    response.set_cookie(
        key=BIO_WRAP_COOKIE_NAME,
        value=value,
        httponly=True,
        samesite="strict",
        secure=(settings.deployment_mode != "local" or trusted_proto == "https"),
        path="/",
        max_age=365 * 86400,
    )


@router.get("/auth/webauthn/credentials")
def get_webauthn_credentials(
    ctx: ViewerContext = Depends(get_viewer_context),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return {"credentials": list_user_passkeys(settings, ctx.user_id)}


@router.post("/auth/webauthn/register/options")
def post_webauthn_register_options(
    payload: WebAuthnRegisterOptionsRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    _ = payload.device_name
    return create_registration_options(request=request, settings=settings, db=db, ctx=ctx)


@router.post("/auth/webauthn/register/verify", status_code=201)
def post_webauthn_register_verify(
    payload: WebAuthnRegisterVerifyRequest,
    request: Request,
    response: Response,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    runtime = request.app.state.vault_runtime
    cred_dto, bio_cookie_val = verify_and_register_passkey(
        request=request,
        settings=settings,
        runtime=runtime,
        db=db,
        ctx=ctx,
        challenge_id=payload.challenge_id,
        credential=payload.credential,
        device_name=payload.device_name,
        prf_output=payload.prf_output,
    )
    if bio_cookie_val is not None:
        _set_bio_wrap_cookie(response, bio_cookie_val, settings, request)
    return {"credential": cred_dto}


@router.delete("/auth/webauthn/credentials/{credential_id}")
def delete_webauthn_credential(
    credential_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return revoke_user_passkey(settings=settings, db=db, ctx=ctx, credential_id=credential_id)


@router.post("/auth/webauthn/login/options")
def post_webauthn_login_options(
    payload: WebAuthnLoginOptionsRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> dict:
    client_ip = getattr(request.state, "trusted_client_ip", "127.0.0.1")
    limiter = request.app.state.rate_limiter
    retry_after = limiter.check_limited(client_ip, payload.user_id)
    if retry_after is not None:
        return Response(
            status_code=429,
            content='{"error":{"code":"RATE_LIMITED","message":"Too many unlock attempts. Try again later."}}',
            media_type="application/json",
            headers={"Retry-After": str(retry_after)},
        )  # type: ignore[return-value]
    return create_login_options(request=request, settings=settings, user_id=payload.user_id)


@router.post("/auth/webauthn/login/verify")
def post_webauthn_login_verify(
    payload: WebAuthnLoginVerifyRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> dict:
    client_ip = getattr(request.state, "trusted_client_ip", "127.0.0.1")
    limiter = request.app.state.rate_limiter
    retry_after = limiter.check_limited(client_ip, payload.user_id)
    if retry_after is not None:
        return Response(
            status_code=429,
            content='{"error":{"code":"RATE_LIMITED","message":"Too many failed unlock attempts. Try again later."}}',
            media_type="application/json",
            headers={"Retry-After": str(retry_after)},
        )  # type: ignore[return-value]

    runtime = request.app.state.vault_runtime
    try:
        user, household, raw_session = verify_and_unlock_with_passkey(
            request=request,
            settings=settings,
            runtime=runtime,
            challenge_id=payload.challenge_id,
            user_id=payload.user_id,
            credential=payload.credential,
            prf_output=payload.prf_output,
        )
    except ApiError:
        limiter.record_failure(client_ip, payload.user_id)
        raise

    limiter.record_success(client_ip, payload.user_id)
    _set_session_cookie(response, raw_session, settings, request)
    return {
        "user": _user_dto(user),
        "household": _household_dto(household),
        "idle_timeout_seconds": settings.idle_timeout_seconds,
    }
