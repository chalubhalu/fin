"""Vault & session authentication endpoints."""

from __future__ import annotations

import secrets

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
