"""Vault lifecycle service: initialize, unlock, lock, and default category seeding."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, UTC
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, ensure_secure_data_dir
from app.db.engine import VaultRuntime, create_sqlcipher_engine, enforce_db_file_permissions
from app.db.migrate import ensure_schema
from app.db.models import AuditLog, AuthSession, Base, Category, Household, User, new_uuid
from app.errors import ApiError
from app.security.crypto import KeyEnvelope, hash_passphrase, sha256_hex, verify_passphrase

DEFAULT_CATEGORIES: list[tuple[str, str, str]] = [
    ("Salary & Income", "income", "#16a34a"),
    ("Interest & Dividends", "income", "#0d9488"),
    ("Groceries", "expense", "#2563eb"),
    ("Dining & Coffee", "expense", "#f97316"),
    ("Housing & Utilities", "expense", "#7c3aed"),
    ("Transportation", "expense", "#0284c7"),
    ("Healthcare & HSA", "expense", "#dc2626"),
    ("Education & 529", "expense", "#059669"),
    ("Shopping", "expense", "#db2777"),
    ("Subscriptions", "expense", "#4f46e5"),
    ("Travel", "expense", "#0891b2"),
    ("Uncategorized", "expense", "#64748b"),
    ("Internal Transfer", "transfer", "#94a3b8"),
]


def is_vault_initialized(settings: Settings) -> bool:
    return settings.db_path.exists() and settings.key_envelope_path.exists()


def _seed_default_categories(db: Session, household_id: str) -> None:
    existing = db.scalar(select(Category.id).where(Category.household_id == household_id))
    if existing is not None:
        return
    for name, group_type, color in DEFAULT_CATEGORIES:
        db.add(Category(household_id=household_id, name=name, group_type=group_type, color=color, is_system=True))


def _create_session(db: Session, user_id: str, settings: Settings) -> tuple[str, str]:
    raw_session = secrets.token_urlsafe(32)
    raw_csrf = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    expires = now + timedelta(seconds=settings.session_ttl_seconds)
    db.add(
        AuthSession(
            user_id=user_id,
            token_hash=sha256_hex(raw_session),
            csrf_token_hash=sha256_hex(raw_csrf),
            created_at=now.isoformat(),
            last_active_at=now.isoformat(),
            expires_at=expires.isoformat(),
        )
    )
    return raw_session, raw_csrf


def init_vault(
    *,
    settings: Settings,
    runtime: VaultRuntime,
    household_name: str,
    display_name: str,
    email: str,
    passphrase: str,
    default_filing_status: str = "mfj",
    default_tax_state: str = "CA",
) -> tuple[User, Household, str, str]:
    """Initialize encrypted SQLCipher DB, multi-slot vault.key.json, household, and initial user."""
    if is_vault_initialized(settings):
        raise ApiError("FORBIDDEN", "Vault is already initialized.", status_code=409)
    if len(passphrase) < 10:
        raise ApiError("VALIDATION_ERROR", "Passphrase must be at least 10 characters.", status_code=422)

    from app.services.tax_tables import VALID_FILING_STATUSES, US_STATE_TAX_RULES

    filing_status_clean = (default_filing_status or "mfj").strip().lower()
    if filing_status_clean not in VALID_FILING_STATUSES:
        raise ApiError("VALIDATION_ERROR", f"Unsupported filing status: {default_filing_status}", status_code=422)
    tax_state_clean = (default_tax_state or "CA").strip().upper()
    if tax_state_clean not in US_STATE_TAX_RULES:
        raise ApiError("VALIDATION_ERROR", f"Unsupported tax state: {default_tax_state}", status_code=422)

    ensure_secure_data_dir(settings.data_dir)
    user_id = new_uuid()
    household_id = new_uuid()

    envelope, dek, _recovery_secret = KeyEnvelope.create_with_primary_slot(
        user_id=user_id,
        passphrase=passphrase,
        display_name=display_name.strip(),
        role="owner",
    )
    envelope.save(settings.key_envelope_path)

    engine = create_sqlcipher_engine(settings.db_path, dek)
    Base.metadata.create_all(engine)
    ensure_schema(engine)
    enforce_db_file_permissions(settings.db_path)

    runtime.set_unlocked(engine, dek)
    assert runtime.session_factory is not None
    with runtime.session_factory() as db:
        household = Household(
            id=household_id,
            name=household_name.strip(),
            base_currency="USD",
            default_filing_status=filing_status_clean,
            default_tax_state=tax_state_clean,
        )
        user = User(
            id=user_id,
            household_id=household_id,
            email=email.strip().lower(),
            display_name=display_name.strip(),
            password_hash=hash_passphrase(passphrase),
            role="owner",
        )
        db.add(household)
        db.add(user)
        db.flush()
        _seed_default_categories(db, household_id)
        raw_session, raw_csrf = _create_session(db, user_id, settings)
        db.add(
            AuditLog(
                household_id=household_id,
                actor_user_id=user_id,
                action="vault.init",
                target_type="vault",
                target_id=household_id,
                metadata_json="{}",
            )
        )
        db.commit()
        db.refresh(user)
        db.refresh(household)

    return user, household, raw_session, raw_csrf


def unlock_vault(
    *,
    settings: Settings,
    runtime: VaultRuntime,
    passphrase: str,
    email: str | None = None,
    user_id: str | None = None,
) -> tuple[User, Household, str, str]:
    """Unlock SQLCipher vault using a specific user's Argon2id key slot and verify passphrase."""
    if not is_vault_initialized(settings):
        raise ApiError("NOT_FOUND", "Vault is not initialized yet.", status_code=404)
    if not user_id and not email:
        raise ApiError("VALIDATION_ERROR", "Either user_id or email is required.", status_code=422)

    envelope = KeyEnvelope.load(settings.key_envelope_path)
    normalized_email = email.strip().lower() if email else None

    unwrapped_dek: bytes | None = None
    matched_uid: str | None = None
    if user_id:
        candidate = envelope.unlock_for_user(user_id, passphrase)
        if candidate is not None:
            unwrapped_dek = candidate
            matched_uid = user_id
    else:
        for slot in envelope.slots:
            if slot.get("type") != "user":
                continue
            uid = str(slot.get("slot_id", "")).removeprefix("user:")
            candidate = envelope.unlock_for_user(uid, passphrase)
            if candidate is not None:
                unwrapped_dek = candidate
                matched_uid = uid
                break

    if unwrapped_dek is None or matched_uid is None:
        raise ApiError("UNAUTHORIZED", "Invalid credentials.", status_code=401)

    try:
        engine = create_sqlcipher_engine(settings.db_path, unwrapped_dek)
    except Exception:
        raise ApiError("UNAUTHORIZED", "Invalid credentials.", status_code=401)

    enforce_db_file_permissions(settings.db_path)
    try:
        ensure_schema(engine)
    except Exception:
        raise ApiError("UNAUTHORIZED", "Invalid credentials.", status_code=401)
    runtime.set_unlocked(engine, unwrapped_dek)
    assert runtime.session_factory is not None

    with runtime.session_factory() as db:
        if user_id:
            user = db.scalar(select(User).where(User.id == user_id))
        else:
            user = db.scalar(select(User).where(User.email == normalized_email))
        if (
            user is None
            or user.id != matched_uid
            or user.disabled_at is not None
            or not verify_passphrase(user.password_hash, passphrase)
        ):
            runtime.close()
            raise ApiError("UNAUTHORIZED", "Invalid credentials.", status_code=401)
        household = db.scalar(select(Household).where(Household.id == user.household_id))
        if household is None:
            runtime.close()
            raise ApiError("NOT_FOUND", "Household not found.", status_code=404)

        raw_session, raw_csrf = _create_session(db, user.id, settings)
        # Sync all household users' display_name/role/avatar_color into vault.key.json (fixes pre-v0.4 "Member")
        all_users = list(
            db.scalars(select(User).where(User.household_id == household.id, User.disabled_at.is_(None)))
        )
        envelope_changed = False
        for u in all_users:
            if envelope.sync_user_metadata(u.id, u.display_name, u.role, u.avatar_color):
                envelope_changed = True
        if envelope_changed:
            envelope.save(settings.key_envelope_path)

        db.add(
            AuditLog(
                household_id=household.id,
                actor_user_id=user.id,
                action="vault.unlock",
                target_type="vault",
                target_id=household.id,
                metadata_json="{}",
            )
        )
        db.commit()
        db.refresh(user)
        db.refresh(household)

    return user, household, raw_session, raw_csrf


def unlock_vault_with_dek(
    *,
    settings: Settings,
    runtime: VaultRuntime,
    user_id: str,
    dek: bytes,
    audit_action: str = "auth.webauthn_login",
    audit_metadata: dict[str, Any] | None = None,
) -> tuple[User, Household, str, str]:
    """Unlock SQLCipher vault using an already-unwrapped DEK (e.g., verified WebAuthn passkey)."""
    if not is_vault_initialized(settings):
        raise ApiError("NOT_FOUND", "Vault is not initialized yet.", status_code=404)

    try:
        engine = create_sqlcipher_engine(settings.db_path, dek)
    except Exception:
        raise ApiError("UNAUTHORIZED", "Invalid credentials.", status_code=401)

    enforce_db_file_permissions(settings.db_path)
    try:
        ensure_schema(engine)
    except Exception:
        raise ApiError("UNAUTHORIZED", "Invalid credentials.", status_code=401)

    runtime.set_unlocked(engine, dek)
    assert runtime.session_factory is not None

    with runtime.session_factory() as db:
        user = db.scalar(select(User).where(User.id == user_id))
        if user is None or user.disabled_at is not None:
            runtime.close()
            raise ApiError("UNAUTHORIZED", "Invalid credentials.", status_code=401)
        household = db.scalar(select(Household).where(Household.id == user.household_id))
        if household is None:
            runtime.close()
            raise ApiError("NOT_FOUND", "Household not found.", status_code=404)

        raw_session, raw_csrf = _create_session(db, user.id, settings)
        db.add(
            AuditLog(
                household_id=household.id,
                actor_user_id=user.id,
                action=audit_action,
                target_type="vault",
                target_id=household.id,
                metadata_json=json.dumps(audit_metadata or {}),
            )
        )
        db.commit()
        db.refresh(user)
        db.refresh(household)

    return user, household, raw_session, raw_csrf


def enroll_household_member(
    *,
    db: Session,
    settings: Settings,
    dek: bytes,
    household_id: str,
    actor_user_id: str,
    display_name: str,
    email: str,
    passphrase: str,
    role: str = "partner",
) -> User:
    """Create a new household partner with their own Argon2id DEK slot in vault.key.json (SEC-23)."""
    if len(passphrase) < 10:
        raise ApiError("VALIDATION_ERROR", "Passphrase must be at least 10 characters.", status_code=422)
    normalized_email = email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise ApiError("VALIDATION_ERROR", "A user with that email already exists.", status_code=422)

    new_user = User(
        id=new_uuid(),
        household_id=household_id,
        email=normalized_email,
        display_name=display_name.strip(),
        password_hash=hash_passphrase(passphrase),
        role=role,
    )
    db.add(new_user)
    db.flush()

    envelope = KeyEnvelope.load(settings.key_envelope_path)
    envelope.add_user_slot(
        dek=dek,
        user_id=new_user.id,
        passphrase=passphrase,
        display_name=new_user.display_name,
        role=role,
    )
    envelope.save(settings.key_envelope_path)

    db.add(
        AuditLog(
            household_id=household_id,
            actor_user_id=actor_user_id,
            action="household.member_add",
            target_type="user",
            target_id=new_user.id,
            metadata_json=f'{{"role":"{role}"}}',
        )
    )
    db.commit()
    db.refresh(new_user)
    return new_user


def lock_vault(db: Session, runtime: VaultRuntime, user_id: str, household_id: str, session_id: str) -> None:
    """Revoke current session, write audit log, and dispose SQLCipher engine."""
    now_iso = datetime.now(UTC).isoformat()
    sess = db.scalar(select(AuthSession).where(AuthSession.id == session_id))
    if sess is not None:
        sess.revoked_at = now_iso
    db.add(
        AuditLog(
            household_id=household_id,
            actor_user_id=user_id,
            action="vault.lock",
            target_type="vault",
            target_id=household_id,
            metadata_json="{}",
        )
    )
    db.commit()
    runtime.close()
