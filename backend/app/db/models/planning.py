"""Tax, forecasting, planning, advisor, credit, and checklist ORM models."""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base, new_uuid, utc_now_iso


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
    qualified_dividends_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    long_term_cap_gains_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    short_term_cap_gains_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    interest_income_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    capital_loss_carryover_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    mortgage_interest_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    property_tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    charitable_contributions_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")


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
    reinvest_dividends: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    wealth_start_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    starting_net_worth_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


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


class AdvisorThread(Base):
    __tablename__ = "advisor_threads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New Conversation")
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="household")
    context_preset: Mapped[str] = mapped_column(String(24), nullable=False, default="all")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class AdvisorMessage(Base):
    __tablename__ = "advisor_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    thread_id: Mapped[str] = mapped_column(ForeignKey("advisor_threads.id", ondelete="CASCADE"), nullable=False, index=True)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[str | None] = mapped_column(String(80), nullable=True)
    provider_used: Mapped[str | None] = mapped_column(String(24), nullable=True)
    context_tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    citations_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    structured_meta_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class NotificationState(Base):
    __tablename__ = "notification_states"
    __table_args__ = (UniqueConstraint("household_id", "user_id", "notif_key", name="uq_notification_state"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    notif_key: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False, default="accounts")
    dismiss_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    muted_permanently: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    snooze_until: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_fingerprint: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_dismissed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class AdvisorMemory(Base):
    __tablename__ = "advisor_memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="household")
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="fact")
    memory_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.85)
    source_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="conversation")
    source_thread_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    last_used_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
