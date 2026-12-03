"""SQLAlchemy 2.0 ORM models for Fin v0.1 (ADR-001 & ADR-003)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, UTC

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
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_uuid() -> str:
    """Generate a non-guessable UUID string (UUIDv4/v7 compatible)."""
    return str(uuid.uuid4())


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass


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


class Security(Base):
    __tablename__ = "securities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False, default="us_equity")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")


class SecurityQuote(Base):
    __tablename__ = "security_quotes"

    security_id: Mapped[str] = mapped_column(ForeignKey("securities.id", ondelete="CASCADE"), primary_key=True)
    price_decimal: Mapped[str] = mapped_column(Text, nullable=False)
    previous_close_decimal: Mapped[str | None] = mapped_column(Text, nullable=True)
    as_of: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="yfinance")
    is_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Holding(Base):
    __tablename__ = "holdings"
    __table_args__ = (
        UniqueConstraint("account_id", "security_id", name="uq_account_security_holding"),
        Index("ix_holding_account_sec", "account_id", "security_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    security_id: Mapped[str] = mapped_column(ForeignKey("securities.id", ondelete="CASCADE"), nullable=False)
    quantity_decimal: Mapped[str] = mapped_column(Text, nullable=False)
    unit_price_decimal: Mapped[str] = mapped_column(Text, nullable=False)
    market_value_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cost_basis_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cost_basis_method: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    as_of: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    quote_as_of: Mapped[str | None] = mapped_column(String(40), nullable=True)
    price_is_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quote_source: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    group_type: Mapped[str] = mapped_column(String(20), nullable=False)  # income | expense | transfer
    color: Mapped[str] = mapped_column(String(20), nullable=False, default="#64748b")
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    preset_id: Mapped[str] = mapped_column(String(40), nullable=False)
    inserted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_tx_account_date", "account_id", "posted_date"),
        Index("ix_tx_account_posted_status", "account_id", "posted_date", "status"),
        Index("ix_tx_parent_id", "parent_transaction_id"),
        UniqueConstraint("account_id", "external_tx_id", name="uq_tx_account_external_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    external_tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    posted_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="posted")
    merchant_raw: Mapped[str] = mapped_column(String(255), nullable=False)
    merchant_normalized: Mapped[str] = mapped_column(String(255), nullable=False)
    description_raw: Mapped[str] = mapped_column(Text, nullable=False)
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    is_internal_transfer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    transfer_pair_tx_id: Mapped[str | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True)
    is_excluded_from_cashflow: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_quarantined: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    parent_transaction_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default=text("'[]'"))
    receipt_document_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    import_batch_id: Mapped[str | None] = mapped_column(ForeignKey("import_batches.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class FlexBudgetPlan(Base):
    __tablename__ = "flex_budget_plans"
    __table_args__ = (UniqueConstraint("household_id", "month", name="uq_flex_budget_household_month"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    expected_income_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    fixed_target_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    non_monthly_target_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    flexible_target_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class CategoryBudgetConfig(Base):
    __tablename__ = "category_budget_configs"
    __table_args__ = (UniqueConstraint("household_id", "month", "category_id", name="uq_cat_budget_month"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    category_id: Mapped[str] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), nullable=False)
    bucket: Mapped[str] = mapped_column(String(20), nullable=False)  # fixed | non_monthly | flexible
    target_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class CategorizationRule(Base):
    __tablename__ = "categorization_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    match_field: Mapped[str] = mapped_column(String(24), nullable=False)  # merchant | description | any
    match_operator: Mapped[str] = mapped_column(String(24), nullable=False)  # contains | equals | prefix | regex
    match_value: Mapped[str] = mapped_column(String(256), nullable=False)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=True)
    match_field_2: Mapped[str | None] = mapped_column(String(24), nullable=True)
    match_operator_2: Mapped[str | None] = mapped_column(String(24), nullable=True)
    match_value_2: Mapped[str | None] = mapped_column(String(256), nullable=True)
    match_combinator: Mapped[str] = mapped_column(String(8), nullable=False, default="AND")
    amount_direction: Mapped[str | None] = mapped_column(String(16), nullable=True)
    assign_category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    assign_merchant_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mark_as_transfer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stop_processing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("1"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class HouseholdDependent(Base):
    __tablename__ = "household_dependents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    birth_year: Mapped[int] = mapped_column(Integer, nullable=False)
    relationship: Mapped[str] = mapped_column(String(32), nullable=False, default="child")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class TaxProfile(Base):
    __tablename__ = "tax_profiles"
    __table_args__ = (UniqueConstraint("household_id", "tax_year", name="uq_tax_profile_household_year"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    tax_year: Mapped[int] = mapped_column(Integer, nullable=False, default=2026)
    filing_status: Mapped[str] = mapped_column(String(16), nullable=False, default="mfj")
    state: Mapped[str] = mapped_column(String(8), nullable=False, default="CA")
    dependents_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    other_income_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    itemized_deductions_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    prior_year_fed_tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    prior_year_ca_tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    quarterly_payments_made_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class PaystubSnapshot(Base):
    __tablename__ = "paystub_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    partner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    tax_year: Mapped[int] = mapped_column(Integer, nullable=False, default=2026)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    employer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    pay_date: Mapped[date] = mapped_column(Date, nullable=False)
    ytd_gross_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_fed_withheld_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_ca_withheld_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_pretax_401k_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_pretax_hsa_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_529_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    pay_periods_per_year: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    periods_elapsed: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_full_year_summary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    total_hours_decimal: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ytd_regular_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_bonus_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_rsu_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_hsa_er_seed_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_imputed_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_employer_401k_match_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    source_document_id: Mapped[str | None] = mapped_column(
        ForeignKey("vault_documents.id", ondelete="SET NULL"), nullable=True
    )
    source_document_title: Mapped[str | None] = mapped_column(String(240), nullable=True)
    ytd_aftertax_401k_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_pretax_health_fsa_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_rsu_offset_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_medicare_withheld_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_ss_withheld_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ytd_ca_vpdi_withheld_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    breakdown_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class PortfolioStatement(Base):
    __tablename__ = "portfolio_statements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    beginning_value_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ending_value_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    net_contributions_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    dividends_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    organic_growth_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    growth_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class ProjectionSettings(Base):
    __tablename__ = "projection_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, unique=True)
    inflation_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    horizon_years: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    use_cashflow_savings: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    cashflow_scenario: Mapped[str] = mapped_column(String(16), nullable=False, default="typical")
    use_unified_return: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    unified_return_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=700)
    wealth_start_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    starting_net_worth_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class AccountLiabilityDetail(Base):
    __tablename__ = "account_liability_details"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, unique=True)
    liability_type: Mapped[str] = mapped_column(String(24), nullable=False, default="other")
    apr_bps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    minimum_payment_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_statement_balance_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    next_payment_due_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    last_payment_amount_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    is_overdue: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    origination_principal_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ytd_interest_paid_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ytd_principal_paid_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    maturity_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class PlaidRecurringStream(Base):
    __tablename__ = "plaid_recurring_streams"
    __table_args__ = (UniqueConstraint("household_id", "plaid_stream_id", name="uq_plaid_recurring_stream"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    plaid_stream_id: Mapped[str] = mapped_column(String(128), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    merchant_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    description: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    category_name: Mapped[str] = mapped_column(String(80), nullable=False, default="Uncategorized")
    frequency: Mapped[str] = mapped_column(String(32), nullable=False, default="MONTHLY")
    average_amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    predicted_next_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="MATURE")
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class AccountProjectionAssumption(Base):
    __tablename__ = "projection_assumptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, unique=True)
    expected_annual_return_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=700)
    monthly_contribution_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class ProjectionMilestone(Base):
    __tablename__ = "projection_milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    target_year: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="custom")
    target_amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    impact_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    linked_person_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class AdvisorDismissal(Base):
    __tablename__ = "advisor_dismissals"
    __table_args__ = (UniqueConstraint("household_id", "user_id", "rec_id", name="uq_advisor_dismissal"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    rec_id: Mapped[str] = mapped_column(String(120), nullable=False)
    dismissed_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class InboxConfig(Base):
    __tablename__ = "inbox_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    watch_dir: Mapped[str] = mapped_column(String(512), nullable=False, default="~/FinInbox")
    last_scanned_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class InboxItem(Base):
    __tablename__ = "inbox_items"
    __table_args__ = (UniqueConstraint("household_id", "file_sha256", name="uq_inbox_household_sha256"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    statement_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="bank")
    detected_institution: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extracted_tx_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extracted_holding_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ending_balance_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    preview_token: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    preview_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    scanned_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class CashflowModelRecord(Base):
    __tablename__ = "cashflow_models"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, unique=True)
    income_streams_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    fixed_expenses_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    everyday_expenses_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    sporadic_buckets_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    investment_allocations_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class HouseholdWealthSnapshot(Base):
    __tablename__ = "household_wealth_snapshots"
    __table_args__ = (UniqueConstraint("household_id", "snapshot_date", name="uq_household_wealth_snapshot_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    assets_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    liabilities_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    net_worth_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str | None] = mapped_column(String(240), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class VaultDocument(Base):
    __tablename__ = "vault_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    series_key: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    document_date: Mapped[str] = mapped_column(String(16), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_ext: Mapped[str] = mapped_column(String(16), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="household")
    structured_summary_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_text_char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class DocumentNote(Base):
    __tablename__ = "document_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("vault_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    author_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    note_text: Mapped[str] = mapped_column(Text, nullable=False)
    directive_tag: Mapped[str] = mapped_column(String(32), nullable=False, default="general")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("vault_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    note_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="document_text")
    section_label: Mapped[str] = mapped_column(String(120), nullable=False, default="Document")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    term_freq_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CalendarEventRecord(Base):
    __tablename__ = "calendar_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    event_date: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="custom")
    amount_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="household")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class AnnualGoalRecord(Base):
    __tablename__ = "annual_goals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="custom")
    target_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    contributed_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="household")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class InsurancePolicyRecord(Base):
    __tablename__ = "insurance_policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_type: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    coverage_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    annual_premium_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    renewal_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="household")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class EstateChecklistRecord(Base):
    __tablename__ = "estate_checklist_items"
    __table_args__ = (UniqueConstraint("household_id", "item_key", name="uq_estate_checklist_item"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    item_key: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="missing")
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class StrategyStatusRecord(Base):
    __tablename__ = "strategy_statuses"
    __table_args__ = (UniqueConstraint("household_id", "user_id", "strategy_id", name="uq_strategy_status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="recommended")
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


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


class CreditScoreRecord(Base):
    __tablename__ = "credit_scores"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    bureau: Mapped[str] = mapped_column(String(24), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    score_model: Mapped[str] = mapped_column(String(64), nullable=False, default="FICO Score 8")
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    utilization_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    on_time_payment_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=10000)
    derogatory_marks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hard_inquiries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class CreditReportAccount(Base):
    __tablename__ = "credit_report_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    bureau: Mapped[str] = mapped_column(String(24), nullable=False)
    creditor_name: Mapped[str] = mapped_column(String(160), nullable=False)
    account_type: Mapped[str] = mapped_column(String(32), nullable=False)
    last4: Mapped[str | None] = mapped_column(String(8), nullable=True)
    reported_balance_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    credit_limit_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    opened_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    linked_account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    dismissed_as_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class ChecklistTaskState(Base):
    __tablename__ = "checklist_task_states"
    __table_args__ = (UniqueConstraint("household_id", "user_id", "task_key", name="uq_checklist_task_state"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    task_key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    decision_value: Mapped[str | None] = mapped_column(String(160), nullable=True)
    user_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class CustomChecklistTask(Base):
    __tablename__ = "custom_checklist_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="general")
    task_type: Mapped[str] = mapped_column(String(24), nullable=False, default="verify")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    due_date: Mapped[str | None] = mapped_column(String(24), nullable=True)
    action_route: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)



