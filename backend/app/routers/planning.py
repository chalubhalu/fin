"""Planning Router: 12-Month Calendar, Quantified Annual Goals, Insurance & Estate Readiness, and Wealth Strategies Explorer (v1.3.0)."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.repository import ViewerContext, validate_scope
from app.security.auth import get_db, get_viewer_context
from app.services.planning_service import (
    create_annual_goal,
    create_calendar_event,
    create_policy,
    delete_annual_goal,
    delete_calendar_event,
    delete_policy,
    get_annual_calendar,
    get_annual_goals,
    get_estate_readiness,
    get_wealth_strategies,
    update_annual_goal,
    update_checklist_item,
    update_policy,
    update_strategy_status,
)

router = APIRouter(prefix="/api/v1", tags=["planning"])


class CalendarEventCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    event_date: str
    category: Literal["tax", "milestone", "insurance", "compliance", "custom"] = "custom"
    amount_minor: int | None = None
    visibility: Literal["household", "private"] = "household"


class AnnualGoalCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    year: int = Field(default_factory=lambda: date.today().year, ge=2020, le=2035)
    target_minor: int = Field(ge=0)
    contributed_minor: int = Field(default=0, ge=0)
    category: Literal["retirement", "tax_reserve", "emergency_fund", "education", "custom"] = "custom"
    visibility: Literal["household", "private"] = "household"


class AnnualGoalPatchRequest(BaseModel):
    add_contribution_minor: int | None = None
    target_minor: int | None = Field(default=None, ge=0)
    contributed_minor: int | None = Field(default=None, ge=0)


class InsurancePolicyCreateRequest(BaseModel):
    policy_type: Literal["term_life", "disability", "umbrella", "health", "home_renters", "auto", "other"] = "other"
    label: str = Field(min_length=1, max_length=160)
    provider: str = Field(default="", max_length=160)
    coverage_minor: int = Field(default=0, ge=0)
    annual_premium_minor: int = Field(default=0, ge=0)
    renewal_date: str | None = None
    status: Literal["active", "renewing_soon", "coverage_gap"] = "active"
    document_id: str | None = None
    visibility: Literal["household", "private"] = "household"


class InsurancePolicyPatchRequest(BaseModel):
    policy_type: Literal["term_life", "disability", "umbrella", "health", "home_renters", "auto", "other"] | None = None
    label: str | None = Field(default=None, min_length=1, max_length=160)
    provider: str | None = Field(default=None, max_length=160)
    coverage_minor: int | None = Field(default=None, ge=0)
    annual_premium_minor: int | None = Field(default=None, ge=0)
    renewal_date: str | None = None
    status: Literal["active", "renewing_soon", "coverage_gap"] | None = None
    document_id: str | None = None


class EstateChecklistPatchRequest(BaseModel):
    status: Literal["complete", "in_progress", "missing"]
    document_id: str | None = None
    notes: str | None = Field(default=None, max_length=2000)


class StrategyStatusPatchRequest(BaseModel):
    status: Literal["recommended", "in_progress", "completed", "dismissed"]


@router.get("/calendar/annual")
def get_calendar_annual_endpoint(
    year: int = Query(default_factory=lambda: date.today().year, ge=2020, le=2035),
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_annual_calendar(db, ctx, year, scope=validate_scope(scope))


@router.post("/calendar/events", status_code=201)
def post_calendar_event_endpoint(
    payload: CalendarEventCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_calendar_event(db, ctx, **payload.model_dump())


@router.delete("/calendar/events/{event_id}")
def delete_calendar_event_endpoint(
    event_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_calendar_event(db, ctx, event_id)


@router.get("/goals/annual")
def get_goals_annual_endpoint(
    year: int = Query(default_factory=lambda: date.today().year, ge=2020, le=2035),
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_annual_goals(db, ctx, year, scope=validate_scope(scope))


@router.post("/goals/annual", status_code=201)
def post_goals_annual_endpoint(
    payload: AnnualGoalCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_annual_goal(db, ctx, **payload.model_dump())


@router.patch("/goals/annual/{goal_id}")
def patch_goals_annual_endpoint(
    goal_id: str,
    payload: AnnualGoalPatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_annual_goal(db, ctx, goal_id, **payload.model_dump())


@router.delete("/goals/annual/{goal_id}")
def delete_goals_annual_endpoint(
    goal_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_annual_goal(db, ctx, goal_id)


@router.get("/estate/readiness")
def get_estate_readiness_endpoint(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_estate_readiness(db, ctx, scope=validate_scope(scope))


@router.post("/estate/policies", status_code=201)
def post_estate_policy_endpoint(
    payload: InsurancePolicyCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_policy(db, ctx, payload.model_dump())


@router.patch("/estate/policies/{policy_id}")
def patch_estate_policy_endpoint(
    policy_id: str,
    payload: InsurancePolicyPatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_policy(db, ctx, policy_id, payload.model_dump(exclude_unset=True))


@router.delete("/estate/policies/{policy_id}")
def delete_estate_policy_endpoint(
    policy_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_policy(db, ctx, policy_id)


@router.patch("/estate/checklist/{item_key}")
def patch_estate_checklist_endpoint(
    item_key: str,
    payload: EstateChecklistPatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_checklist_item(db, ctx, item_key, **payload.model_dump())


@router.get("/strategies")
def get_strategies_endpoint(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_wealth_strategies(db, ctx, scope=validate_scope(scope))


@router.patch("/strategies/{strategy_id}")
def patch_strategy_endpoint(
    strategy_id: str,
    payload: StrategyStatusPatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_strategy_status(db, ctx, strategy_id, payload.status)
