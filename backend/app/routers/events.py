"""Per-user SSE sync-stream and upcoming 12-month rolling household events endpoints."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AccountLiabilityDetail, PlaidRecurringStream, ProjectionMilestone
from app.db.repository import ViewerContext, scoped_accounts_stmt, validate_scope
from app.security.auth import get_db, get_viewer_context
from app.services.portfolio_math import is_account_stale
from app.services.sse_broker import stream_events
from app.services.tax_service import compute_tax_estimate

router = APIRouter(prefix="/api/v1", tags=["events"])


@router.get("/events/sync-stream")
async def get_sync_stream(
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
) -> StreamingResponse:
    broker = request.app.state.sse_broker
    sub = broker.subscribe(ctx.user_id)
    return StreamingResponse(
        stream_events(broker, sub),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/events/upcoming")
def get_upcoming_events(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    today = date.today()
    horizon_end = today + timedelta(days=365)
    events: list[dict[str, Any]] = []

    tax_est = compute_tax_estimate(db, ctx, today.year, scope=valid_scope)
    q_amounts = {str(q["quarter"]): int(q.get("recommended_payment_minor", 0)) for q in tax_est.get("quarterly_schedule", [])}
    state_code = str(tax_est.get("state_code") or "CA")
    state_agency = str(tax_est.get("state_agency") or "CA FTB")
    has_state_tax = tax_est.get("state_tax_type") not in ("none", None) and tax_est.get("tax_regime") != "non_us"
    est_tag = f"IRS & {state_agency}" if has_state_tax else "IRS"
    filing_tag = f"Federal & {state_code}" if has_state_tax else "Federal"

    # 1. Rolling 12-month Financial & Tax Calendar (within next 365 days)
    for yr in (today.year, today.year + 1):
        calendar_items: list[tuple[str, date, str, int, str]] = [
            (f"tax-q4-{yr}", date(yr, 1, 15), f"Q4 Estimated Tax Payment ({est_tag})", q_amounts.get("Q4", 0), "/taxes"),
            (f"tax-q1-{yr}", date(yr, 4, 15), f"Q1 Estimated Tax Payment ({est_tag})", q_amounts.get("Q1", 0), "/taxes"),
            (f"tax-filing-{yr}", date(yr, 4, 15), f"{filing_tag} Tax Filing + Prior-Year IRA/HSA Deadline", 0, "/taxes"),
            (f"fbar-initial-{yr}", date(yr, 4, 15), "FBAR Filing Deadline (FinCEN Form 114 — Foreign Accounts > $10k)", 0, "/taxes"),
            (f"tax-q2-{yr}", date(yr, 6, 15), f"Q2 Estimated Tax Payment ({est_tag})", q_amounts.get("Q2", 0), "/taxes"),
            (f"tax-q3-{yr}", date(yr, 9, 15), f"Q3 Estimated Tax Payment ({est_tag})", q_amounts.get("Q3", 0), "/taxes"),
            (f"fbar-ext-{yr}", date(yr, 10, 15), "FBAR Auto-Extension & Extended Tax Filing (FinCEN Form 114)", 0, "/taxes"),
            (f"benefits-oe-{yr}", date(yr, 11, 1), "Q4 Benefits Open Enrollment (Health, HSA, FSA, 401k)", 0, "/tax"),
            (f"yearend-review-{yr}", date(yr, 12, 15), "Year-End Tax & Contributions Review (401k, 529, FSA, TLH)", 0, "/taxes"),
        ]
        for ev_id, due_dt, title, amt, url in calendar_items:
            if not (today <= due_dt <= horizon_end):
                continue
            days_until = (due_dt - today).days
            events.append(
                {
                    "id": ev_id,
                    "kind": "tax_deadline",
                    "title": title,
                    "due_date": due_dt.isoformat(),
                    "month_label": due_dt.strftime("%b"),
                    "day_label": due_dt.strftime("%d"),
                    "days_until": days_until,
                    "amount_minor": amt,
                    "severity": "high" if days_until <= 60 else "medium",
                    "action_url": url,
                }
            )

    # 2. Forecast milestones within next 365 days ONLY
    milestones = list(
        db.scalars(
            select(ProjectionMilestone)
            .where(
                ProjectionMilestone.household_id == ctx.household_id,
                ProjectionMilestone.target_year >= today.year,
                ProjectionMilestone.target_year <= horizon_end.year,
            )
            .order_by(ProjectionMilestone.target_year.asc())
        )
    )
    for m in milestones:
        mid_year_dt = date(m.target_year, 6, 1)
        due_dt = mid_year_dt if mid_year_dt >= today else date(m.target_year, 12, 31)
        if not (today <= due_dt <= horizon_end):
            continue
        days_until = (due_dt - today).days
        events.append(
            {
                "id": f"milestone-{m.id}",
                "kind": "milestone",
                "title": m.title,
                "due_date": due_dt.isoformat(),
                "month_label": due_dt.strftime("%b"),
                "day_label": due_dt.strftime("%d"),
                "days_until": days_until,
                "amount_minor": int(m.target_amount_minor or m.impact_minor or 0),
                "severity": "medium" if days_until <= 180 else "low",
                "action_url": "/forecast",
            }
        )

    # 3. Stale account sync alerts (strictly scoped via scoped_accounts_stmt)
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, valid_scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())
    for acc in accounts:
        if is_account_stale(acc):
            events.append(
                {
                    "id": f"sync-stale-{acc.id}",
                    "kind": "sync_alert",
                    "title": f"Refresh stale account: {acc.name}",
                    "due_date": today.isoformat(),
                    "month_label": today.strftime("%b"),
                    "day_label": today.strftime("%d"),
                    "days_until": 0,
                    "amount_minor": 0,
                    "severity": "high",
                    "action_url": "/accounts",
                }
            )

    # 4. Upcoming credit card / loan payment due dates (next 30 days)
    if acc_ids:
        liab_rows = list(
            db.scalars(select(AccountLiabilityDetail).where(AccountLiabilityDetail.account_id.in_(acc_ids)))
        )
        for liab in liab_rows:
            if not liab.next_payment_due_date:
                continue
            try:
                due_dt = date.fromisoformat(liab.next_payment_due_date)
            except ValueError:
                continue
            days_until = (due_dt - today).days
            if not liab.is_overdue and not (0 <= days_until <= 30):
                continue
            acc = acc_map[liab.account_id]
            amt = int(liab.minimum_payment_minor or liab.last_statement_balance_minor or 0)
            events.append(
                {
                    "id": f"liab-due-{liab.id}",
                    "kind": "tax_deadline",
                    "title": f"{'OVERDUE: ' if liab.is_overdue else 'Payment Due: '}{acc.name}",
                    "due_date": due_dt.isoformat(),
                    "month_label": due_dt.strftime("%b"),
                    "day_label": due_dt.strftime("%d"),
                    "days_until": days_until,
                    "amount_minor": amt,
                    "severity": "high" if (liab.is_overdue or days_until <= 7) else "medium",
                    "action_url": "/accounts",
                }
            )

        # 5. Upcoming recurring bills >= $50 in the next 14 days
        rec_rows = list(
            db.scalars(
                select(PlaidRecurringStream).where(
                    PlaidRecurringStream.account_id.in_(acc_ids),
                    PlaidRecurringStream.direction == "outflow",
                    PlaidRecurringStream.is_active.is_(True),
                    PlaidRecurringStream.average_amount_minor >= 5_000,
                )
            )
        )
        for rec in rec_rows:
            if not rec.predicted_next_date:
                continue
            try:
                due_dt = date.fromisoformat(rec.predicted_next_date)
            except ValueError:
                continue
            days_until = (due_dt - today).days
            if not (0 <= days_until <= 14):
                continue
            events.append(
                {
                    "id": f"rec-bill-{rec.id}",
                    "kind": "tax_deadline",
                    "title": f"Upcoming Bill: {rec.merchant_name or rec.description}",
                    "due_date": due_dt.isoformat(),
                    "month_label": due_dt.strftime("%b"),
                    "day_label": due_dt.strftime("%d"),
                    "days_until": days_until,
                    "amount_minor": int(rec.average_amount_minor),
                    "severity": "medium" if days_until <= 5 else "low",
                    "action_url": "/cashflow",
                }
            )

    events.sort(key=lambda e: (e["due_date"], e["id"]))
    return {"scope": valid_scope, "events": events}
