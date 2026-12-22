"""Core household, auth, audit, connection, account, and snapshot ORM models."""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base, new_uuid, utc_now_iso


class Household(Base):
    __tablename__ = "households"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    default_filing_status: Mapped[str] = mapped_column(String(16), nullable=False, default="mfj")
    default_tax_state: Mapped[str] = mapped_column(String(8), nullable=False, default="CA")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="owner")
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    avatar_data_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_color: Mapped[str | None] = mapped_column(String(32), nullable=True)
    employment_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    employer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    annual_compensation_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    target_retirement_age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    disabled_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class AuthSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    last_active_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    expires_at: Mapped[str] = mapped_column(String(40), nullable=False)
    revoked_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class InstitutionConnection(Base):
    __tablename__ = "institution_connections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    institution_id: Mapped[str] = mapped_column(String(64), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    external_item_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    encrypted_credentials_blob: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="healthy")
    status_message: Mapped[str] = mapped_column(Text, nullable=False, default="Connected")
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_synced_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    consent_expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    logo_data_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    connection_id: Mapped[str] = mapped_column(ForeignKey("institution_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    trigger: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    started_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    accounts_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    txns_added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quarantined_txns: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[str | None] = mapped_column(ForeignKey("institution_connections.id", ondelete="SET NULL"), nullable=True, index=True)
    external_account_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    institution_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    custom_institution_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    logo_data_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    mask_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    account_class: Mapped[str] = mapped_column(String(32), nullable=False)
    account_subtype: Mapped[str] = mapped_column(String(32), nullable=False)
    is_liability: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ownership_scope: Mapped[str] = mapped_column(String(16), nullable=False, default="individual")
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="household")
    merged_into_account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    is_suppressed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    current_balance_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sync_health: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    last_synced_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    earliest_trusted_sync_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    proxy_symbol: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class AccountOwner(Base):
    __tablename__ = "account_owners"

    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    split_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=10000)


class BalanceSnapshot(Base):
    __tablename__ = "balance_snapshots"
    __table_args__ = (
        UniqueConstraint("account_id", "snapshot_date", name="uq_account_snapshot_date"),
        Index("ix_bsnap_account_date", "account_id", "snapshot_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    balance_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class PlaidConfigRecord(Base):
    __tablename__ = "plaid_configs"
    __table_args__ = (UniqueConstraint("household_id", "owner_user_id", name="uq_plaid_config_owner"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    env: Mapped[str] = mapped_column(String(24), nullable=False, default="sandbox")
    client_id_masked: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    encrypted_secret_blob: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
