"""Transactions, categories, transfer matching, and cashflow summary endpoints."""

from __future__ import annotations

from datetime import date
import json
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, update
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
from app.services.bayes_categorizer import (
    auto_categorize_transactions,
    suggest_categories_for_uncategorized,
)
from app.services.pdf_parser import MAX_PDF_BYTES
from app.services.portfolio_math import (
    _resolve_cashflow_window,
    compute_cashflow_audit,
    compute_cashflow_summary,
    compute_ledger_network,
)
from app.services.rag_service import get_visible_document_or_404, register_vault_document
from app.services.transfer_matcher import deduplicate_transactions, match_internal_transfers

router = APIRouter(prefix="/api/v1", tags=["transactions"])


class TransactionPatch(BaseModel):
    category_id: str | None = None
    merchant_normalized: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)
    is_excluded_from_cashflow: bool | None = None
    is_internal_transfer: bool | None = None
    is_reviewed: bool | None = None
    tags: list[str] | None = None
    receipt_document_id: str | None = None


class AutoCategorizeRequest(BaseModel):
    scope: Literal["household", "mine", "partner"] = "household"
    min_confidence_bps: int = Field(default=7500, ge=1000, le=10000)
    dry_run: bool = False


class SplitItemInput(BaseModel):
    amount_minor: int
    category_id: str | None = None
    notes: str | None = Field(default=None, max_length=2000)
    tags: list[str] | None = None


class TransactionSplitRequest(BaseModel):
    splits: list[SplitItemInput] = Field(min_length=2, max_length=50)


class TransactionBulkRequest(BaseModel):
    tx_ids: list[str] = Field(min_length=1, max_length=500)
    category_id: str | None = None
    add_tags: list[str] | None = None
    remove_tags: list[str] | None = None
    is_excluded_from_cashflow: bool | None = None
    is_reviewed: bool | None = None


class CategoryCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    group_type: Literal["expense", "income", "transfer"] = "expense"
    color: str = Field(default="#64748B", max_length=16)


class CategoryPatchRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    group_type: Literal["expense", "income", "transfer"] | None = None
    color: str | None = Field(default=None, max_length=16)


def _parse_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(t).strip() for t in parsed if str(t).strip()]
    except Exception:
        pass
    return []


def _clean_tags(tags: list[str] | None) -> list[str]:
    if not tags:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for t in tags:
        s = str(t).strip()[:40]
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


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
        "parent_transaction_id": getattr(tx, "parent_transaction_id", None),
        "tags": _parse_tags(getattr(tx, "tags_json", "[]")),
        "receipt_document_id": getattr(tx, "receipt_document_id", None),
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
    tag: str | None = Query(default=None),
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

    conds = [Transaction.account_id.in_(acc_ids), Transaction.status.notin_(("removed", "split_parent"))]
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
    if tag and tag.strip():
        conds.append(Transaction.tags_json.ilike(f'%"{tag.strip()}"%'))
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


@router.get("/transactions/suggest-categories")
def get_suggest_categories(
    scope: str = Query(default="household"),
    limit: int = Query(default=100, ge=1, le=500),
    min_confidence_bps: int = Query(default=6500, ge=1000, le=10000),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    suggestions = suggest_categories_for_uncategorized(
        db,
        ctx,
        valid_scope,
        limit=limit,
        min_confidence_bps=min_confidence_bps,
    )
    return {"suggestions": suggestions}


@router.post("/transactions/auto-categorize")
def post_auto_categorize(
    payload: AutoCategorizeRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return auto_categorize_transactions(
        db,
        ctx,
        payload.scope,
        min_confidence_bps=payload.min_confidence_bps,
        dry_run=payload.dry_run,
    )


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
    if payload.tags is not None:
        tx.tags_json = json.dumps(_clean_tags(payload.tags))
    if payload.receipt_document_id is not None:
        if payload.receipt_document_id == "":
            tx.receipt_document_id = None
        else:
            doc = get_visible_document_or_404(db, ctx, payload.receipt_document_id)
            tx.receipt_document_id = doc.id
    db.commit()
    db.refresh(tx)
    return _tx_dto(tx, db.get(Account, tx.account_id))


@router.post("/transactions/{tx_id}/receipt")
async def attach_transaction_receipt(
    tx_id: str,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tx = get_visible_transaction_or_404(db, ctx, tx_id)
    ct = (request.headers.get("content-type") or "").lower()
    if "application/json" in ct:
        body = await request.json()
        doc_id = str((body or {}).get("document_id") or "").strip()
        if not doc_id:
            raise ApiError("VALIDATION_ERROR", "document_id is required.", status_code=422)
        doc = get_visible_document_or_404(db, ctx, doc_id)
        tx.receipt_document_id = doc.id
        db.commit()
        db.refresh(tx)
        return {"transaction": _tx_dto(tx, db.get(Account, tx.account_id)), "receipt_document_id": doc.id}

    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read"):
        raise ApiError("VALIDATION_ERROR", "Receipt file or document_id is required.", status_code=422)
    content = await upload.read(MAX_PDF_BYTES + 1)
    if len(content) > MAX_PDF_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "Receipt exceeds 10 MB limit.", status_code=413)
    filename = getattr(upload, "filename", None) or "receipt.pdf"
    merchant_lbl = tx.merchant_normalized or tx.merchant_raw or "Merchant"
    res = register_vault_document(
        db,
        ctx,
        filename=filename,
        content_bytes=content,
        category="other",
        title=f"Receipt — {merchant_lbl} ({tx.posted_date.isoformat()})",
        document_date=tx.posted_date.isoformat(),
        auto_route=False,
        allow_new_version=True,
    )
    doc_id = res["id"]
    tx.receipt_document_id = doc_id
    db.commit()
    db.refresh(tx)
    return {"transaction": _tx_dto(tx, db.get(Account, tx.account_id)), "receipt_document_id": doc_id}


@router.delete("/transactions/{tx_id}/receipt")
def detach_transaction_receipt(
    tx_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tx = get_visible_transaction_or_404(db, ctx, tx_id)
    tx.receipt_document_id = None
    db.commit()
    db.refresh(tx)
    return {"transaction": _tx_dto(tx, db.get(Account, tx.account_id)), "receipt_document_id": None}


@router.post("/transactions/{tx_id}/split")
def split_transaction(
    tx_id: str,
    payload: TransactionSplitRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    parent = get_visible_transaction_or_404(db, ctx, tx_id)
    if parent.parent_transaction_id is not None:
        raise ApiError("VALIDATION_ERROR", "Cannot split a child split transaction.", status_code=422)
    if parent.status == "split_parent":
        raise ApiError("VALIDATION_ERROR", "Transaction is already split.", status_code=422)
    if parent.amount_minor == 0:
        raise ApiError("VALIDATION_ERROR", "Cannot split a zero-amount transaction.", status_code=422)

    parent_sign = 1 if parent.amount_minor > 0 else -1
    total_split = 0
    for idx, item in enumerate(payload.splits):
        if item.amount_minor == 0:
            raise ApiError("VALIDATION_ERROR", f"Split #{idx + 1} must be non-zero.", status_code=422)
        if (1 if item.amount_minor > 0 else -1) != parent_sign:
            raise ApiError("VALIDATION_ERROR", f"Split #{idx + 1} must have the same sign as the parent transaction.", status_code=422)
        if item.category_id is not None:
            cat = db.scalar(
                select(Category).where(and_(Category.id == item.category_id, Category.household_id == ctx.household_id))
            )
            if cat is None:
                raise ApiError("NOT_FOUND", "Split category not found.", status_code=404)
        total_split += item.amount_minor

    if total_split != parent.amount_minor:
        raise ApiError(
            "VALIDATION_ERROR",
            f"Split amounts ({total_split}) must equal parent amount ({parent.amount_minor}) to the exact cent.",
            status_code=422,
        )

    parent.status = "split_parent"
    parent.is_excluded_from_cashflow = True
    acc = db.get(Account, parent.account_id)
    created_children: list[Transaction] = []
    for idx, item in enumerate(payload.splits):
        child_tags = _clean_tags(item.tags if item.tags is not None else _parse_tags(parent.tags_json))
        child = Transaction(
            household_id=parent.household_id,
            account_id=parent.account_id,
            external_tx_id=None,
            idempotency_fingerprint=f"{parent.idempotency_fingerprint}:split:{idx}:{secrets.token_hex(4)}",
            posted_date=parent.posted_date,
            amount_minor=item.amount_minor,
            currency=parent.currency,
            status="posted",
            merchant_raw=parent.merchant_raw,
            merchant_normalized=parent.merchant_normalized,
            description_raw=parent.description_raw,
            category_id=item.category_id if item.category_id is not None else parent.category_id,
            is_internal_transfer=False,
            is_excluded_from_cashflow=False,
            is_quarantined=parent.is_quarantined,
            is_reviewed=True,
            notes=item.notes if item.notes is not None else parent.notes,
            parent_transaction_id=parent.id,
            tags_json=json.dumps(child_tags),
            import_batch_id=parent.import_batch_id,
        )
        db.add(child)
        created_children.append(child)

    db.commit()
    for ch in created_children:
        db.refresh(ch)
    return {"parent_id": parent.id, "splits": [_tx_dto(ch, acc) for ch in created_children]}


@router.delete("/transactions/{tx_id}/split")
def unsplit_transaction(
    tx_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = get_visible_transaction_or_404(db, ctx, tx_id)
    parent = (
        get_visible_transaction_or_404(db, ctx, target.parent_transaction_id)
        if target.parent_transaction_id is not None
        else target
    )
    if parent.status != "split_parent":
        raise ApiError("VALIDATION_ERROR", "Transaction is not split.", status_code=422)

    children = list(db.scalars(select(Transaction).where(Transaction.parent_transaction_id == parent.id)))
    for ch in children:
        db.delete(ch)
    parent.status = "posted"
    parent.is_excluded_from_cashflow = False
    db.commit()
    db.refresh(parent)
    return {"restored": _tx_dto(parent, db.get(Account, parent.account_id)), "deleted_splits": len(children)}


@router.post("/transactions/bulk")
def bulk_update_transactions(
    payload: TransactionBulkRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    unique_ids = list(dict.fromkeys(payload.tx_ids))
    visible_acc_ids = [a.id for a in db.scalars(scoped_accounts_stmt(ctx, "household"))]
    if not visible_acc_ids:
        raise ApiError("NOT_FOUND", "One or more transactions not found.", status_code=404)

    txs = list(
        db.scalars(
            select(Transaction).where(
                and_(
                    Transaction.id.in_(unique_ids),
                    Transaction.account_id.in_(visible_acc_ids),
                    Transaction.status.notin_(("removed", "split_parent")),
                )
            )
        )
    )
    if len(txs) != len(unique_ids):
        raise ApiError("NOT_FOUND", "One or more transactions not found or not visible.", status_code=404)

    cat: Category | None = None
    if payload.category_id is not None:
        cat = db.scalar(
            select(Category).where(and_(Category.id == payload.category_id, Category.household_id == ctx.household_id))
        )
        if cat is None:
            raise ApiError("NOT_FOUND", "Category not found.", status_code=404)

    add_tags = _clean_tags(payload.add_tags)
    remove_set = {t.lower() for t in _clean_tags(payload.remove_tags)}

    for tx in txs:
        if cat is not None:
            tx.category_id = cat.id
            if cat.group_type in ("expense", "income") and payload.is_excluded_from_cashflow is None:
                tx.is_internal_transfer = False
                tx.is_excluded_from_cashflow = False
        if payload.is_excluded_from_cashflow is not None:
            tx.is_excluded_from_cashflow = payload.is_excluded_from_cashflow
        if payload.is_reviewed is not None:
            tx.is_reviewed = payload.is_reviewed
        if add_tags or remove_set:
            curr = [t for t in _parse_tags(tx.tags_json) if t.lower() not in remove_set]
            merged = _clean_tags(curr + add_tags)
            tx.tags_json = json.dumps(merged)

    db.commit()
    return {"updated_count": len(txs)}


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


@router.post("/categories", status_code=201)
def create_category(
    payload: CategoryCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    clean_name = payload.name.strip()
    existing = db.scalar(
        select(Category).where(and_(Category.household_id == ctx.household_id, func.lower(Category.name) == clean_name.lower()))
    )
    if existing is not None:
        raise ApiError("CONFLICT", f"Category '{clean_name}' already exists.", status_code=409)
    cat = Category(
        household_id=ctx.household_id,
        name=clean_name,
        group_type=payload.group_type,
        color=payload.color.strip() or "#64748B",
        is_system=False,
    )
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "group_type": cat.group_type, "color": cat.color, "is_system": cat.is_system}


@router.patch("/categories/{cat_id}")
def patch_category(
    cat_id: str,
    payload: CategoryPatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cat = db.scalar(select(Category).where(and_(Category.id == cat_id, Category.household_id == ctx.household_id)))
    if cat is None:
        raise ApiError("NOT_FOUND", "Category not found.", status_code=404)
    if payload.name is not None:
        cat.name = payload.name.strip()
    if payload.group_type is not None:
        cat.group_type = payload.group_type
    if payload.color is not None:
        cat.color = payload.color.strip() or cat.color
    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "group_type": cat.group_type, "color": cat.color, "is_system": cat.is_system}


@router.delete("/categories/{cat_id}")
def delete_category(
    cat_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cat = db.scalar(select(Category).where(and_(Category.id == cat_id, Category.household_id == ctx.household_id)))
    if cat is None:
        raise ApiError("NOT_FOUND", "Category not found.", status_code=404)
    res = db.execute(
        update(Transaction)
        .where(and_(Transaction.household_id == ctx.household_id, Transaction.category_id == cat.id))
        .values(category_id=None)
    )
    db.delete(cat)
    db.commit()
    return {"deleted": True, "cleared_transactions": int(res.rowcount or 0)}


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
