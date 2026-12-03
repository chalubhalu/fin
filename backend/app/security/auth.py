"""Session, cookie, CSRF, and idle-timeout authentication dependencies (SEC-05, SEC-06)."""

from __future__ import annotations

from datetime import datetime, timedelta, UTC
from collections.abc import Iterator

from fastapi import Depends, Request
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.config import Settings, get_app_settings
from app.db.engine import VaultRuntime
from app.db.models import AuthSession, User
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.crypto import constant_time_equals, sha256_hex

SESSION_COOKIE_NAME = "fin_session"


def get_vault_runtime(request: Request) -> VaultRuntime:
    return request.app.state.vault_runtime


def get_db(request: Request) -> Iterator[Session]:
    """Yield a SQLCipher DB session if vault is unlocked, else raise 401 VAULT_LOCKED."""
    runtime: VaultRuntime = request.app.state.vault_runtime
    if not runtime.is_unlocked or runtime.session_factory is None:
        raise ApiError("VAULT_LOCKED", "Vault is locked. Unlock vault to continue.", status_code=401)
    db = runtime.session_factory()
    try:
        yield db
    finally:
        db.close()


def get_viewer_context(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ViewerContext:
    """Authenticate fin_session cookie, enforce idle/TTL expiry, and return ViewerContext."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        raise ApiError("UNAUTHORIZED", "Authentication required.", status_code=401)

    token_hash = sha256_hex(raw_token)
    auth_sess = db.scalar(
        select(AuthSession).where(
            and_(AuthSession.token_hash == token_hash, AuthSession.revoked_at.is_(None))
        )
    )
    if auth_sess is None:
        raise ApiError("UNAUTHORIZED", "Invalid or revoked session.", status_code=401)

    now = datetime.now(UTC)
    expires_at = datetime.fromisoformat(auth_sess.expires_at)
    last_active = datetime.fromisoformat(auth_sess.last_active_at)

    if now >= expires_at or (now - last_active) > timedelta(seconds=settings.idle_timeout_seconds):
        auth_sess.revoked_at = now.isoformat()
        db.commit()
        raise ApiError("UNAUTHORIZED", "Session expired due to inactivity.", status_code=401)

    # Enforce CSRF token on mutating requests (SEC-05)
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        csrf_header = request.headers.get("X-CSRF-Token", "")
        if not csrf_header or not constant_time_equals(sha256_hex(csrf_header), auth_sess.csrf_token_hash):
            raise ApiError("FORBIDDEN", "Invalid or missing CSRF token.", status_code=403)

    user = db.scalar(select(User).where(and_(User.id == auth_sess.user_id, User.disabled_at.is_(None))))
    if user is None:
        raise ApiError("UNAUTHORIZED", "User account unavailable.", status_code=401)

    refresh_interval_s = min(60, max(1, settings.idle_timeout_seconds // 2))
    if (now - last_active) >= timedelta(seconds=refresh_interval_s):
        auth_sess.last_active_at = now.isoformat()
        db.commit()

    return ViewerContext(user_id=user.id, household_id=user.household_id, session_id=auth_sess.id)
