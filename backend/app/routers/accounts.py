"""Accounts and manual balance/holding snapshots router."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, UTC
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, select, update
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AccountLiabilityDetail,
    AccountOwner,
    AuditLog,
    BalanceSnapshot,
    Holding,
    ImportBatch,
    PortfolioStatement,
    Security,
    Transaction,
    User,
    new_uuid,
)
from app.db.repository import (
    ViewerContext,
    get_account_split_bps,
    get_owned_account_or_404,
    get_visible_account_or_404,
    scoped_accounts_stmt,
    validate_scope,
)
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.catalog import INSTITUTION_BY_ID
from app.services.portfolio_math import (
    attribute_minor,
    compute_market_value_minor,
    currency_exponent,
    is_account_stale,
)

router = APIRouter(prefix="/api/v1", tags=["accounts"])


_PROXY_SYMBOL_RE = re.compile(r"^[A-Z0-9.-]{1,16}$")


def _normalize_proxy_symbol(raw: str | None) -> str | None:
    if raw is None:
        return None
    clean = raw.strip().upper()
    if not clean:
        return None
    if not _PROXY_SYMBOL_RE.match(clean):
        raise ApiError(
            "VALIDATION_ERROR",
            f"Invalid proxy_symbol {raw!r}. Use 1-16 uppercase letters, digits, '.', or '-' (or 'CONSTANT').",
            status_code=422,
        )
    return clean


class ManualAccountCreate(BaseModel):
    institution_id: str | None = Field(default=None, max_length=64)
    custom_institution_name: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=160)
    mask_last4: str | None = Field(default=None, pattern=r"^\d{4}$")
    account_class: str = Field(min_length=1, max_length=32)
    account_subtype: str = Field(min_length=1, max_length=32)
    is_liability: bool = False
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    current_balance_minor: int = 0
    visibility: Literal["private", "household"] = "household"
    proxy_symbol: str | None = Field(default=None, max_length=16)


class AccountPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    institution_id: str | None = Field(default=None, max_length=64)
    custom_institution_name: str | None = Field(default=None, max_length=160)
    account_class: str | None = Field(default=None, min_length=1, max_length=32)
    account_subtype: str | None = Field(default=None, min_length=1, max_length=32)
    is_liability: bool | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    visibility: Literal["private", "household"] | None = None
    ownership_scope: Literal["individual", "shared"] | None = None
    is_active: bool | None = None
    is_hidden: bool | None = None
    current_balance_minor: int | None = None
    proxy_symbol: str | None = Field(default=None, max_length=16)


class MergeJointRequest(BaseModel):
    primary_account_id: str
    duplicate_account_id: str


class HoldingInput(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=160)
    asset_class: str = Field(default="us_equity", max_length=32)
    quantity_decimal: str = Field(min_length=1, max_length=40)
    unit_price_decimal: str = Field(min_length=1, max_length=40)
    cost_basis_minor: int | None = None


class SnapshotCreate(BaseModel):
    snapshot_date: date
    balance_minor: int
    holdings: list[HoldingInput] | None = None


def _resolve_institution_display(acc: Account) -> str:
    if acc.institution_id == "custom" and acc.custom_institution_name:
        return acc.custom_institution_name
    if acc.institution_id and acc.institution_id in INSTITUTION_BY_ID:
        return str(INSTITUTION_BY_ID[acc.institution_id]["display_name"])
    return acc.custom_institution_name or acc.institution_id or "Manual Account"


def _account_dto(
    db: Session,
    acc: Account,
    user_id: str,
    scope: Literal["household", "mine", "partner"],
    *,
    rt_raw_balance_minor: int | None = None,
) -> dict:
    split_bps = get_account_split_bps(db, acc, user_id, scope)
    ccy = (acc.currency or "USD").upper()
    bal = acc.current_balance_minor or 0
    if (
        rt_raw_balance_minor is not None
        and rt_raw_balance_minor > 0
        and acc.is_active is not False
        and not acc.is_hidden
        and (acc.account_class or "").lower() in ("investment", "retirement", "529", "hsa")
    ):
        bal = rt_raw_balance_minor
    owner = db.get(User, acc.owner_user_id)
    shared_owners: list[dict] = []
    if acc.ownership_scope == "shared":
        rows = db.execute(
            select(User)
            .join(AccountOwner, AccountOwner.user_id == User.id)
            .where(AccountOwner.account_id == acc.id)
            .order_by(User.created_at.asc())
        ).scalars().all()
        shared_owners = [
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "avatar_data_url": u.avatar_data_url,
                "avatar_color": u.avatar_color,
            }
            for u in rows
        ]
    liab = db.scalar(select(AccountLiabilityDetail).where(AccountLiabilityDetail.account_id == acc.id))
    liab_dto = (
        {
            "liability_type": liab.liability_type,
            "apr_bps": liab.apr_bps,
            "minimum_payment_minor": liab.minimum_payment_minor,
            "last_statement_balance_minor": liab.last_statement_balance_minor,
            "next_payment_due_date": liab.next_payment_due_date,
            "last_payment_amount_minor": liab.last_payment_amount_minor,
            "is_overdue": bool(liab.is_overdue),
            "origination_principal_minor": liab.origination_principal_minor,
            "ytd_interest_paid_minor": liab.ytd_interest_paid_minor,
            "ytd_principal_paid_minor": liab.ytd_principal_paid_minor,
            "maturity_date": liab.maturity_date,
        }
        if liab is not None
        else None
    )
    return {
        "id": acc.id,
        "institution_id": acc.institution_id,
        "custom_institution_name": acc.custom_institution_name,
        "institution_display_name": _resolve_institution_display(acc),
        "logo_data_url": acc.logo_data_url,
        "liability_detail": liab_dto,
        "name": acc.name,
        "mask_last4": acc.mask_last4,
        "account_class": acc.account_class,
        "account_subtype": acc.account_subtype,
        "is_liability": bool(acc.is_liability),
        "ownership_scope": acc.ownership_scope or "individual",
        "visibility": acc.visibility or "household",
        "owner_user_id": acc.owner_user_id,
        "owner_display_name": owner.display_name if owner else "Member",
        "owner_avatar_data_url": owner.avatar_data_url if owner else None,
        "owner_avatar_color": owner.avatar_color if owner else None,
        "shared_owners": shared_owners,
        "currency": ccy,
        "currency_exponent": currency_exponent(ccy),
        "current_balance_minor": bal,
        "attributed_balance_minor": attribute_minor(bal, split_bps),
        "split_bps": split_bps,
        "sync_health": acc.sync_health or "manual",
        "last_synced_at": acc.last_synced_at,
        "proxy_symbol": acc.proxy_symbol,
        "is_stale": is_account_stale(acc),
        "is_active": acc.is_active is not False,
    }


@router.get("/accounts")
def get_accounts(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.analytics.net_worth_guards import compute_realtime_net_worth

    valid_scope = validate_scope(scope)
    accounts = list(db.scalars(scoped_accounts_stmt(ctx, valid_scope)))
    rt_raw_map: dict[str, int] = {}
    try:
        rt = compute_realtime_net_worth(db, ctx, valid_scope)
        for row in rt.get("accounts", []):
            aid = row.get("account_id")
            if aid:
                raw_v = row.get("raw_value_minor")
                if raw_v is None:
                    raw_v = row.get("value_minor")
                if raw_v is not None and int(raw_v) > 0:
                    rt_raw_map[str(aid)] = int(raw_v)
    except Exception:
        pass
    return {
        "accounts": [
            _account_dto(db, a, ctx.user_id, valid_scope, rt_raw_balance_minor=rt_raw_map.get(a.id))
            for a in accounts
        ],
        "scope": valid_scope,
    }


@router.post("/accounts/manual", status_code=201)
def post_manual_account(
    payload: ManualAccountCreate,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    now_iso = datetime.now(UTC).isoformat()
    acc = Account(
        id=new_uuid(),
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        institution_id=payload.institution_id,
        custom_institution_name=payload.custom_institution_name.strip() if payload.custom_institution_name else None,
        name=payload.name.strip(),
        mask_last4=payload.mask_last4,
        account_class=payload.account_class,
        account_subtype=payload.account_subtype,
        is_liability=payload.is_liability,
        ownership_scope="individual",
        visibility=payload.visibility,
        currency=payload.currency.upper(),
        current_balance_minor=payload.current_balance_minor,
        proxy_symbol=_normalize_proxy_symbol(payload.proxy_symbol),
        sync_health="manual",
        last_synced_at=now_iso,
    )
    db.add(acc)
    db.flush()
    db.add(AccountOwner(account_id=acc.id, user_id=ctx.user_id, split_bps=10000))
    db.add(
        BalanceSnapshot(
            account_id=acc.id,
            snapshot_date=date.today(),
            balance_minor=payload.current_balance_minor,
            source="manual",
        )
    )
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="account.create",
            target_type="account",
            target_id=acc.id,
            metadata_json="{}",
        )
    )
    db.commit()
    db.refresh(acc)
    return _account_dto(db, acc, ctx.user_id, "household")


@router.patch("/accounts/{account_id}")
def patch_account(
    account_id: str,
    payload: AccountPatch,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    # SEC-24/SEC-26: cross-user private returns 404; non-owner household-visible returns 403.
    acc = db.scalar(
        select(Account).where(and_(Account.id == account_id, Account.household_id == ctx.household_id))
    )
    if acc is None or (acc.visibility == "private" and acc.owner_user_id != ctx.user_id):
        raise ApiError("NOT_FOUND", "Account not found", status_code=404)
    if acc.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the account owner may modify this account.", status_code=403)

    target_scope = payload.ownership_scope or acc.ownership_scope
    if target_scope == "shared" and payload.visibility == "private":
        raise ApiError("VALIDATION_ERROR", "Shared accounts cannot be set to private.", status_code=422)

    if payload.ownership_scope is not None and acc.ownership_scope != payload.ownership_scope:
        acc.ownership_scope = payload.ownership_scope
        if payload.ownership_scope == "shared":
            acc.visibility = "household"
        db.add(
            AuditLog(
                household_id=ctx.household_id,
                actor_user_id=ctx.user_id,
                action="account.ownership_change",
                target_type="account",
                target_id=acc.id,
                metadata_json=f'{{"ownership_scope":"{payload.ownership_scope}"}}',
            )
        )

    if payload.visibility is not None:
        if acc.ownership_scope == "shared" and payload.visibility == "private":
            raise ApiError("VALIDATION_ERROR", "Shared accounts cannot be set to private.", status_code=422)
        if acc.visibility != payload.visibility:
            acc.visibility = payload.visibility
            db.add(
                AuditLog(
                    household_id=ctx.household_id,
                    actor_user_id=ctx.user_id,
                    action="account.visibility_change",
                    target_type="account",
                    target_id=acc.id,
                    metadata_json=f'{{"visibility":"{payload.visibility}"}}',
                )
            )
    if payload.name is not None:
        acc.name = payload.name.strip()
    if payload.institution_id is not None:
        acc.institution_id = payload.institution_id
    if payload.custom_institution_name is not None:
        acc.custom_institution_name = payload.custom_institution_name.strip() or None
    if payload.account_class is not None:
        acc.account_class = payload.account_class
    if payload.account_subtype is not None:
        acc.account_subtype = payload.account_subtype
    if payload.is_liability is not None:
        acc.is_liability = payload.is_liability
    if payload.currency is not None:
        acc.currency = payload.currency.upper()
    if payload.is_active is not None:
        acc.is_active = payload.is_active
    if payload.is_hidden is not None:
        acc.is_hidden = payload.is_hidden
    if payload.proxy_symbol is not None:
        acc.proxy_symbol = _normalize_proxy_symbol(payload.proxy_symbol)
    if payload.current_balance_minor is not None:
        acc.current_balance_minor = payload.current_balance_minor
        acc.last_synced_at = datetime.now(UTC).isoformat()
        today = date.today()
        snap = db.scalar(
            select(BalanceSnapshot).where(
                and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == today)
            )
        )
        if snap is None:
            db.add(BalanceSnapshot(account_id=acc.id, snapshot_date=today, balance_minor=payload.current_balance_minor, source="manual"))
        else:
            snap.balance_minor = payload.current_balance_minor
            snap.source = "manual"

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="account.update",
            target_type="account",
            target_id=acc.id,
            metadata_json="{}",
        )
    )
    db.commit()
    db.refresh(acc)
    return _account_dto(db, acc, ctx.user_id, "household")


@router.delete("/accounts/{account_id}")
def delete_account(
    account_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    """Owner-only account deletion with clean child cascade and audit log (SEC-24, SEC-26)."""
    acc = db.scalar(
        select(Account).where(and_(Account.id == account_id, Account.household_id == ctx.household_id))
    )
    if acc is None or (acc.visibility == "private" and acc.owner_user_id != ctx.user_id):
        raise ApiError("NOT_FOUND", "Account not found", status_code=404)
    if acc.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the account owner may delete this account.", status_code=403)

    # Clear transfer_pair_tx_id references pointing to this account's transactions
    tx_ids = list(db.scalars(select(Transaction.id).where(Transaction.account_id == acc.id)))
    if tx_ids:
        db.execute(
            update(Transaction)
            .where(Transaction.transfer_pair_tx_id.in_(tx_ids))
            .values(transfer_pair_tx_id=None, is_internal_transfer=False, is_excluded_from_cashflow=False)
        )

    # Un-suppress any duplicate accounts that were merged into this account
    db.execute(
        update(Account)
        .where(Account.merged_into_account_id == acc.id)
        .values(merged_into_account_id=None, is_suppressed=False)
    )

    db.execute(delete(Transaction).where(Transaction.account_id == acc.id))
    db.execute(delete(ImportBatch).where(ImportBatch.account_id == acc.id))
    db.execute(delete(Holding).where(Holding.account_id == acc.id))
    db.execute(delete(BalanceSnapshot).where(BalanceSnapshot.account_id == acc.id))
    db.execute(delete(AccountOwner).where(AccountOwner.account_id == acc.id))

    acc_name = acc.name
    db.delete(acc)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="account.delete",
            target_type="account",
            target_id=account_id,
            metadata_json=json.dumps({"name": acc_name[:80]}),
        )
    )
    db.commit()
    return {"deleted": True, "account_id": account_id}


@router.get("/accounts/joint-candidates")
def get_joint_candidates(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    """Detect duplicate joint accounts strictly over visibility='household' accounts (ADR-003 §4, #77)."""
    visible_hh = list(
        db.scalars(
            select(Account)
            .where(
                and_(
                    Account.household_id == ctx.household_id,
                    Account.is_active.is_(True),
                    Account.is_suppressed.is_(False),
                    Account.visibility == "household",
                )
            )
            .order_by(Account.created_at.asc())
        )
    )

    candidates = []
    seen_pairs: set[tuple[str, str]] = set()
    for i, a in enumerate(visible_hh):
        if not a.institution_id or not a.mask_last4:
            continue
        for b in visible_hh[i + 1 :]:
            if not b.institution_id or not b.mask_last4:
                continue
            if a.owner_user_id == b.owner_user_id and a.connection_id == b.connection_id:
                continue
            if (
                a.institution_id == b.institution_id
                and a.account_class == b.account_class
                and a.mask_last4 == b.mask_last4
            ):
                pair_key = (a.id, b.id)
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    candidates.append(
                        {
                            "primary_account": _account_dto(db, a, ctx.user_id, "household"),
                            "duplicate_account": _account_dto(db, b, ctx.user_id, "household"),
                            "match_reason": f"Matching {a.institution_id} {a.account_class} ending in {a.mask_last4}",
                        }
                    )

    return {"candidates": candidates}


@router.post("/accounts/merge-joint")
def post_merge_joint(
    payload: MergeJointRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    if payload.primary_account_id == payload.duplicate_account_id:
        raise ApiError("VALIDATION_ERROR", "Cannot merge an account with itself.", status_code=422)

    primary = db.scalar(
        select(Account).where(and_(Account.id == payload.primary_account_id, Account.household_id == ctx.household_id))
    )
    duplicate = db.scalar(
        select(Account).where(and_(Account.id == payload.duplicate_account_id, Account.household_id == ctx.household_id))
    )

    # Never expose or allow merging partner's private accounts (404)
    if primary is None or (primary.visibility == "private" and primary.owner_user_id != ctx.user_id):
        raise ApiError("NOT_FOUND", "Primary account not found", status_code=404)
    if duplicate is None or (duplicate.visibility == "private" and duplicate.owner_user_id != ctx.user_id):
        raise ApiError("NOT_FOUND", "Duplicate account not found", status_code=404)

    if primary.visibility != "household" or duplicate.visibility != "household":
        raise ApiError("VALIDATION_ERROR", "Both accounts must have household visibility to merge.", status_code=422)
    if ctx.user_id not in (primary.owner_user_id, duplicate.owner_user_id):
        raise ApiError("FORBIDDEN", "You must own at least one of the accounts to merge.", status_code=403)

    primary.ownership_scope = "shared"
    primary.visibility = "household"
    duplicate.merged_into_account_id = primary.id
    duplicate.is_suppressed = True

    # Ensure both owners are recorded in account_owners
    owner_ids = list(dict.fromkeys([primary.owner_user_id, duplicate.owner_user_id]))
    split = 5000 if len(owner_ids) == 2 else 10000
    for uid in owner_ids:
        existing_ao = db.scalar(
            select(AccountOwner).where(and_(AccountOwner.account_id == primary.id, AccountOwner.user_id == uid))
        )
        if existing_ao is None:
            db.add(AccountOwner(account_id=primary.id, user_id=uid, split_bps=split))
        else:
            existing_ao.split_bps = split

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="account.merge_joint",
            target_type="account",
            target_id=primary.id,
            metadata_json=f'{{"suppressed_account_id":"{duplicate.id}"}}',
        )
    )
    db.commit()
    db.refresh(primary)
    return {
        "primary_account": _account_dto(db, primary, ctx.user_id, "household"),
        "suppressed_account_id": duplicate.id,
    }


@router.post("/accounts/{account_id}/unmerge-joint")
def post_unmerge_joint(
    account_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    dup = db.scalar(
        select(Account).where(and_(Account.id == account_id, Account.household_id == ctx.household_id))
    )
    if dup is None or (dup.visibility == "private" and dup.owner_user_id != ctx.user_id):
        raise ApiError("NOT_FOUND", "Account not found", status_code=404)
    if not dup.is_suppressed or not dup.merged_into_account_id:
        raise ApiError("VALIDATION_ERROR", "Account is not a suppressed joint duplicate.", status_code=422)

    primary = db.scalar(select(Account).where(Account.id == dup.merged_into_account_id))
    if primary is not None and ctx.user_id not in (dup.owner_user_id, primary.owner_user_id):
        raise ApiError("FORBIDDEN", "Not authorized to unmerge this account.", status_code=403)

    dup.merged_into_account_id = None
    dup.is_suppressed = False
    db.flush()

    if primary is not None:
        remaining = db.scalar(
            select(Account.id).where(
                and_(Account.merged_into_account_id == primary.id, Account.is_suppressed.is_(True))
            )
        )
        if remaining is None:
            primary.ownership_scope = "individual"

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="account.unmerge_joint",
            target_type="account",
            target_id=dup.id,
            metadata_json="{}",
        )
    )
    db.commit()
    db.refresh(dup)
    return {"restored_account": _account_dto(db, dup, ctx.user_id, "household")}


@router.get("/accounts/{account_id}/snapshots")
def get_account_snapshots(
    account_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    acc = get_visible_account_or_404(db, ctx, account_id)
    bal_snaps = list(
        db.scalars(
            select(BalanceSnapshot)
            .where(BalanceSnapshot.account_id == acc.id)
            .order_by(BalanceSnapshot.snapshot_date.asc())
        )
    )
    stmt_snaps = list(
        db.scalars(
            select(PortfolioStatement)
            .where(PortfolioStatement.account_id == acc.id)
            .order_by(PortfolioStatement.period_end.asc())
        )
    )
    combined = [
        {
            "id": s.id,
            "snapshot_date": s.snapshot_date.isoformat(),
            "balance_minor": s.balance_minor,
            "source": s.source or "manual",
        }
        for s in bal_snaps
    ] + [
        {
            "id": st.id,
            "snapshot_date": st.period_end.isoformat(),
            "balance_minor": st.ending_value_minor,
            "source": f"statement:{st.source_type}",
        }
        for st in stmt_snaps
    ]
    combined.sort(key=lambda item: item["snapshot_date"])
    return {
        "account_id": acc.id,
        "account_name": acc.name,
        "snapshots": combined,
    }


@router.post("/accounts/{account_id}/snapshots", status_code=201)
def post_account_snapshot(
    account_id: str,
    payload: SnapshotCreate,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    acc = get_owned_account_or_404(db, ctx, account_id)
    now_iso = datetime.now(UTC).isoformat()

    snap = db.scalar(
        select(BalanceSnapshot).where(
            and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == payload.snapshot_date)
        )
    )
    if snap is None:
        snap = BalanceSnapshot(
            id=new_uuid(),
            account_id=acc.id,
            snapshot_date=payload.snapshot_date,
            balance_minor=payload.balance_minor,
            source="manual_verified",
        )
        db.add(snap)
    else:
        snap.balance_minor = payload.balance_minor
        snap.source = "manual_verified"
        snap.source = "manual"

    acc.current_balance_minor = payload.balance_minor
    acc.last_synced_at = now_iso

    if payload.holdings is not None:
        for h in payload.holdings:
            sym = h.symbol.strip().upper()
            sec = db.scalar(select(Security).where(Security.symbol == sym))
            if sec is None:
                sec = Security(id=new_uuid(), symbol=sym, name=h.name.strip(), asset_class=h.asset_class)
                db.add(sec)
                db.flush()
            mv_minor = compute_market_value_minor(h.quantity_decimal, h.unit_price_decimal)
            holding = db.scalar(
                select(Holding).where(and_(Holding.account_id == acc.id, Holding.security_id == sec.id))
            )
            if holding is None:
                holding = Holding(
                    id=new_uuid(),
                    account_id=acc.id,
                    security_id=sec.id,
                    quantity_decimal=h.quantity_decimal,
                    unit_price_decimal=h.unit_price_decimal,
                    market_value_minor=mv_minor,
                    cost_basis_minor=h.cost_basis_minor,
                    cost_basis_method="manual",
                    as_of=now_iso,
                )
                db.add(holding)
            else:
                holding.quantity_decimal = h.quantity_decimal
                holding.unit_price_decimal = h.unit_price_decimal
                holding.market_value_minor = mv_minor
                holding.cost_basis_minor = h.cost_basis_minor
                holding.as_of = now_iso

    db.commit()
    db.refresh(acc)
    return {"account": _account_dto(db, acc, ctx.user_id, "household"), "snapshot_id": snap.id}


@router.delete("/accounts/{account_id}/snapshots/{snapshot_id}")
def delete_account_snapshot(
    account_id: str,
    snapshot_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    acc = get_owned_account_or_404(db, ctx, account_id)
    snap = db.scalar(
        select(BalanceSnapshot).where(
            and_(BalanceSnapshot.id == snapshot_id, BalanceSnapshot.account_id == acc.id)
        )
    )
    if snap is None:
        raise ApiError("NOT_FOUND", "Account snapshot not found.", status_code=404)
    snap_dt = snap.snapshot_date.isoformat()
    db.delete(snap)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="account.snapshot_delete",
            target_type="balance_snapshot",
            target_id=snapshot_id,
            metadata_json=json.dumps({"account_id": acc.id, "snapshot_date": snap_dt}),
        )
    )
    db.commit()
    return {"deleted": True, "id": snapshot_id}


@router.get("/accounts/{account_id}/amortization")
def get_account_amortization(
    account_id: str,
    apr_bps: int | None = Query(default=None, ge=0, le=5000),
    term_months: int = Query(default=360, ge=1, le=600),
    extra_monthly_minor: int = Query(default=0, ge=0, le=100_000_000),
    monthly_payment_minor: int | None = Query(default=None, ge=1, le=100_000_000),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.portfolio_math import compute_loan_amortization

    visible_accs = {a.id: a for a in db.scalars(scoped_accounts_stmt(ctx, "household"))}
    acc = visible_accs.get(account_id)
    if acc is None:
        raise ApiError("NOT_FOUND", "Account not found.", status_code=404)

    liab = db.scalar(select(AccountLiabilityDetail).where(AccountLiabilityDetail.account_id == acc.id))
    eff_apr = apr_bps if apr_bps is not None else (int(liab.apr_bps) if liab and liab.apr_bps is not None else 625)
    principal = abs(int(acc.current_balance_minor or 0))
    try:
        res = compute_loan_amortization(
            principal,
            eff_apr,
            term_months,
            extra_monthly_minor=extra_monthly_minor,
            monthly_payment_minor=monthly_payment_minor,
        )
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", str(exc), status_code=422)
    return {"account_id": acc.id, "account_name": acc.name, **res}
