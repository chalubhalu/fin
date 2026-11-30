"""Canonical transaction role classifier shared across Cashflow Sankey, Flex Budget, Actuals, and Audit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Account, Category, Transaction
from app.db.repository import ScopeType, ViewerContext, scoped_accounts_stmt

TransactionRole = Literal[
    "equity_trade",
    "internal_transfer",
    "investment_contribution",
    "external_income",
    "expense_offset",
    "external_expense",
]


@dataclass
class ClassificationContext:
    accounts: list[Account]
    acc_map: dict[str, Account]
    inv_accounts: list[Account]
    dep_accounts: list[Account]
    inv_ids: set[str]
    dep_ids: set[str]
    cats: dict[str, Category]
    pair_acc_by_tx_id: dict[str, str]


def build_classification_context(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    txs: list[Transaction],
    *,
    accounts: list[Account] | None = None,
    cats: dict[str, Category] | None = None,
) -> ClassificationContext:
    """Batch-load scoped accounts, categories, and transfer-pair account mappings."""
    from app.services.portfolio_math import _classify_portfolio_account_type

    if accounts is None:
        accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    dep_accounts = [a for a in accounts if a.account_class == "depository" and not a.is_liability]
    inv_accounts = [
        a
        for a in accounts
        if not a.is_liability
        and (
            a.account_class in ("investment", "retirement")
            or _classify_portfolio_account_type(a) in ("hsa", "education")
        )
    ]
    inv_ids = {a.id for a in inv_accounts}
    dep_ids = {a.id for a in dep_accounts}

    pair_ids = [t.transfer_pair_tx_id for t in txs if t.transfer_pair_tx_id]
    pair_acc_by_tx_id: dict[str, str] = {}
    if pair_ids:
        for p_tx in db.scalars(select(Transaction).where(Transaction.id.in_(pair_ids))):
            pair_acc_by_tx_id[p_tx.id] = p_tx.account_id

    if cats is None:
        cats = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}

    return ClassificationContext(
        accounts=accounts,
        acc_map=acc_map,
        inv_accounts=inv_accounts,
        dep_accounts=dep_accounts,
        inv_ids=inv_ids,
        dep_ids=dep_ids,
        cats=cats,
        pair_acc_by_tx_id=pair_acc_by_tx_id,
    )


def classify_transaction_role(
    tx: Transaction,
    acc: Account,
    cat: Category | None,
    *,
    accounts: list[Account],
    inv_accounts: list[Account],
    dep_accounts: list[Account],
    pair_acc_by_tx_id: dict[str, str],
    include_transfers: bool = False,
) -> TransactionRole:
    """Classify a transaction into its canonical cashflow/budget role."""
    from app.services.cashflow_service import match_investment_account_from_tx
    from app.services.portfolio_math import _is_equity_trade_text, _is_own_account_inflow_transfer

    inv_ids = {a.id for a in inv_accounts}
    dep_ids = {a.id for a in dep_accounts}
    amt = tx.amount_minor
    desc = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}"

    if acc.id in inv_ids and _is_equity_trade_text(desc):
        return "equity_trade"

    if (
        (not include_transfers and tx.is_internal_transfer)
        or (not include_transfers and cat is not None and cat.group_type == "transfer")
        or (
            amt > 0
            and not acc.is_liability
            and not include_transfers
            and _is_own_account_inflow_transfer(tx, acc, accounts, cat)
        )
    ):
        return "internal_transfer"

    if amt < 0 and acc.id in dep_ids:
        paired_acc_id = pair_acc_by_tx_id.get(tx.transfer_pair_tx_id or "")
        if (paired_acc_id and paired_acc_id in inv_ids) or (
            not (paired_acc_id and paired_acc_id in dep_ids)
            and match_investment_account_from_tx(
                tx, inv_accounts, dep_accounts, cat_name=cat.name if cat else None
            )
            is not None
        ):
            return "investment_contribution"

    if amt > 0:
        if acc.is_liability:
            return "expense_offset"
        return "external_income"

    return "external_expense"
