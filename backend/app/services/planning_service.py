"""100% Local Planning Service: 12-Month Calendar, Quantified Annual Goals, Insurance & Estate Readiness, and Wealth Strategies Explorer (v1.3.0)."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    AnnualGoalRecord,
    AuditLog,
    CalendarEventRecord,
    EstateChecklistRecord,
    HouseholdDependent,
    InsurancePolicyRecord,
    PaystubSnapshot,
    ProjectionMilestone,
    StrategyStatusRecord,
    User,
)
from app.db.repository import ScopeType, ViewerContext
from app.errors import ApiError
from app.services.portfolio_math import compute_net_worth_summary, compute_portfolio
from app.services.tax_service import compute_tax_estimate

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


def _scope_cond(model: Any, ctx: ViewerContext, scope: ScopeType):
    if scope == "mine":
        return and_(model.household_id == ctx.household_id, model.owner_user_id == ctx.user_id)
    if scope == "partner":
        return and_(
            model.household_id == ctx.household_id,
            model.owner_user_id != ctx.user_id,
            model.visibility == "household",
        )
    return and_(
        model.household_id == ctx.household_id,
        or_(model.visibility == "household", model.owner_user_id == ctx.user_id),
    )


# ---------------------------------------------------------------------------
# 1. 12-Month Jan–Dec Annual Financial Calendar
# ---------------------------------------------------------------------------

def get_annual_calendar(db: Session, ctx: ViewerContext, year: int, scope: ScopeType = "household") -> dict[str, Any]:
    months_map: dict[int, list[dict[str, Any]]] = {m: [] for m in range(1, 13)}
    today = date.today()
    horizon_end = today + timedelta(days=365)

    tax_est = compute_tax_estimate(db, ctx, year, scope=scope)
    q_amounts = {str(q["quarter"]): int(q.get("recommended_payment_minor", 0)) for q in tax_est.get("quarterly_schedule", [])}
    state_code = str(tax_est.get("state_code") or "CA")
    state_agency = str(tax_est.get("state_agency") or "CA FTB")
    has_state_tax = tax_est.get("state_tax_type") not in ("none", None) and tax_est.get("tax_regime") != "non_us"
    est_tag = f"IRS & {state_agency}" if has_state_tax else "IRS"
    filing_tag = f"Federal & {state_code}" if has_state_tax else "Federal"

    statutory = [
        (f"tax-q4-{year}-01-15", f"Q4 Estimated Tax Payment ({est_tag})", date(year, 1, 15), "tax", q_amounts.get("Q4", 0), "/tax"),
        (f"tax-q1-{year}-04-15", f"Q1 Estimated Tax Payment ({est_tag})", date(year, 4, 15), "tax", q_amounts.get("Q1", 0), "/tax"),
        (f"tax-filing-{year}-04-15", f"{filing_tag} Tax Filing + Prior-Year IRA/HSA Deadline", date(year, 4, 15), "tax", None, "/tax"),
        (f"fbar-initial-{year}-04-15", "FBAR Filing Deadline (FinCEN Form 114)", date(year, 4, 15), "compliance", None, "/tax"),
        (f"tax-q2-{year}-06-15", f"Q2 Estimated Tax Payment ({est_tag})", date(year, 6, 15), "tax", q_amounts.get("Q2", 0), "/tax"),
        (f"tax-q3-{year}-09-15", f"Q3 Estimated Tax Payment ({est_tag})", date(year, 9, 15), "tax", q_amounts.get("Q3", 0), "/tax"),
        (f"fbar-ext-{year}-10-15", "FBAR Auto-Extension & Extended Tax Filing", date(year, 10, 15), "compliance", None, "/tax"),
        (f"benefits-oe-{year}-11-01", "Q4 Benefits Open Enrollment (Health, HSA, FSA, 401k)", date(year, 11, 1), "compliance", None, "/goals"),
        (f"yearend-review-{year}-12-15", "Year-End Tax & Contributions Review (401k, 529, TLH)", date(year, 12, 15), "tax", None, "/strategies"),
    ]
    for ev_id, title, dt, cat, amt, route in statutory:
        months_map[dt.month].append(
            {
                "id": ev_id,
                "title": title,
                "event_date": dt.isoformat(),
                "category": cat,
                "source": "system",
                "amount_minor": amt,
                "action_route": route,
            }
        )

    # Milestones within target_year == year and <= 365 days from today
    milestones = list(
        db.scalars(
            select(ProjectionMilestone).where(
                and_(ProjectionMilestone.household_id == ctx.household_id, ProjectionMilestone.target_year == year)
            )
        )
    )
    for m in milestones:
        dt = date(year, 6, 1)
        if dt < today:
            dt = date(year, 12, 31)
        if today <= dt <= horizon_end:
            months_map[dt.month].append(
                {
                    "id": f"milestone-{m.id}",
                    "title": m.title,
                    "event_date": dt.isoformat(),
                    "category": "milestone",
                    "source": "milestone",
                    "amount_minor": int(m.target_amount_minor or m.impact_minor or 0),
                    "action_route": "/forecast",
                }
            )

    # Scoped insurance policy renewals in `year`
    policies = list(db.scalars(select(InsurancePolicyRecord).where(_scope_cond(InsurancePolicyRecord, ctx, scope))))
    for pol in policies:
        if pol.renewal_date and pol.renewal_date.startswith(f"{year}-"):
            try:
                dt = date.fromisoformat(pol.renewal_date)
                months_map[dt.month].append(
                    {
                        "id": f"policy-renewal-{pol.id}",
                        "title": f"Renew {pol.label}",
                        "event_date": dt.isoformat(),
                        "category": "insurance",
                        "source": "policy",
                        "amount_minor": pol.annual_premium_minor,
                        "action_route": "/estate",
                    }
                )
            except ValueError:
                pass

    # Scoped custom calendar events in `year`
    custom_events = list(
        db.scalars(
            select(CalendarEventRecord).where(
                and_(_scope_cond(CalendarEventRecord, ctx, scope), CalendarEventRecord.event_date.like(f"{year}-%"))
            )
        )
    )
    for ev in custom_events:
        try:
            dt = date.fromisoformat(ev.event_date)
            months_map[dt.month].append(
                {
                    "id": ev.id,
                    "title": ev.title,
                    "event_date": ev.event_date,
                    "category": ev.category,
                    "source": "custom",
                    "amount_minor": ev.amount_minor,
                    "action_route": "/calendar",
                }
            )
        except ValueError:
            pass

    months_list = []
    for m_num in range(1, 13):
        evs = sorted(months_map[m_num], key=lambda x: (x["event_date"], x["id"]))
        months_list.append({"month": m_num, "month_name": calendar.month_name[m_num], "events": evs})

    return {"year": year, "scope": scope, "months": months_list}


def create_calendar_event(
    db: Session,
    ctx: ViewerContext,
    *,
    title: str,
    event_date: str,
    category: str = "custom",
    amount_minor: int | None = None,
    visibility: str = "household",
) -> dict[str, Any]:
    try:
        dt = date.fromisoformat(event_date)
    except ValueError:
        raise ApiError("VALIDATION_ERROR", "event_date must be YYYY-MM-DD.", status_code=422)
    vis = visibility if visibility in ("household", "private") else "household"
    ev = CalendarEventRecord(
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        title=title.strip()[:200],
        event_date=dt.isoformat(),
        category=category,
        amount_minor=amount_minor,
        visibility=vis,
    )
    db.add(ev)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="calendar.event_create",
            target_type="calendar_event",
            target_id=ev.id,
            metadata_json="{}",
        )
    )
    db.commit()
    db.refresh(ev)
    return {
        "id": ev.id,
        "title": ev.title,
        "event_date": ev.event_date,
        "category": ev.category,
        "source": "custom",
        "amount_minor": ev.amount_minor,
        "action_route": "/calendar",
    }


def delete_calendar_event(db: Session, ctx: ViewerContext, event_id: str) -> dict[str, Any]:
    ev = db.scalar(
        select(CalendarEventRecord).where(
            and_(
                CalendarEventRecord.id == event_id,
                CalendarEventRecord.household_id == ctx.household_id,
                or_(CalendarEventRecord.visibility == "household", CalendarEventRecord.owner_user_id == ctx.user_id),
            )
        )
    )
    if ev is None:
        raise ApiError("NOT_FOUND", "Calendar event not found.", status_code=404)
    if ev.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the event owner may delete this event.", status_code=403)
    db.delete(ev)
    db.commit()
    return {"deleted": True, "id": event_id}


# ---------------------------------------------------------------------------
# 2. Quantified Annual Goals
# ---------------------------------------------------------------------------

def _irs_401k_limits_for_age(age: int) -> tuple[int, int, int]:
    """Return 2026 IRS (402g_limit_minor, 415c_limit_minor, ira_limit_minor) for a participant's age."""
    if age < 50:
        return (2_450_000, 7_200_000, 700_000)
    if 60 <= age <= 63:
        return (3_575_000, 8_325_000, 800_000)
    return (3_250_000, 8_000_000, 800_000)


def _goal_dto(
    *,
    gid: str,
    key: str,
    title: str,
    category: str,
    target_minor: int,
    contributed_minor: int,
    is_auto_fed: bool,
    is_custom: bool,
    months_left: int,
    member_breakdown: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    remaining = max(0, target_minor - contributed_minor)
    progress_bps = (
        min(10000, int((Decimal(contributed_minor) * Decimal("10000") / Decimal(target_minor)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)))
        if target_minor > 0
        else 0
    )
    pace = remaining // max(1, months_left)
    dto: dict[str, Any] = {
        "id": gid,
        "key": key,
        "title": title,
        "category": category,
        "target_minor": target_minor,
        "contributed_minor": contributed_minor,
        "remaining_minor": remaining,
        "progress_bps": progress_bps,
        "monthly_pace_needed_minor": pace,
        "is_auto_fed": is_auto_fed,
        "is_custom": is_custom,
    }
    if member_breakdown is not None:
        dto["member_breakdown"] = member_breakdown
    return dto


def get_annual_goals(db: Session, ctx: ViewerContext, year: int, scope: ScopeType = "household") -> dict[str, Any]:
    today = date.today()
    months_left = max(1, 13 - today.month) if year == today.year else 12

    users = list(db.scalars(select(User).where(User.household_id == ctx.household_id)))
    if scope == "mine":
        scoped_users = [u for u in users if u.id == ctx.user_id]
    elif scope == "partner":
        scoped_users = [u for u in users if u.id != ctx.user_id]
    else:
        scoped_users = users
    scoped_user_ids = {u.id for u in scoped_users}

    stubs = list(
        db.scalars(
            select(PaystubSnapshot)
            .where(and_(PaystubSnapshot.household_id == ctx.household_id, PaystubSnapshot.tax_year == year))
            .order_by(PaystubSnapshot.pay_date.desc(), PaystubSnapshot.created_at.desc())
        )
    )
    latest_by_partner: dict[str, PaystubSnapshot] = {}
    for s in stubs:
        if s.partner_user_id in scoped_user_ids and s.partner_user_id not in latest_by_partner:
            latest_by_partner[s.partner_user_id] = s

    total_401k = sum(s.ytd_pretax_401k_minor for s in latest_by_partner.values())
    total_aftertax_401k = sum(s.ytd_aftertax_401k_minor for s in latest_by_partner.values())
    total_hsa = sum(s.ytd_pretax_hsa_minor + s.ytd_hsa_er_seed_minor for s in latest_by_partner.values())
    total_529 = sum(s.ytd_529_minor for s in latest_by_partner.values())

    # Augment total_529 with actual YTD 529 account funding transactions + bank-to-529 transfers + statement fallback
    from app.db.models import PortfolioStatement, Transaction
    from app.db.repository import scoped_accounts_stmt
    from app.services.cashflow_service import match_investment_account_from_tx
    from app.services.portfolio_math import _classify_portfolio_account_type, attribute_minor

    scoped_accs = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    accs_529 = [
        a
        for a in scoped_accs
        if _classify_portfolio_account_type(a) == "education"
        or "529" in f"{a.account_subtype or ''} {a.name or ''} {a.institution_id or ''}".lower()
    ]
    if accs_529:
        acc_529_ids = {a.id for a in accs_529}
        dep_accs = [a for a in scoped_accs if a.id not in acc_529_ids and not a.is_liability]
        yr_start, yr_end = date(year, 1, 1), date(year, 12, 31)
        all_yr_txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_([a.id for a in scoped_accs]),
                        Transaction.posted_date >= yr_start,
                        Transaction.posted_date <= yr_end,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )
        pos_529_keys: list[tuple[str, int, date]] = []
        tx_529_sum = 0
        for tx in all_yr_txs:
            if tx.account_id in acc_529_ids and tx.amount_minor > 0:
                desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''}".lower()
                if any(k in desc_low for k in ("dividend", "interest", "reinvest", "sell ")):
                    continue
                acc_obj = next(a for a in accs_529 if a.id == tx.account_id)
                split_bps = 10000 if scope == "household" else (5000 if acc_obj.visibility == "household" else 10000)
                amt = attribute_minor(tx.amount_minor, split_bps)
                if amt > 0:
                    tx_529_sum += amt
                    pos_529_keys.append((tx.account_id, amt, tx.posted_date))

        for tx in all_yr_txs:
            if tx.account_id not in acc_529_ids and tx.amount_minor < 0:
                matched = match_investment_account_from_tx(tx, accs_529, dep_accs)
                if matched is not None and matched.id in acc_529_ids:
                    amt = abs(tx.amount_minor)
                    dup_idx = next(
                        (
                            i
                            for i, (aid, k_amt, k_dt) in enumerate(pos_529_keys)
                            if aid == matched.id and k_amt == amt and abs((k_dt - tx.posted_date).days) <= 10
                        ),
                        None,
                    )
                    if dup_idx is not None:
                        pos_529_keys.pop(dup_idx)
                        continue
                    tx_529_sum += amt

        if tx_529_sum > 0:
            total_529 += tx_529_sum
        elif total_529 == 0:
            stmt_529_sum = sum(
                st.net_contributions_minor
                for st in db.scalars(
                    select(PortfolioStatement).where(
                        and_(
                            PortfolioStatement.account_id.in_(list(acc_529_ids)),
                            PortfolioStatement.period_start >= yr_start,
                            PortfolioStatement.period_end <= yr_end,
                            PortfolioStatement.net_contributions_minor > 0,
                        )
                    )
                )
            )
            total_529 += stmt_529_sum

    # Age-aware per-participant IRS limits (never pool an empty spouse's $72k 415(c) into Mega Backdoor)
    target_401k = 0
    target_mega = 0
    target_ira = 0
    breakdown_401k: list[dict[str, Any]] = []
    breakdown_mega: list[dict[str, Any]] = []
    breakdown_ira: list[dict[str, Any]] = []

    for u in scoped_users:
        age = (year - u.birth_year) if u.birth_year else 35
        lim_402g, lim_415c, lim_ira = _irs_401k_limits_for_age(age)
        st = latest_by_partner.get(u.id)
        u_401k = st.ytd_pretax_401k_minor if st else 0
        u_er = st.ytd_employer_401k_match_minor if st else 0
        u_at = st.ytd_aftertax_401k_minor if st else 0
        has_401k = (u_401k > 0 or u_at > 0 or u_er > 0)
        u_mega_target = max(0, lim_415c - u_401k - u_er) if has_401k else 0

        target_401k += lim_402g
        target_mega += u_mega_target
        target_ira += lim_ira

        breakdown_401k.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "age": age,
                "limit_minor": lim_402g,
                "contributed_minor": u_401k,
                "eligible": True,
                "note": "SECURE 2.0 Super Catch-Up (ages 60–63)" if 60 <= age <= 63 else ("Age 50+ Catch-Up" if age >= 50 else "Standard 402(g) limit"),
            }
        )
        breakdown_mega.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "age": age,
                "limit_minor": u_mega_target,
                "contributed_minor": u_at,
                "eligible": has_401k,
                "note": (
                    f"415(c) ${lim_415c // 100:,} − 401(k) − match"
                    if has_401k
                    else "No 401(k) paystub detected (excluded from Mega Backdoor headroom)"
                ),
            }
        )
        breakdown_ira.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "age": age,
                "limit_minor": lim_ira,
                "contributed_minor": 0,
                "eligible": True,
                "note": "Age 50+ IRA Catch-Up" if age >= 50 else "Standard IRA limit",
            }
        )

    target_hsa = 875_000 if (scope == "household" and len(users) >= 2) else 440_000

    deps_count = len(list(db.scalars(select(HouseholdDependent).where(HouseholdDependent.household_id == ctx.household_id))))
    target_529 = max(1, deps_count) * 1_900_000

    goals: list[dict[str, Any]] = [
        _goal_dto(
            gid=f"goal-401k-{year}",
            key="401k_pretax",
            title="401(k) Pre-Tax Contribution",
            category="retirement",
            target_minor=target_401k,
            contributed_minor=total_401k,
            is_auto_fed=True,
            is_custom=False,
            months_left=months_left,
            member_breakdown=breakdown_401k,
        ),
        _goal_dto(
            gid=f"goal-mega-backdoor-{year}",
            key="mega_backdoor",
            title="Mega Backdoor Roth (After-Tax 401k)",
            category="retirement",
            target_minor=target_mega,
            contributed_minor=total_aftertax_401k,
            is_auto_fed=True,
            is_custom=False,
            months_left=months_left,
            member_breakdown=breakdown_mega,
        ),
        _goal_dto(
            gid=f"goal-hsa-{year}",
            key="hsa",
            title="HSA Contribution Limit",
            category="retirement",
            target_minor=target_hsa,
            contributed_minor=total_hsa,
            is_auto_fed=True,
            is_custom=False,
            months_left=months_left,
        ),
        _goal_dto(
            gid=f"goal-ira-{year}",
            key="ira",
            title="Traditional / Backdoor Roth IRA",
            category="retirement",
            target_minor=target_ira,
            contributed_minor=0,
            is_auto_fed=False,
            is_custom=False,
            months_left=months_left,
            member_breakdown=breakdown_ira,
        ),
        _goal_dto(
            gid=f"goal-529-{year}",
            key="529",
            title="529 Education Savings",
            category="education",
            target_minor=target_529,
            contributed_minor=total_529,
            is_auto_fed=True,
            is_custom=False,
            months_left=months_left,
        ),
    ]

    custom_rows = list(
        db.scalars(
            select(AnnualGoalRecord)
            .where(and_(_scope_cond(AnnualGoalRecord, ctx, scope), AnnualGoalRecord.year == year))
            .order_by(AnnualGoalRecord.created_at.asc())
        )
    )
    for g in custom_rows:
        goals.append(
            _goal_dto(
                gid=g.id,
                key="custom",
                title=g.title,
                category=g.category,
                target_minor=g.target_minor,
                contributed_minor=g.contributed_minor,
                is_auto_fed=False,
                is_custom=True,
                months_left=months_left,
            )
        )

    return {"year": year, "scope": scope, "goals": goals}


def create_annual_goal(
    db: Session,
    ctx: ViewerContext,
    *,
    title: str,
    year: int,
    target_minor: int,
    contributed_minor: int = 0,
    category: str = "custom",
    visibility: str = "household",
) -> dict[str, Any]:
    vis = visibility if visibility in ("household", "private") else "household"
    rec = AnnualGoalRecord(
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        year=year,
        title=title.strip()[:200],
        category=category,
        target_minor=target_minor,
        contributed_minor=contributed_minor,
        visibility=vis,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    today = date.today()
    months_left = max(1, 13 - today.month) if year == today.year else 12
    return _goal_dto(
        gid=rec.id,
        key="custom",
        title=rec.title,
        category=rec.category,
        target_minor=rec.target_minor,
        contributed_minor=rec.contributed_minor,
        is_auto_fed=False,
        is_custom=True,
        months_left=months_left,
    )


def update_annual_goal(
    db: Session,
    ctx: ViewerContext,
    goal_id: str,
    *,
    add_contribution_minor: int | None = None,
    target_minor: int | None = None,
    contributed_minor: int | None = None,
) -> dict[str, Any]:
    rec = db.scalar(
        select(AnnualGoalRecord).where(
            and_(
                AnnualGoalRecord.id == goal_id,
                AnnualGoalRecord.household_id == ctx.household_id,
                or_(AnnualGoalRecord.visibility == "household", AnnualGoalRecord.owner_user_id == ctx.user_id),
            )
        )
    )
    if rec is None:
        raise ApiError("NOT_FOUND", "Annual goal not found.", status_code=404)
    if rec.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the goal owner may update this goal.", status_code=403)
    if add_contribution_minor is not None:
        rec.contributed_minor = max(0, rec.contributed_minor + add_contribution_minor)
    if contributed_minor is not None:
        rec.contributed_minor = max(0, contributed_minor)
    if target_minor is not None:
        rec.target_minor = max(0, target_minor)
    rec.updated_at = datetime.now(UTC).isoformat()
    db.commit()
    db.refresh(rec)
    today = date.today()
    months_left = max(1, 13 - today.month) if rec.year == today.year else 12
    return _goal_dto(
        gid=rec.id,
        key="custom",
        title=rec.title,
        category=rec.category,
        target_minor=rec.target_minor,
        contributed_minor=rec.contributed_minor,
        is_auto_fed=False,
        is_custom=True,
        months_left=months_left,
    )


def delete_annual_goal(db: Session, ctx: ViewerContext, goal_id: str) -> dict[str, Any]:
    if goal_id.startswith("goal-"):
        raise ApiError("VALIDATION_ERROR", "System statutory goals cannot be deleted.", status_code=400)
    rec = db.scalar(
        select(AnnualGoalRecord).where(
            and_(
                AnnualGoalRecord.id == goal_id,
                AnnualGoalRecord.household_id == ctx.household_id,
                or_(AnnualGoalRecord.visibility == "household", AnnualGoalRecord.owner_user_id == ctx.user_id),
            )
        )
    )
    if rec is None:
        raise ApiError("NOT_FOUND", "Annual goal not found.", status_code=404)
    if rec.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the goal owner may delete this goal.", status_code=403)
    db.delete(rec)
    db.commit()
    return {"deleted": True, "id": goal_id}


# ---------------------------------------------------------------------------
# 3. Insurance & Estate Readiness
# ---------------------------------------------------------------------------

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
