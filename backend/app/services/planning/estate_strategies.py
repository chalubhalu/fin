"""Insurance, Estate Readiness & Wealth Strategies Explorer (v3.7.0, split from planning_service.py)."""
from __future__ import annotations

from datetime import date, datetime, UTC
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    EstateChecklistRecord,
    HouseholdDependent,
    InsurancePolicyRecord,
    StrategyStatusRecord,
)
from app.db.repository import ScopeType, ViewerContext
from app.errors import ApiError
from app.services.portfolio_math import compute_net_worth_summary, compute_portfolio
from app.services.tax_service import compute_tax_estimate

from app.services.planning.calendar import _scope_cond
from app.services.planning.goals import get_annual_goals

ESTATE_CHECKLIST_CATALOG: tuple[tuple[str, str], ...] = (
    ("will", "Last Will & Testament"),
    ("trust", "Revocable Living Trust"),
    ("beneficiaries", "Account Beneficiaries Verified"),
    ("poa", "Durable Power of Attorney"),
    ("healthcare_directive", "Advance Healthcare Directive"),
)
VALID_ESTATE_KEYS = {k for k, _ in ESTATE_CHECKLIST_CATALOG}
VALID_POLICY_STATUSES = {"active", "renewing_soon", "coverage_gap"}
VALID_CHECKLIST_STATUSES = {"complete", "in_progress", "missing"}
VALID_STRATEGY_STATUSES = {"recommended", "in_progress", "completed", "dismissed"}


def _policy_dto(pol: InsurancePolicyRecord) -> dict[str, Any]:
    status = pol.status
    if pol.renewal_date and status == "active":
        try:
            days_left = (date.fromisoformat(pol.renewal_date) - date.today()).days
            if 0 <= days_left <= 45:
                status = "renewing_soon"
        except ValueError:
            pass
    return {
        "id": pol.id,
        "policy_type": pol.policy_type,
        "label": pol.label,
        "provider": pol.provider,
        "coverage_minor": pol.coverage_minor,
        "annual_premium_minor": pol.annual_premium_minor,
        "renewal_date": pol.renewal_date,
        "status": status,
        "document_id": pol.document_id,
    }


def get_estate_readiness(db: Session, ctx: ViewerContext, scope: ScopeType = "household") -> dict[str, Any]:
    policies = [
        _policy_dto(p)
        for p in db.scalars(
            select(InsurancePolicyRecord)
            .where(_scope_cond(InsurancePolicyRecord, ctx, scope))
            .order_by(InsurancePolicyRecord.created_at.asc())
        )
    ]
    rows_by_key = {
        r.item_key: r
        for r in db.scalars(select(EstateChecklistRecord).where(EstateChecklistRecord.household_id == ctx.household_id))
    }
    checklist = []
    for key, title in ESTATE_CHECKLIST_CATALOG:
        rec = rows_by_key.get(key)
        checklist.append(
            {
                "item_key": key,
                "title": title,
                "status": rec.status if rec else "missing",
                "document_id": rec.document_id if rec else None,
                "notes": rec.notes if rec else None,
            }
        )
    return {"scope": scope, "policies": policies, "checklist": checklist}


def create_policy(db: Session, ctx: ViewerContext, payload: dict[str, Any]) -> dict[str, Any]:
    status = payload.get("status", "active")
    if status not in VALID_POLICY_STATUSES:
        status = "active"
    vis = payload.get("visibility", "household")
    if vis not in ("household", "private"):
        vis = "household"
    pol = InsurancePolicyRecord(
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        policy_type=str(payload.get("policy_type", "other"))[:32],
        label=str(payload.get("label", "Insurance Policy")).strip()[:160],
        provider=str(payload.get("provider", "")).strip()[:160],
        coverage_minor=int(payload.get("coverage_minor", 0)),
        annual_premium_minor=int(payload.get("annual_premium_minor", 0)),
        renewal_date=payload.get("renewal_date"),
        status=status,
        document_id=payload.get("document_id"),
        visibility=vis,
    )
    db.add(pol)
    db.commit()
    db.refresh(pol)
    return _policy_dto(pol)


def update_policy(db: Session, ctx: ViewerContext, policy_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    pol = db.scalar(
        select(InsurancePolicyRecord).where(
            and_(
                InsurancePolicyRecord.id == policy_id,
                InsurancePolicyRecord.household_id == ctx.household_id,
                or_(InsurancePolicyRecord.visibility == "household", InsurancePolicyRecord.owner_user_id == ctx.user_id),
            )
        )
    )
    if pol is None:
        raise ApiError("NOT_FOUND", "Insurance policy not found.", status_code=404)
    if pol.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the policy owner may update this policy.", status_code=403)
    for field in ("policy_type", "label", "provider", "renewal_date", "document_id"):
        if field in payload and payload[field] is not None:
            setattr(pol, field, payload[field])
    for int_field in ("coverage_minor", "annual_premium_minor"):
        if int_field in payload and payload[int_field] is not None:
            setattr(pol, int_field, int(payload[int_field]))
    if payload.get("status") in VALID_POLICY_STATUSES:
        pol.status = payload["status"]
    db.commit()
    db.refresh(pol)
    return _policy_dto(pol)


def delete_policy(db: Session, ctx: ViewerContext, policy_id: str) -> dict[str, Any]:
    pol = db.scalar(
        select(InsurancePolicyRecord).where(
            and_(
                InsurancePolicyRecord.id == policy_id,
                InsurancePolicyRecord.household_id == ctx.household_id,
                or_(InsurancePolicyRecord.visibility == "household", InsurancePolicyRecord.owner_user_id == ctx.user_id),
            )
        )
    )
    if pol is None:
        raise ApiError("NOT_FOUND", "Insurance policy not found.", status_code=404)
    if pol.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the policy owner may delete this policy.", status_code=403)
    db.delete(pol)
    db.commit()
    return {"deleted": True, "id": policy_id}


def update_checklist_item(
    db: Session,
    ctx: ViewerContext,
    item_key: str,
    *,
    status: str,
    document_id: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    if item_key not in VALID_ESTATE_KEYS:
        raise ApiError("VALIDATION_ERROR", f"Invalid estate checklist item_key: {item_key!r}", status_code=422)
    if status not in VALID_CHECKLIST_STATUSES:
        raise ApiError("VALIDATION_ERROR", f"Invalid status: {status!r}", status_code=422)
    rec = db.scalar(
        select(EstateChecklistRecord).where(
            and_(EstateChecklistRecord.household_id == ctx.household_id, EstateChecklistRecord.item_key == item_key)
        )
    )
    if rec is None:
        rec = EstateChecklistRecord(
            household_id=ctx.household_id,
            owner_user_id=ctx.user_id,
            item_key=item_key,
            status=status,
            document_id=document_id,
            notes=notes,
        )
        db.add(rec)
    else:
        rec.status = status
        if document_id is not None:
            rec.document_id = document_id
        if notes is not None:
            rec.notes = notes
        rec.updated_at = datetime.now(UTC).isoformat()
    db.commit()
    title = dict(ESTATE_CHECKLIST_CATALOG)[item_key]
    return {
        "item_key": item_key,
        "title": title,
        "status": rec.status,
        "document_id": rec.document_id,
        "notes": rec.notes,
    }


# ---------------------------------------------------------------------------
# 4. Wealth Strategies Explorer
# ---------------------------------------------------------------------------

def get_wealth_strategies(db: Session, ctx: ViewerContext, scope: ScopeType = "household") -> dict[str, Any]:
    today_yr = date.today().year
    tax_est = compute_tax_estimate(db, ctx, today_yr, scope=scope)
    nw = compute_net_worth_summary(db, ctx, scope)
    port_sum, holdings = compute_portfolio(db, ctx, scope)
    goals_resp = get_annual_goals(db, ctx, today_yr, scope=scope)
    goals_by_key = {g["key"]: g for g in goals_resp["goals"]}
    deps_count = len(list(db.scalars(select(HouseholdDependent).where(HouseholdDependent.household_id == ctx.household_id))))

    status_map = {
        r.strategy_id: r.status
        for r in db.scalars(
            select(StrategyStatusRecord).where(
                and_(StrategyStatusRecord.household_id == ctx.household_id, StrategyStatusRecord.user_id == ctx.user_id)
            )
        )
    }

    mega_rem = goals_by_key.get("mega_backdoor", {}).get("remaining_minor", 0)
    hsa_contrib = goals_by_key.get("hsa", {}).get("contributed_minor", 0)
    agi = int(tax_est.get("agi_minor", 0))
    safe_harbor_gap = int(tax_est.get("safe_harbor_gap_minor", 0))
    has_losses = any((h.get("unrealized_gain_minor") or 0) < -50_000 for h in holdings)
    cash_val = sum(b["value_minor"] for b in port_sum.get("allocation_by_asset_type", []) if b["key"] == "cash")

    state_code = str(tax_est.get("state_code") or "CA")
    state_name = str(tax_est.get("state_name") or "California")
    state_agency = str(tax_est.get("state_agency") or "CA FTB")
    filing_short = str(tax_est.get("filing_status_short") or "MFJ")
    hsa_nonconforming = bool(tax_est.get("hsa_state_nonconforming"))
    has_state_tax = tax_est.get("state_tax_type") not in ("none", None) and tax_est.get("tax_regime") != "non_us"
    tax_label = f"{state_code} {filing_short}" if (has_state_tax and state_code != "NONE") else f"Federal {filing_short}"
    sh_agency = f"IRS & {state_agency}" if has_state_tax else "IRS"

    catalog = [
        {
            "id": "mega_backdoor_roth",
            "title": "Maximize Mega Backdoor Roth",
            "pillar": "tax",
            "applicable": mega_rem > 0,
            "impact_minor": int(mega_rem * 0.25),
            "summary": "After-tax 401(k) headroom remains under the IRS 415(c) cap for tax-free Roth compounding.",
            "steps": ["Verify plan supports in-plan Roth conversion", "Increase after-tax 401(k) payroll election"],
            "action_route": "/goals",
        },
        {
            "id": "backdoor_roth",
            "title": "Execute Annual Backdoor Roth IRA",
            "pillar": "tax",
            "applicable": agi > 24_000_000 or agi == 0,
            "impact_minor": 180_000,
            "summary": "High-income households above Roth MAGI limits can fund non-deductible Traditional IRA + Roth conversion.",
            "steps": ["Confirm zero pre-tax Traditional/SEP/SIMPLE IRA balances (pro-rata rule)", "Contribute & convert to Roth IRA"],
            "action_route": "/goals",
        },
        {
            "id": "hsa_ca_taxability",
            "title": (
                f"HSA Triple-Tax Advantage ({state_code} Non-Conformity Aware)"
                if hsa_nonconforming
                else "Maximize HSA Triple-Tax Advantage"
            ),
            "pillar": "tax",
            "applicable": (hsa_contrib > 0 or True) and tax_est.get("tax_regime") != "non_us",
            "impact_minor": 210_000,
            "summary": (
                f"Federal pre-tax + tax-free growth, while tracking {state_name} state non-conformity on earnings/dividends."
                if hsa_nonconforming
                else "Triple-tax-free contributions, compounding growth, and medical withdrawals (state-tax exempt)."
            ),
            "steps": [
                (
                    f"Invest HSA balance in low-cost index funds (avoid dividend-heavy churn in {state_code})"
                    if hsa_nonconforming
                    else "Invest HSA balance in low-cost index funds for long-term tax-free compounding"
                ),
                "Save medical receipts for tax-free reimbursement",
            ],
            "action_route": "/tax",
        },
        {
            "id": "ca_mfj_safe_harbor",
            "title": f"{tax_label} Safe-Harbor Underpayment Guard",
            "pillar": "tax",
            "applicable": safe_harbor_gap > 0,
            "impact_minor": max(50_000, int(safe_harbor_gap * 0.08)),
            "summary": f"Keep {sh_agency} withholding/estimated payments above 90% current year or 110% prior-year tax.",
            "steps": ["Review Federal | State balance due card", "Schedule Q1–Q4 estimated payments before deadlines"],
            "action_route": "/tax",
        },
        {
            "id": "tax_loss_harvesting",
            "title": "Tax-Loss Harvesting Scan",
            "pillar": "portfolio",
            "applicable": has_losses,
            "impact_minor": 150_000,
            "summary": "Offset realized capital gains and up to $3,000 of ordinary income by harvesting unrealized taxable losses.",
            "steps": ["Identify lots with unrealized losses", "Avoid 30-day wash-sale window across both partners' accounts"],
            "action_route": "/portfolio",
        },
        {
            "id": "idle_cash_optimization",
            "title": "Optimize Idle Cash Yield",
            "pillar": "cashflow",
            "applicable": cash_val > 5_000_000 or nw.get("assets_minor", 0) > 10_000_000,
            "impact_minor": 120_000,
            "summary": "Sweep excess checking balances above 2 months of expenses into high-yield Treasury/money-market funds.",
            "steps": ["Keep 1–2 months operating buffer in checking", "Move surplus emergency reserves to T-bills / HYSA"],
            "action_route": "/portfolio",
        },
        {
            "id": "529_horizon",
            "title": "529 Education Compounding Horizon",
            "pillar": "forecast",
            "applicable": deps_count > 0,
            "impact_minor": 300_000,
            "summary": "Front-load 529 contributions early for tax-free education growth and unused-balance Roth rollover optionality.",
            "steps": ["Set monthly 529 auto-contribution", "Link college milestone in Forecast & Goals"],
            "action_route": "/forecast",
        },
    ]

    strategies = []
    for item in catalog:
        strategies.append({**item, "status": status_map.get(item["id"], "recommended")})
    return {"scope": scope, "strategies": strategies}


def update_strategy_status(db: Session, ctx: ViewerContext, strategy_id: str, status: str) -> dict[str, Any]:
    if status not in VALID_STRATEGY_STATUSES:
        raise ApiError("VALIDATION_ERROR", f"Invalid strategy status: {status!r}", status_code=422)
    rec = db.scalar(
        select(StrategyStatusRecord).where(
            and_(
                StrategyStatusRecord.household_id == ctx.household_id,
                StrategyStatusRecord.user_id == ctx.user_id,
                StrategyStatusRecord.strategy_id == strategy_id,
            )
        )
    )
    if rec is None:
        rec = StrategyStatusRecord(
            household_id=ctx.household_id,
            user_id=ctx.user_id,
            strategy_id=strategy_id,
            status=status,
        )
        db.add(rec)
    else:
        rec.status = status
        rec.updated_at = datetime.now(UTC).isoformat()
    db.commit()
    all_strats = get_wealth_strategies(db, ctx, scope="household")["strategies"]
    match = next((s for s in all_strats if s["id"] == strategy_id), None)
    if match is None:
        raise ApiError("NOT_FOUND", "Strategy not found.", status_code=404)
    return match
