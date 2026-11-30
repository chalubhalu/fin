"""Multi-Bureau Credit Rating & Tradeline Linking Service (v2.22.0)."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, AuditLog, CreditReportAccount, CreditScoreRecord
from app.db.repository import ScopeType, ViewerContext, scoped_accounts_stmt
from app.errors import ApiError

VALID_BUREAUS = ("experian", "equifax", "transunion")
VALID_TRADELINE_TYPES = ("credit_card", "mortgage", "auto_loan", "student_loan", "personal_loan", "heloc")


def _score_tier(score: int) -> str:
    if score >= 800:
        return "Exceptional"
    if score >= 740:
        return "Very Good"
    if score >= 670:
        return "Good"
    if score >= 580:
        return "Fair"
    return "Poor"


def _score_dto(rec: CreditScoreRecord) -> dict[str, Any]:
    return {
        "id": rec.id,
        "household_id": rec.household_id,
        "user_id": rec.user_id,
        "bureau": rec.bureau,
        "score": rec.score,
        "score_tier": _score_tier(rec.score),
        "score_model": rec.score_model,
        "as_of_date": rec.as_of_date.isoformat(),
        "utilization_bps": rec.utilization_bps,
        "on_time_payment_bps": rec.on_time_payment_bps,
        "derogatory_marks": rec.derogatory_marks,
        "hard_inquiries": rec.hard_inquiries,
        "notes": rec.notes,
        "created_at": rec.created_at,
    }


def _suggest_account_match(
    tradeline: CreditReportAccount,
    accounts: list[Account],
) -> tuple[str | None, str | None, str | None]:
    if tradeline.linked_account_id:
        acc = next((a for a in accounts if a.id == tradeline.linked_account_id), None)
        return (acc.id, acc.name, "linked") if acc else (tradeline.linked_account_id, None, "linked")

    tl_last4 = (tradeline.last4 or "").strip()
    if len(tl_last4) == 4:
        for acc in accounts:
            if (acc.mask_last4 or "").strip() == tl_last4:
                return acc.id, acc.name, "high"

    cred_tokens = [tok for tok in tradeline.creditor_name.lower().split() if len(tok) >= 4]
    if cred_tokens:
        for acc in accounts:
            hay = f"{acc.name or ''} {acc.institution_id or ''} {acc.custom_institution_name or ''}".lower()
            if any(tok in hay for tok in cred_tokens):
                return acc.id, acc.name, "medium"

    return None, None, None


def _tradeline_dto(rec: CreditReportAccount, accounts: list[Account]) -> dict[str, Any]:
    sug_id, sug_name, conf = _suggest_account_match(rec, accounts)
    linked_acc = next((a for a in accounts if a.id == rec.linked_account_id), None) if rec.linked_account_id else None
    return {
        "id": rec.id,
        "household_id": rec.household_id,
        "user_id": rec.user_id,
        "bureau": rec.bureau,
        "creditor_name": rec.creditor_name,
        "account_type": rec.account_type,
        "last4": rec.last4,
        "reported_balance_minor": rec.reported_balance_minor,
        "credit_limit_minor": rec.credit_limit_minor,
        "status": rec.status,
        "opened_date": rec.opened_date.isoformat() if rec.opened_date else None,
        "linked_account_id": rec.linked_account_id,
        "linked_account_name": linked_acc.name if linked_acc else None,
        "suggested_account_id": sug_id,
        "suggested_account_name": sug_name,
        "match_confidence": conf,
        "dismissed_as_duplicate": bool(rec.dismissed_as_duplicate),
        "created_at": rec.created_at,
    }


def get_credit_summary(db: Session, ctx: ViewerContext, scope: ScopeType = "household") -> dict[str, Any]:
    score_stmt = select(CreditScoreRecord).where(CreditScoreRecord.household_id == ctx.household_id)
    tl_stmt = select(CreditReportAccount).where(
        and_(
            CreditReportAccount.household_id == ctx.household_id,
            CreditReportAccount.dismissed_as_duplicate.is_(False),
        )
    )
    if scope == "mine":
        score_stmt = score_stmt.where(CreditScoreRecord.user_id == ctx.user_id)
        tl_stmt = tl_stmt.where(CreditReportAccount.user_id == ctx.user_id)
    elif scope == "partner":
        score_stmt = score_stmt.where(CreditScoreRecord.user_id != ctx.user_id)
        tl_stmt = tl_stmt.where(CreditReportAccount.user_id != ctx.user_id)

    scores = list(db.scalars(score_stmt.order_by(CreditScoreRecord.as_of_date.desc(), CreditScoreRecord.created_at.desc())))
    latest_by_bureau: dict[str, dict[str, Any]] = {}
    for s in scores:
        if s.bureau not in latest_by_bureau:
            latest_by_bureau[s.bureau] = _score_dto(s)

    latest_vals = [b["score"] for b in latest_by_bureau.values()]
    composite_score = (
        int((Decimal(sum(latest_vals)) / Decimal(len(latest_vals))).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if latest_vals
        else None
    )

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    tradelines_raw = list(db.scalars(tl_stmt.order_by(CreditReportAccount.created_at.desc())))
    tradelines = [_tradeline_dto(t, accounts) for t in tradelines_raw]
    unlinked_count = sum(1 for t in tradelines if not t["linked_account_id"] and t["status"] == "open")

    return {
        "scope": scope,
        "composite_score": composite_score,
        "composite_tier": _score_tier(composite_score) if composite_score is not None else None,
        "latest_by_bureau": latest_by_bureau,
        "score_history": [_score_dto(s) for s in scores],
        "tradelines": tradelines,
        "unlinked_count": unlinked_count,
    }


def upsert_credit_score(db: Session, ctx: ViewerContext, payload: dict[str, Any]) -> dict[str, Any]:
    bureau = str(payload.get("bureau") or "").lower()
    if bureau not in VALID_BUREAUS:
        raise ApiError("VALIDATION_ERROR", f"Invalid bureau: {bureau}", status_code=400)
    score = int(payload["score"])
    if not (300 <= score <= 850):
        raise ApiError("VALIDATION_ERROR", "Credit score must be between 300 and 850.", status_code=400)

    as_of_raw = payload.get("as_of_date")
    as_of_dt = as_of_raw if isinstance(as_of_raw, date) else (date.fromisoformat(str(as_of_raw)) if as_of_raw else date.today())

    rec = CreditScoreRecord(
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        bureau=bureau,
        score=score,
        score_model=str(payload.get("score_model") or "FICO Score 8")[:64],
        as_of_date=as_of_dt,
        utilization_bps=int(payload.get("utilization_bps") or 0),
        on_time_payment_bps=int(payload.get("on_time_payment_bps") if payload.get("on_time_payment_bps") is not None else 10000),
        derogatory_marks=int(payload.get("derogatory_marks") or 0),
        hard_inquiries=int(payload.get("hard_inquiries") or 0),
        notes=payload.get("notes"),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _score_dto(rec)


def add_credit_tradeline(db: Session, ctx: ViewerContext, payload: dict[str, Any]) -> dict[str, Any]:
    bureau = str(payload.get("bureau") or "").lower()
    if bureau not in VALID_BUREAUS:
        raise ApiError("VALIDATION_ERROR", f"Invalid bureau: {bureau}", status_code=400)
    acct_type = str(payload.get("account_type") or "credit_card").lower()
    if acct_type not in VALID_TRADELINE_TYPES:
        raise ApiError("VALIDATION_ERROR", f"Invalid account_type: {acct_type}", status_code=400)

    opened_raw = payload.get("opened_date")
    opened_dt = opened_raw if isinstance(opened_raw, date) else (date.fromisoformat(str(opened_raw)) if opened_raw else None)

    rec = CreditReportAccount(
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        bureau=bureau,
        creditor_name=str(payload["creditor_name"]).strip()[:160],
        account_type=acct_type,
        last4=str(payload["last4"]).strip()[:8] if payload.get("last4") else None,
        reported_balance_minor=int(payload.get("reported_balance_minor") or 0),
        credit_limit_minor=int(payload.get("credit_limit_minor") or 0),
        status=str(payload.get("status") or "open").lower(),
        opened_date=opened_dt,
        linked_account_id=payload.get("linked_account_id"),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, "household")) if a.is_active and not a.is_hidden]
    return _tradeline_dto(rec, accounts)


def _get_tradeline_or_404(db: Session, ctx: ViewerContext, tradeline_id: str) -> CreditReportAccount:
    rec = db.scalar(
        select(CreditReportAccount).where(
            and_(
                CreditReportAccount.id == tradeline_id,
                CreditReportAccount.household_id == ctx.household_id,
            )
        )
    )
    if rec is None:
        raise ApiError("NOT_FOUND", "Credit report tradeline not found.", status_code=404)
    return rec


def link_credit_tradeline(db: Session, ctx: ViewerContext, tradeline_id: str, account_id: str) -> dict[str, Any]:
    rec = _get_tradeline_or_404(db, ctx, tradeline_id)
    acc = db.scalar(
        select(Account).where(
            and_(
                Account.id == account_id,
                Account.household_id == ctx.household_id,
                or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
            )
        )
    )
    if acc is None:
        raise ApiError("NOT_FOUND", "Target account not found.", status_code=404)
    rec.linked_account_id = acc.id
    db.commit()
    db.refresh(rec)
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, "household")) if a.is_active and not a.is_hidden]
    return _tradeline_dto(rec, accounts)


_TRADELINE_TO_ACCOUNT_CLASS: dict[str, tuple[str, str]] = {
    "credit_card": ("credit", "credit_card"),
    "heloc": ("credit", "heloc"),
    "mortgage": ("loan", "mortgage"),
    "auto_loan": ("loan", "auto"),
    "student_loan": ("loan", "student"),
    "personal_loan": ("loan", "personal"),
}


def create_account_from_tradeline(db: Session, ctx: ViewerContext, tradeline_id: str) -> dict[str, Any]:
    rec = _get_tradeline_or_404(db, ctx, tradeline_id)
    acc_class, acc_sub = _TRADELINE_TO_ACCOUNT_CLASS.get(rec.account_type, ("loan", "personal"))
    acc = Account(
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        institution_id="manual",
        custom_institution_name=rec.creditor_name,
        name=rec.creditor_name,
        account_class=acc_class,
        account_subtype=acc_sub,
        is_liability=True,
        mask_last4=rec.last4[:4] if rec.last4 else None,
        current_balance_minor=abs(rec.reported_balance_minor),
        currency="USD",
        visibility="household",
        ownership_scope="individual",
        is_active=True,
        is_hidden=False,
        sync_health="manual",
        last_synced_at=datetime.now(timezone.utc).isoformat(),
    )
    db.add(acc)
    db.flush()
    rec.linked_account_id = acc.id
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="credit.create_account_from_tradeline",
            target_type="account",
            target_id=acc.id,
            metadata_json=json.dumps({"tradeline_id": rec.id, "creditor": rec.creditor_name}),
        )
    )
    db.commit()
    db.refresh(acc)
    db.refresh(rec)
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, "household")) if a.is_active and not a.is_hidden]
    return {
        "tradeline": _tradeline_dto(rec, accounts),
        "account": {
            "id": acc.id,
            "name": acc.name,
            "account_class": acc.account_class,
            "account_subtype": acc.account_subtype,
            "is_liability": acc.is_liability,
            "current_balance_minor": acc.current_balance_minor,
            "mask_last4": acc.mask_last4,
        },
    }


def dismiss_credit_tradeline(db: Session, ctx: ViewerContext, tradeline_id: str) -> dict[str, Any]:
    rec = _get_tradeline_or_404(db, ctx, tradeline_id)
    rec.dismissed_as_duplicate = True
    db.commit()
    return {"dismissed": True, "id": tradeline_id}
