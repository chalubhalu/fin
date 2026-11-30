"""Categorization Rules router (v0.3)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import CategorizationRule
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.rules_service import apply_rules, create_rule, preview_rule

router = APIRouter(prefix="/api/v1", tags=["rules"])


class RuleCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    priority: int = Field(default=100, ge=1, le=10000)
    match_field: str = Field(min_length=1, max_length=24)
    match_operator: str = Field(min_length=1, max_length=24)
    match_value: str = Field(min_length=1, max_length=256)
    account_id: str | None = None
    match_field_2: str | None = Field(default=None, max_length=24)
    match_operator_2: str | None = Field(default=None, max_length=24)
    match_value_2: str | None = Field(default=None, max_length=256)
    match_combinator: str | None = Field(default="AND", max_length=8)
    amount_direction: str | None = Field(default=None, max_length=16)
    assign_category_id: str | None = None
    assign_merchant_name: str | None = Field(default=None, max_length=255)
    mark_as_transfer: bool = False
    stop_processing: bool = True


class RulePatchRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    priority: int | None = Field(default=None, ge=1, le=10000)
    is_active: bool | None = None
    stop_processing: bool | None = None
    assign_category_id: str | None = None
    assign_merchant_name: str | None = Field(default=None, max_length=255)
    mark_as_transfer: bool | None = None


class RuleReorderRequest(BaseModel):
    rule_ids: list[str] = Field(min_length=1, max_length=500)


class RuleApplyRequest(BaseModel):
    dry_run: bool = False
    rule_id: str | None = None


class RulePreviewRequest(BaseModel):
    match_field: str = Field(min_length=1, max_length=24)
    match_operator: str = Field(min_length=1, max_length=24)
    match_value: str = Field(min_length=1, max_length=256)
    account_id: str | None = None
    match_field_2: str | None = Field(default=None, max_length=24)
    match_operator_2: str | None = Field(default=None, max_length=24)
    match_value_2: str | None = Field(default=None, max_length=256)
    match_combinator: str | None = Field(default="AND", max_length=8)
    amount_direction: str | None = Field(default=None, max_length=16)
    assign_category_id: str | None = None
    assign_merchant_name: str | None = Field(default=None, max_length=255)
    mark_as_transfer: bool = False


def _rule_dto(r: CategorizationRule) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "priority": r.priority,
        "match_field": r.match_field,
        "match_operator": r.match_operator,
        "match_value": r.match_value,
        "account_id": r.account_id,
        "match_field_2": r.match_field_2,
        "match_operator_2": r.match_operator_2,
        "match_value_2": r.match_value_2,
        "match_combinator": r.match_combinator,
        "amount_direction": r.amount_direction,
        "assign_category_id": r.assign_category_id,
        "assign_merchant_name": r.assign_merchant_name,
        "mark_as_transfer": r.mark_as_transfer,
        "stop_processing": bool(getattr(r, "stop_processing", True)),
        "is_active": r.is_active,
    }


@router.get("/rules")
def get_rules(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rules = list(
        db.scalars(
            select(CategorizationRule)
            .where(CategorizationRule.household_id == ctx.household_id)
            .order_by(CategorizationRule.priority.asc(), CategorizationRule.created_at.asc())
        )
    )
    return {"rules": [_rule_dto(r) for r in rules]}


@router.post("/rules", status_code=201)
def post_rule(
    payload: RuleCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rule = create_rule(
        db,
        ctx,
        name=payload.name,
        priority=payload.priority,
        match_field=payload.match_field,
        match_operator=payload.match_operator,
        match_value=payload.match_value,
        assign_category_id=payload.assign_category_id,
        assign_merchant_name=payload.assign_merchant_name,
        mark_as_transfer=payload.mark_as_transfer,
        account_id=payload.account_id,
        match_field_2=payload.match_field_2,
        match_operator_2=payload.match_operator_2,
        match_value_2=payload.match_value_2,
        match_combinator=payload.match_combinator or "AND",
        amount_direction=payload.amount_direction,
        stop_processing=payload.stop_processing,
    )
    return _rule_dto(rule)


@router.put("/rules/reorder")
def put_rules_reorder(
    payload: RuleReorderRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rules = list(
        db.scalars(select(CategorizationRule).where(CategorizationRule.household_id == ctx.household_id))
    )
    by_id = {r.id: r for r in rules}
    prio = 10
    seen: set[str] = set()
    for rid in payload.rule_ids:
        r = by_id.get(rid)
        if r is not None and rid not in seen:
            r.priority = prio
            prio += 10
            seen.add(rid)
    for r in sorted(rules, key=lambda item: (item.priority, item.created_at)):
        if r.id not in seen:
            r.priority = prio
            prio += 10
    db.commit()
    ordered = list(
        db.scalars(
            select(CategorizationRule)
            .where(CategorizationRule.household_id == ctx.household_id)
            .order_by(CategorizationRule.priority.asc(), CategorizationRule.created_at.asc())
        )
    )
    return {"rules": [_rule_dto(r) for r in ordered]}


@router.patch("/rules/{rule_id}")
def patch_rule(
    rule_id: str,
    payload: RulePatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rule = db.scalar(
        select(CategorizationRule).where(
            and_(CategorizationRule.id == rule_id, CategorizationRule.household_id == ctx.household_id)
        )
    )
    if rule is None:
        raise ApiError("NOT_FOUND", "Rule not found", status_code=404)
    if payload.name is not None:
        rule.name = payload.name.strip()
    if payload.priority is not None:
        rule.priority = payload.priority
    if payload.is_active is not None:
        rule.is_active = payload.is_active
    if payload.stop_processing is not None:
        rule.stop_processing = payload.stop_processing
    if payload.assign_category_id is not None:
        rule.assign_category_id = payload.assign_category_id
    if payload.assign_merchant_name is not None:
        rule.assign_merchant_name = payload.assign_merchant_name.strip() or None
    if payload.mark_as_transfer is not None:
        rule.mark_as_transfer = payload.mark_as_transfer
    db.commit()
    db.refresh(rule)
    return _rule_dto(rule)


@router.delete("/rules/{rule_id}")
def delete_rule(
    rule_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    rule = db.scalar(
        select(CategorizationRule).where(
            and_(CategorizationRule.id == rule_id, CategorizationRule.household_id == ctx.household_id)
        )
    )
    if rule is None:
        raise ApiError("NOT_FOUND", "Rule not found", status_code=404)
    db.delete(rule)
    db.commit()
    return {"deleted": True}


@router.post("/rules/apply")
def post_rules_apply(
    payload: RuleApplyRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return apply_rules(db, ctx, dry_run=payload.dry_run, rule_id=payload.rule_id)


@router.post("/rules/preview")
def post_rules_preview(
    payload: RulePreviewRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return preview_rule(
        db,
        ctx,
        match_field=payload.match_field,
        match_operator=payload.match_operator,
        match_value=payload.match_value,
        assign_category_id=payload.assign_category_id,
        assign_merchant_name=payload.assign_merchant_name,
        mark_as_transfer=payload.mark_as_transfer,
        account_id=payload.account_id,
        match_field_2=payload.match_field_2,
        match_operator_2=payload.match_operator_2,
        match_value_2=payload.match_value_2,
        match_combinator=payload.match_combinator or "AND",
        amount_direction=payload.amount_direction,
    )
