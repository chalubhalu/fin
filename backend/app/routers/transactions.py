"""Transactions, categories, transfer matching, and cashflow summary endpoints."""

from __future__ import annotations

from datetime import date

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, Category, Transaction
from app.db.repository import (
    ViewerContext,
    get_visible_transaction_or_404,
    scoped_accounts_stmt,
    validate_scope,
)
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.portfolio_math import (
    _resolve_cashflow_window,
    compute_cashflow_audit,
    compute_cashflow_summary,
    compute_ledger_network,
)
from app.services.transfer_matcher import deduplicate_transactions, match_internal_transfers

router = APIRouter(prefix="/api/v1", tags=["transactions"])


class TransactionPatch(BaseModel):
    category_id: str | None = None
    merchant_normalized: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)
    is_excluded_from_cashflow: bool | None = None
    is_internal_transfer: bool | None = None
    is_reviewed: bool | None = None


def _tx_dto(tx: Transaction, acc: Account | None = None) -> dict:
    return {
        "id": tx.id,
        "account_id": tx.account_id,
        "account_name": acc.name if acc else None,
        "account_mask_last4": acc.mask_last4 if acc else None,
        "institution_id": acc.institution_id if acc else None,
        "account_logo_data_url": acc.logo_data_url if acc else None,
        "posted_date": tx.posted_date.isoformat(),
        "amount_minor": tx.amount_minor,
        "currency": tx.currency,
        "status": tx.status,
        "merchant_raw": tx.merchant_raw,
        "merchant_normalized": tx.merchant_normalized,
        "description_raw": tx.description_raw,
        "category_id": tx.category_id,
        "is_internal_transfer": tx.is_internal_transfer,
        "is_excluded_from_cashflow": tx.is_excluded_from_cashflow,
        "is_reviewed": tx.is_reviewed,
        "notes": tx.notes,
        "import_batch_id": tx.import_batch_id,
    }


@router.get("/transactions")
def get_transactions(
    scope: str = Query(default="household"),
    account_id: str | None = Query(default=None),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    category_id: str | None = Query(default=None),
    category_ids: str | None = Query(default=None),
    tx_ids: str | None = Query(default=None),
    include_transfers: bool | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    accounts = list(db.scalars(scoped_accounts_stmt(ctx, valid_scope)))
    acc_ids = [a.id for a in accounts if not account_id or a.id == account_id]
    if not acc_ids:
        return {"items": [], "total": 0}

    conds = [Transaction.account_id.in_(acc_ids), Transaction.status != "removed"]
    if date_from is not None:
        conds.append(Transaction.posted_date >= date_from)
    if date_to is not None:
        conds.append(Transaction.posted_date <= date_to)
    if category_id is not None:
        conds.append(Transaction.category_id == category_id)
    if category_ids is not None:
        raw_cids = [c.strip() for c in category_ids.split(",") if c.strip()]
        if raw_cids:
            has_uncat = "__uncategorized__" in raw_cids
            real_cids = [c for c in raw_cids if c != "__uncategorized__"]
            if has_uncat and real_cids:
                conds.append(or_(Transaction.category_id.in_(real_cids), Transaction.category_id.is_(None)))
            elif has_uncat:
                conds.append(Transaction.category_id.is_(None))
            else:
                conds.append(Transaction.category_id.in_(real_cids))
    if tx_ids is not None:
        raw_tids = [t.strip() for t in tx_ids.split(",") if t.strip()][:200]
        if raw_tids:
            conds.append(Transaction.id.in_(raw_tids))
        else:
            return {"items": [], "total": 0}
    if include_transfers is False:
        conds.append(Transaction.is_internal_transfer.is_(False))
    if search:
        term = f"%{search.strip()}%"
        conds.append(or_(Transaction.merchant_normalized.ilike(term), Transaction.description_raw.ilike(term)))

    total = db.scalar(select(func.count(Transaction.id)).where(and_(*conds))) or 0
    rows = list(
        db.scalars(
            select(Transaction)
            .where(and_(*conds))
            .order_by(Transaction.posted_date.desc(), Transaction.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    acc_map = {a.id: a for a in accounts}
    return {"items": [_tx_dto(tx, acc_map.get(tx.account_id)) for tx in rows], "total": total}


@router.patch("/transactions/{tx_id}")
def patch_transaction(
    tx_id: str,
    payload: TransactionPatch,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    tx = get_visible_transaction_or_404(db, ctx, tx_id)
    if payload.category_id is not None:
        cat = db.scalar(
            select(Category).where(and_(Category.id == payload.category_id, Category.household_id == ctx.household_id))
        )
        if cat is None:
            raise ApiError("NOT_FOUND", "Category not found", status_code=404)
        tx.category_id = cat.id
        if (
            cat.group_type == "transfer"
            and cat.name.strip().lower() in ("transfer", "internal transfer", "credit card payment")
            and payload.is_internal_transfer is None
        ):
            tx.is_internal_transfer = True
            tx.is_excluded_from_cashflow = True
        elif cat.group_type in ("expense", "income"):
            if payload.is_internal_transfer is None:
                tx.is_internal_transfer = False
            if payload.is_excluded_from_cashflow is None:
                tx.is_excluded_from_cashflow = False
    if payload.merchant_normalized is not None:
        tx.merchant_normalized = payload.merchant_normalized.strip()
    if payload.notes is not None:
        tx.notes = payload.notes
    if payload.is_excluded_from_cashflow is not None:
        tx.is_excluded_from_cashflow = payload.is_excluded_from_cashflow
    if payload.is_internal_transfer is not None:
        tx.is_internal_transfer = payload.is_internal_transfer
    if payload.is_reviewed is not None:
        tx.is_reviewed = payload.is_reviewed
    db.commit()
    db.refresh(tx)
    return _tx_dto(tx, db.get(Account, tx.account_id))


@router.get("/categories")
def get_categories(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    cats = list(db.scalars(select(Category).where(Category.household_id == ctx.household_id).order_by(Category.name.asc())))
    return {
        "categories": [
            {"id": c.id, "name": c.name, "group_type": c.group_type, "color": c.color, "is_system": c.is_system}
            for c in cats
        ]
    }


@router.post("/transactions/match-transfers")
def post_match_transfers(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    removed_duplicates = deduplicate_transactions(db, ctx)
    matched_pairs = match_internal_transfers(db, ctx)
    return {"matched_pairs": matched_pairs, "removed_duplicates": removed_duplicates}


@router.post("/transactions/deduplicate")
def post_deduplicate_transactions(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    removed_duplicates = deduplicate_transactions(db, ctx)
    return {"removed_duplicates": removed_duplicates}


@router.get("/cashflow/summary")
def get_cashflow_summary(
    scope: str = Query(default="household"),
    month: str = Query(default="2026-01"),
    months: int | None = Query(default=None, ge=1, le=24),
    include_transfers: bool = Query(default=False),
    source: Literal["auto", "actuals", "plan"] = Query(default="auto"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    try:
        return compute_cashflow_summary(
            db,
            ctx,
            valid_scope,
            month,
            months=months,
            include_transfers=include_transfers,
            source=source,
        )
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", str(exc), status_code=422)


@router.get("/cashflow/audit")
def get_cashflow_audit(
    scope: str = Query(default="household"),
    month: str = Query(default="2026-01"),
    months: int = Query(default=1, ge=1, le=24),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    try:
        return compute_cashflow_audit(db, ctx, valid_scope, month, months=months)
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", str(exc), status_code=422)


@router.get("/cashflow/ledger-network")
def get_cashflow_ledger_network(
    scope: str = Query(default="household"),
    month: str = Query(default="2026-01"),
    months: int | None = Query(default=1, ge=1, le=24),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    try:
        start, end = _resolve_cashflow_window(month, months)
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", str(exc), status_code=422)
    return compute_ledger_network(db, ctx, valid_scope, start, end)
