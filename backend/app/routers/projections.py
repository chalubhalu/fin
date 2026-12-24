"""Future Net Worth Modeling & Visual Milestones router (v0.8.0)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, ProjectionMilestone
from app.db.repository import ViewerContext, validate_scope
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.projection_service import (
    compute_monte_carlo_forecast,
    get_assumptions_payload,
    simulate_forecast,
    upsert_assumptions,
)

router = APIRouter(prefix="/api/v1", tags=["projections"])


class AccountAssumptionInput(BaseModel):
    account_id: str
    expected_annual_return_bps: int = Field(ge=-5000, le=5000)
    monthly_contribution_minor: int = Field(ge=-100_000_000, le=100_000_000)


class AssumptionsPutRequest(BaseModel):
    use_cashflow_savings: bool = True
    cashflow_scenario: Literal["low", "typical", "high"] = "typical"
    use_unified_return: bool = True
    unified_return_bps: int = Field(default=700, ge=-5000, le=5000)
    reinvest_dividends: bool | None = None
    inflation_bps: int = Field(default=250, ge=0, le=2000)
    horizon_years: int = Field(default=30, ge=1, le=60)
    account_assumptions: list[AccountAssumptionInput] = Field(default_factory=list)
    accounts: list[AccountAssumptionInput] | None = None


class SimulateRequest(BaseModel):
    use_cashflow_savings: bool | None = None
    cashflow_scenario: Literal["low", "typical", "high"] | None = None
    use_unified_return: bool | None = None
    unified_return_bps: int | None = Field(default=None, ge=-5000, le=5000)
    monthly_savings_override_minor: int | None = Field(default=None, ge=-100_000_000, le=100_000_000)
    inflation_bps: int | None = Field(default=None, ge=0, le=2000)
    horizon_years: int | None = Field(default=None, ge=1, le=60)
    reinvest_dividends: bool = True
    benchmark_mode: Literal["portfolio", "spy"] = "portfolio"
    account_assumptions: list[AccountAssumptionInput] | None = None


class MilestoneCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    target_year: int = Field(ge=2025, le=2100)
    category: Literal["retirement", "college_529", "home", "sabbatical", "custom"] = "custom"
    target_amount_minor: int = Field(default=0, ge=0)
    impact_minor: int = 0
    linked_person_name: str | None = Field(default=None, max_length=120)


class MilestonePatchRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    target_year: int | None = Field(default=None, ge=2025, le=2100)
    category: Literal["retirement", "college_529", "home", "sabbatical", "custom"] | None = None
    target_amount_minor: int | None = Field(default=None, ge=0)
    impact_minor: int | None = None
    linked_person_name: str | None = Field(default=None, max_length=120)


def _milestone_dto(m: ProjectionMilestone) -> dict[str, Any]:
    return {
        "id": m.id,
        "title": m.title,
        "target_year": m.target_year,
        "category": m.category,
        "target_amount_minor": m.target_amount_minor,
        "impact_minor": m.impact_minor,
        "linked_person_name": m.linked_person_name,
    }


@router.get("/projections/assumptions")
def get_projections_assumptions(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_assumptions_payload(db, ctx, validate_scope(scope))


@router.get("/projections/monte-carlo")
def get_projections_monte_carlo(
    scope: str = Query(default="household"),
    years: int = Query(default=20, ge=1, le=60),
    return_bps: int | None = Query(default=None, ge=-5000, le=5000),
    inflation_bps: int | None = Query(default=None, ge=0, le=2000),
    reinvest_dividends: bool | None = Query(default=None),
    cashflow_scenario: Literal["low", "typical", "high"] | None = Query(default=None),
    monthly_savings_override_minor: int | None = Query(default=None, ge=-100_000_000, le=100_000_000),
    benchmark_mode: Literal["portfolio", "spy"] = Query(default="portfolio"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_monte_carlo_forecast(
        db,
        ctx,
        validate_scope(scope),
        years=years,
        return_bps=return_bps,
        inflation_bps=inflation_bps,
        reinvest_dividends=reinvest_dividends,
        cashflow_scenario=cashflow_scenario,
        monthly_savings_override_minor=monthly_savings_override_minor,
        benchmark_mode=benchmark_mode,
    )


@router.put("/projections/assumptions")
def put_projections_assumptions(
    payload: AssumptionsPutRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = payload.account_assumptions or payload.accounts or []
    return upsert_assumptions(
        db,
        ctx,
        inflation_bps=payload.inflation_bps,
        horizon_years=payload.horizon_years,
        account_assumptions=[a.model_dump() for a in items],
        use_cashflow_savings=payload.use_cashflow_savings,
        cashflow_scenario=payload.cashflow_scenario,
        use_unified_return=payload.use_unified_return,
        unified_return_bps=payload.unified_return_bps,
        reinvest_dividends=payload.reinvest_dividends,
    )


@router.get("/projections/milestones")
def get_projections_milestones(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = list(
        db.scalars(
            select(ProjectionMilestone)
            .where(ProjectionMilestone.household_id == ctx.household_id)
            .order_by(ProjectionMilestone.target_year.asc(), ProjectionMilestone.created_at.asc())
        )
    )
    return {"milestones": [_milestone_dto(m) for m in rows]}


@router.post("/projections/milestones", status_code=201)
def post_projections_milestone(
    payload: MilestoneCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    m = ProjectionMilestone(
        household_id=ctx.household_id,
        title=payload.title.strip(),
        target_year=payload.target_year,
        category=payload.category,
        target_amount_minor=payload.target_amount_minor,
        impact_minor=payload.impact_minor,
        linked_person_name=payload.linked_person_name.strip() if payload.linked_person_name else None,
    )
    db.add(m)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="projections.milestone_create",
            target_type="projection_milestone",
            target_id=m.id,
            metadata_json="{}",
        )
    )
    db.commit()
    db.refresh(m)
    dto = _milestone_dto(m)
    return {**dto, "milestone": dto}


@router.patch("/projections/milestones/{milestone_id}")
def patch_projections_milestone(
    milestone_id: str,
    payload: MilestonePatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    m = db.scalar(
        select(ProjectionMilestone).where(
            and_(ProjectionMilestone.id == milestone_id, ProjectionMilestone.household_id == ctx.household_id)
        )
    )
    if m is None:
        raise ApiError("NOT_FOUND", "Milestone not found.", status_code=404)

    if payload.title is not None:
        m.title = payload.title.strip()
    if payload.target_year is not None:
        m.target_year = payload.target_year
    if payload.category is not None:
        m.category = payload.category
    if payload.target_amount_minor is not None:
        m.target_amount_minor = payload.target_amount_minor
    if payload.impact_minor is not None:
        m.impact_minor = payload.impact_minor
    if "linked_person_name" in payload.model_fields_set:
        m.linked_person_name = payload.linked_person_name.strip() if payload.linked_person_name else None

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="projection.milestone_update",
            target_type="projection_milestone",
            target_id=m.id,
            metadata_json="{}",
        )
    )
    db.commit()
    db.refresh(m)
    dto = _milestone_dto(m)
    return {**dto, "milestone": dto}


@router.delete("/projections/milestones/{milestone_id}")
def delete_projections_milestone(
    milestone_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    m = db.scalar(
        select(ProjectionMilestone).where(
            and_(ProjectionMilestone.id == milestone_id, ProjectionMilestone.household_id == ctx.household_id)
        )
    )
    if m is None:
        raise ApiError("NOT_FOUND", "Milestone not found.", status_code=404)
    db.delete(m)
    db.commit()
    return {"deleted": True}


@router.get("/projections/forecast")
def get_projections_forecast(
    scope: str = Query(default="household"),
    reinvest_dividends: bool | None = Query(default=None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return simulate_forecast(db, ctx, validate_scope(scope), reinvest_dividends=reinvest_dividends)


@router.post("/projections/simulate")
def post_projections_simulate(
    payload: SimulateRequest,
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return simulate_forecast(
        db,
        ctx,
        validate_scope(scope),
        override_inflation_bps=payload.inflation_bps,
        override_horizon_years=payload.horizon_years,
        override_accounts=[a.model_dump() for a in payload.account_assumptions] if payload.account_assumptions else None,
        override_use_cashflow_savings=payload.use_cashflow_savings,
        override_cashflow_scenario=payload.cashflow_scenario,
        override_use_unified_return=payload.use_unified_return,
        override_unified_return_bps=payload.unified_return_bps,
        override_monthly_savings_minor=payload.monthly_savings_override_minor,
        reinvest_dividends=payload.reinvest_dividends,
        benchmark_mode=payload.benchmark_mode,
    )
