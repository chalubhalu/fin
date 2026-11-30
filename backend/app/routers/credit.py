"""Multi-Bureau Credit Rating & Tradeline Linking Router (v2.22.0)."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.repository import ViewerContext, validate_scope
from app.security.auth import get_db, get_viewer_context
from app.services.credit_service import (
    add_credit_tradeline,
    create_account_from_tradeline,
    dismiss_credit_tradeline,
    get_credit_summary,
    link_credit_tradeline,
    upsert_credit_score,
)

router = APIRouter(prefix="/api/v1", tags=["credit"])


class CreditScoreCreateRequest(BaseModel):
    bureau: Literal["experian", "equifax", "transunion"]
    score: int = Field(ge=300, le=850)
    score_model: str = Field(default="FICO Score 8", max_length=64)
    as_of_date: date | None = None
    utilization_bps: int = Field(default=0, ge=0, le=10000)
    on_time_payment_bps: int = Field(default=10000, ge=0, le=10000)
    derogatory_marks: int = Field(default=0, ge=0)
    hard_inquiries: int = Field(default=0, ge=0)
    notes: str | None = Field(default=None, max_length=500)


class CreditTradelineCreateRequest(BaseModel):
    bureau: Literal["experian", "equifax", "transunion"]
    creditor_name: str = Field(min_length=1, max_length=160)
    account_type: Literal["credit_card", "mortgage", "auto_loan", "student_loan", "personal_loan", "heloc"] = "credit_card"
    last4: str | None = Field(default=None, max_length=8)
    reported_balance_minor: int = Field(default=0, ge=0)
    credit_limit_minor: int = Field(default=0, ge=0)
    status: Literal["open", "closed"] = "open"
    opened_date: date | None = None
    linked_account_id: str | None = None


class CreditTradelineLinkRequest(BaseModel):
    account_id: str = Field(min_length=1)


@router.get("/credit/summary")
def get_credit_summary_endpoint(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_credit_summary(db, ctx, validate_scope(scope))


@router.post("/credit/scores", status_code=201)
def post_credit_score_endpoint(
    payload: CreditScoreCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return upsert_credit_score(db, ctx, payload.model_dump())


@router.post("/credit/accounts", status_code=201)
def post_credit_tradeline_endpoint(
    payload: CreditTradelineCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return add_credit_tradeline(db, ctx, payload.model_dump())


@router.post("/credit/accounts/{tradeline_id}/link")
def post_credit_tradeline_link_endpoint(
    tradeline_id: str,
    payload: CreditTradelineLinkRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return link_credit_tradeline(db, ctx, tradeline_id, payload.account_id)


@router.post("/credit/accounts/{tradeline_id}/create-account", status_code=201)
async def post_credit_tradeline_create_account_endpoint(
    tradeline_id: str,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = create_account_from_tradeline(db, ctx, tradeline_id)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["accounts", "net_worth", "credit"]},
    )
    return res


@router.delete("/credit/accounts/{tradeline_id}")
def delete_credit_tradeline_endpoint(
    tradeline_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return dismiss_credit_tradeline(db, ctx, tradeline_id)
