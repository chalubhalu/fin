"""Repository-layer ViewerContext enforcement (ADR-003, SEC-24, SEC-25)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, AccountOwner, Holding, ImportBatch, InstitutionConnection, Transaction
from app.errors import ApiError

ScopeType = Literal["household", "mine", "partner"]


@dataclass(frozen=True)
class ViewerContext:
    """Typed authorization context injected into every repository query."""

    user_id: str
    household_id: str
    session_id: str


def validate_scope(scope: str) -> ScopeType:
    if scope not in ("household", "mine", "partner"):
        raise ApiError("VALIDATION_ERROR", "scope must be one of: household, mine, partner", status_code=422)
    return scope  # type: ignore[return-value]


def scoped_accounts_stmt(ctx: ViewerContext, scope: ScopeType = "household") -> Select[tuple[Account]]:
    """Build a SQLAlchemy select over Account enforcing visibility and scope boundaries.

    Critical invariants (ADR-003):
    - Never returns suppressed duplicate joint accounts (is_suppressed == False).
    - Never returns another user's private account in ANY scope.
    - In `household` scope: all household-visible accounts + viewer's own accounts.
    - In `mine` scope: accounts owned by viewer OR shared where viewer is in account_owners.
    - In `partner` scope: other member's household-visible accounts (never their private accounts).
    """
    base_cond = and_(
        Account.household_id == ctx.household_id,
        Account.is_suppressed.is_(False),
    )

    if scope == "household":
        vis_cond = or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id)
        return select(Account).where(and_(base_cond, vis_cond)).order_by(Account.created_at.asc())

    if scope == "mine":
        # ADR-003 v2: Joint (shared) accounts are excluded from individual Mine/Partner views.
        mine_cond = and_(
            Account.owner_user_id == ctx.user_id,
            Account.ownership_scope != "shared",
        )
        return select(Account).where(and_(base_cond, mine_cond)).order_by(Account.created_at.asc())

    # scope == "partner": strictly other user's individual household-visible accounts (never private or shared!)
    partner_cond = and_(
        Account.owner_user_id != ctx.user_id,
        Account.ownership_scope != "shared",
        Account.visibility == "household",
    )
    return select(Account).where(and_(base_cond, partner_cond)).order_by(Account.created_at.asc())


def get_visible_account_or_404(db: Session, ctx: ViewerContext, account_id: str) -> Account:
    """Fetch a single account visible to ctx, returning uniform 404 on cross-user private IDOR (SEC-24)."""
    stmt = select(Account).where(
        and_(
            Account.id == account_id,
            Account.household_id == ctx.household_id,
            or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
        )
    )
    acc = db.scalar(stmt)
    if acc is None:
        raise ApiError("NOT_FOUND", "Account not found", status_code=404)
    return acc


def get_owned_account_or_404(db: Session, ctx: ViewerContext, account_id: str) -> Account:
    """Fetch an account strictly owned by ctx.user_id for owner-only mutations (SEC-26)."""
    stmt = select(Account).where(
        and_(
            Account.id == account_id,
            Account.household_id == ctx.household_id,
            Account.owner_user_id == ctx.user_id,
        )
    )
    acc = db.scalar(stmt)
    if acc is None:
        raise ApiError("NOT_FOUND", "Account not found", status_code=404)
    return acc


def get_account_split_bps(db: Session, account: Account, user_id: str, scope: ScopeType) -> int:
    """Return split_bps for attribution (10000 in household view; owner's split_bps in mine/partner)."""
    if scope == "household" or account.ownership_scope == "individual":
        return 10000
    owner_row = db.scalar(
        select(AccountOwner).where(
            and_(AccountOwner.account_id == account.id, AccountOwner.user_id == user_id)
        )
    )
    return owner_row.split_bps if owner_row is not None else 5000


def get_visible_transaction_or_404(db: Session, ctx: ViewerContext, tx_id: str) -> Transaction:
    """Fetch a transaction belonging to an account visible to ctx (uniform 404 on IDOR)."""
    stmt = (
        select(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .where(
            and_(
                Transaction.id == tx_id,
                Account.household_id == ctx.household_id,
                Account.is_suppressed.is_(False),
                or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
            )
        )
    )
    tx = db.scalar(stmt)
    if tx is None:
        raise ApiError("NOT_FOUND", "Transaction not found", status_code=404)
    return tx


def get_owned_import_batch_or_404(db: Session, ctx: ViewerContext, batch_id: str) -> ImportBatch:
    """Fetch an import batch owned by ctx.user_id (uniform 404 on IDOR)."""
    batch = db.scalar(
        select(ImportBatch).where(
            and_(
                ImportBatch.id == batch_id,
                ImportBatch.household_id == ctx.household_id,
                ImportBatch.owner_user_id == ctx.user_id,
            )
        )
    )
    if batch is None:
        raise ApiError("NOT_FOUND", "Import batch not found", status_code=404)
    return batch


def get_owned_connection_or_404(db: Session, ctx: ViewerContext, connection_id: str) -> InstitutionConnection:
    """Fetch a connection strictly owned by ctx.user_id (SEC-26: never shared across partners)."""
    conn = db.scalar(
        select(InstitutionConnection).where(
            and_(
                InstitutionConnection.id == connection_id,
                InstitutionConnection.household_id == ctx.household_id,
                InstitutionConnection.owner_user_id == ctx.user_id,
            )
        )
    )
    if conn is None:
        raise ApiError("NOT_FOUND", "Connection not found", status_code=404)
    return conn


def get_holdings_for_accounts(db: Session, account_ids: list[str]) -> list[Holding]:
    if not account_ids:
        return []
    return list(db.scalars(select(Holding).where(Holding.account_id.in_(account_ids))))
