"""Structured Cashflow Modeler Router (v0.11.0)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.repository import ViewerContext, validate_scope
from app.security.auth import get_db, get_viewer_context
from app.services.cashflow_service import (
    get_actuals_suggestion,
    get_cashflow_model,
    get_recurring_streams,
    get_ytd_paystub_model_breakdown,
    update_cashflow_model,
)

router = APIRouter(prefix="/api/v1", tags=["cashflow"])


class IncomeStreamIn(BaseModel):
    id: str | None = None
    name: str
    owner_user_id: str | None = None
    cadence: Literal["monthly", "biweekly", "semi_monthly", "annual"] = "monthly"
    amount_minor: int = Field(ge=0)
    is_pretax: bool = False
    gross_monthly_minor: int | None = Field(default=None, ge=0)
    effective_tax_bps: int | None = Field(default=None, ge=0, le=9000)
    pretax_deductions_monthly_minor: int = Field(default=0, ge=0)
    source_document_id: str | None = None
    source_document_title: str | None = None
    is_overridden: bool = False


class InvestmentAllocationIn(BaseModel):
    id: str | None = None
    label: str
    target_account_id: str | None = None
    account_name: str | None = None
    monthly_amount_minor: int = Field(ge=0)
    source: Literal["post_tax_surplus", "payroll_pretax", "payroll_aftertax", "employer_match", "payroll_rsu"] = "post_tax_surplus"
    source_document_id: str | None = None
    source_document_title: str | None = None
    is_overridden: bool = False


class FixedExpenseIn(BaseModel):
    id: str | None = None
    name: str
    category: str = "Housing"
    monthly_amount_minor: int = Field(ge=0)


class EverydayCategoryIn(BaseModel):
    name: str
    low_minor: int = Field(ge=0)
    typical_minor: int = Field(ge=0)
    high_minor: int = Field(ge=0)


class EverydayExpensesIn(BaseModel):
    low_minor: int = Field(ge=0)
    typical_minor: int = Field(ge=0)
    high_minor: int = Field(ge=0)
    categories: list[EverydayCategoryIn] = []


class SporadicBucketIn(BaseModel):
    id: str | None = None
    name: str
    annual_amount_minor: int = Field(ge=0)


class CashflowModelUpdateRequest(BaseModel):
    income_streams: list[IncomeStreamIn] = []
    fixed_expenses: list[FixedExpenseIn] = []
    everyday_expenses: EverydayExpensesIn = EverydayExpensesIn(low_minor=0, typical_minor=0, high_minor=0)
    sporadic_buckets: list[SporadicBucketIn] = []
    investment_allocations: list[InvestmentAllocationIn] = []


@router.get("/cashflow/model")
def get_cashflow_model_endpoint(
    scope: Literal["household", "mine", "partner"] = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    return get_cashflow_model(db, ctx, scope=scope)


@router.put("/cashflow/model")
def put_cashflow_model_endpoint(
    payload: CashflowModelUpdateRequest,
    scope: Literal["household", "mine", "partner"] = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    return update_cashflow_model(db, ctx, payload.model_dump(), scope=scope)


@router.get("/cashflow/actuals-suggestion")
def get_cashflow_actuals_suggestion_endpoint(
    scope: Literal["household", "mine", "partner"] = Query(default="household"),
    months: int = Query(default=6, ge=1, le=24),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    return get_actuals_suggestion(db, ctx, scope=validate_scope(scope), months=months)


@router.get("/cashflow/recurring")
def get_cashflow_recurring_endpoint(
    scope: Literal["household", "mine", "partner"] = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    return get_recurring_streams(db, ctx, scope=validate_scope(scope))


@router.get("/cashflow/ytd-model-suggestions")
def get_cashflow_ytd_model_suggestions_endpoint(
    scope: Literal["household", "mine", "partner"] = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    return get_ytd_paystub_model_breakdown(db, ctx, scope=validate_scope(scope))
