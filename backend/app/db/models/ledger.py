"""Ledger, portfolio, cashflow, liability, and recurring stream ORM models."""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base, new_uuid, utc_now_iso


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
