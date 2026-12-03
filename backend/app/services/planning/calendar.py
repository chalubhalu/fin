"""12-Month Financial Calendar service (v3.7.0, split from planning_service.py)."""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    CalendarEventRecord,
    InsurancePolicyRecord,
    ProjectionMilestone,
)
from app.db.repository import ScopeType, ViewerContext
from app.errors import ApiError
from app.services.tax_service import compute_tax_estimate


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

