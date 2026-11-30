"""Monarch-style Flex Budgeting router (v0.3)."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.repository import ViewerContext, validate_scope
from app.security.auth import get_db, get_viewer_context
from app.services.budget_service import get_flex_budget, upsert_flex_budget

router = APIRouter(prefix="/api/v1", tags=["budgets"])


class BucketTargetInput(BaseModel):
    target_minor: int = Field(ge=0)


class CategoryMappingInput(BaseModel):
    category_id: str
    bucket: str
    target_minor: int = Field(ge=0, default=0)


class FlexBudgetPutRequest(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    expected_income_minor: int = Field(ge=0)
    buckets: dict[str, BucketTargetInput]
    category_mappings: list[CategoryMappingInput] = Field(default_factory=list)


@router.get("/budgets/flex")
def get_budgets_flex(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m")),
    scope: str = Query(default="household"),
    period: Literal["monthly", "quarterly", "annual"] = Query(default="monthly"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    return get_flex_budget(db, ctx, valid_scope, month, period=period)


@router.put("/budgets/flex")
def put_budgets_flex(
    payload: FlexBudgetPutRequest,
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    return upsert_flex_budget(
        db,
        ctx,
        valid_scope,
        month=payload.month,
        expected_income_minor=payload.expected_income_minor,
        buckets={k: {"target_minor": v.target_minor} for k, v in payload.buckets.items()},
        category_mappings=[m.model_dump() for m in payload.category_mappings],
    )
