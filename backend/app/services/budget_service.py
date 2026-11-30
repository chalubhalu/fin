"""Monarch-style Flex Budgeting calculation and persistence service (v0.3)."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import Category, CategoryBudgetConfig, FlexBudgetPlan, Transaction
from app.db.repository import ScopeType, ViewerContext, get_account_split_bps, scoped_accounts_stmt
from app.errors import ApiError
from app.services.portfolio_math import attribute_minor

BUCKET_LABELS = {
    "fixed": "Fixed",
    "non_monthly": "Non-Monthly",
    "flexible": "Flexible",
}

DEFAULT_BUCKET_BY_CAT_NAME = {
    "Housing & Utilities": "fixed",
    "Subscriptions": "fixed",
    "Education & 529": "fixed",
    "Travel": "non_monthly",
    "Healthcare & HSA": "non_monthly",
}


def _parse_month(month: str) -> tuple[int, int, date, date, int]:
    try:
        year_s, mon_s = month.split("-")
        year, mon = int(year_s), int(mon_s)
        days_in_month = calendar.monthrange(year, mon)[1]
        start = date(year, mon, 1)
        end = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)
        return year, mon, start, end, days_in_month
    except Exception:
        raise ApiError("VALIDATION_ERROR", "Invalid month format, expected YYYY-MM.", status_code=422)


def get_flex_budget(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    month: str,
    period: str = "monthly",
) -> dict[str, Any]:
    year, mon, start, end, days_in_month = _parse_month(month)
    if period == "quarterly":
        q = (mon - 1) // 3
        start = date(year, q * 3 + 1, 1)
        end = date(year + 1, 1, 1) if q == 3 else date(year, q * 3 + 4, 1)
        multiplier = 3
        period_label = f"Q{q + 1} {year}"
    elif period == "annual":
        start = date(year, 1, 1)
        end = date(year + 1, 1, 1)
        multiplier = 12
        period_label = str(year)
    elif period == "monthly":
        multiplier = 1
        period_label = month
    else:
        raise ApiError("VALIDATION_ERROR", "Invalid period, expected monthly, quarterly, or annual.", status_code=422)

    days_in_period = max(1, (end - start).days)
    today = date.today()
    if today < start:
        day_of_period = 1
    elif today >= end:
        day_of_period = days_in_period
    else:
        day_of_period = (today - start).days + 1

    day_of_month = day_of_period if period == "monthly" else (
        days_in_month if (year, mon) < (today.year, today.month) else (1 if (year, mon) > (today.year, today.month) else today.day)
    )

    expected_pace_bps = int(
        (Decimal(day_of_period) * Decimal("10000") / Decimal(days_in_period)).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
    )

    plan = db.scalar(
        select(FlexBudgetPlan).where(
            and_(FlexBudgetPlan.household_id == ctx.household_id, FlexBudgetPlan.month == month)
        )
    )
    configs = {
        c.category_id: c
        for c in db.scalars(
            select(CategoryBudgetConfig).where(
                and_(CategoryBudgetConfig.household_id == ctx.household_id, CategoryBudgetConfig.month == month)
            )
        )
    }
    cats = list(db.scalars(select(Category).where(Category.household_id == ctx.household_id).order_by(Category.name.asc())))
    expense_cats = [c for c in cats if c.group_type == "expense"]

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())

    actual_income_minor = 0
    spent_by_cat: dict[str, int] = defaultdict(int)
    uncat = next((c for c in expense_cats if c.name == "Uncategorized"), None)
    bucket_cats: dict[str, list[dict[str, Any]]] = {"fixed": [], "non_monthly": [], "flexible": []}
    bucket_spent: dict[str, int] = {"fixed": 0, "non_monthly": 0, "flexible": 0}
    bucket_cat_targets: dict[str, int] = {"fixed": 0, "non_monthly": 0, "flexible": 0}

    if acc_ids:
        txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.posted_date >= start,
                        Transaction.posted_date < end,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_internal_transfer.is_(False),
                        Transaction.is_excluded_from_cashflow.is_(False),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )
        from app.services.tx_classifier import build_classification_context, classify_transaction_role

        cats_by_id = {c.id: c for c in cats}
        expense_cat_ids = {c.id for c in expense_cats}
        clf_ctx = build_classification_context(db, ctx, scope, txs, accounts=accounts, cats=cats_by_id)
        for tx in txs:
            acc = acc_map[tx.account_id]
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            amt = attribute_minor(tx.amount_minor, split_bps)
            cat = cats_by_id.get(tx.category_id) if tx.category_id else None
            role = classify_transaction_role(
                tx,
                acc,
                cat,
                accounts=clf_ctx.accounts,
                inv_accounts=clf_ctx.inv_accounts,
                dep_accounts=clf_ctx.dep_accounts,
                pair_acc_by_tx_id=clf_ctx.pair_acc_by_tx_id,
                include_transfers=False,
            )
            if role in ("equity_trade", "internal_transfer", "investment_contribution"):
                continue
            cat_key = tx.category_id if (tx.category_id in expense_cat_ids) else (uncat.id if uncat else "uncategorized")
            if role == "expense_offset":
                spent_by_cat[cat_key] -= amt
            elif role == "external_income":
                actual_income_minor += amt
            elif role == "external_expense" and amt < 0:
                spent_by_cat[cat_key] += abs(amt)

        if uncat is None and spent_by_cat.get("uncategorized", 0) != 0:
            uncat_spent = spent_by_cat["uncategorized"]
            bucket_spent["flexible"] += uncat_spent
            bucket_cats["flexible"].append(
                {
                    "category_id": "uncategorized",
                    "category_name": "Uncategorized",
                    "target_minor": 0,
                    "spent_minor": uncat_spent,
                    "remaining_minor": -uncat_spent,
                }
            )

    for c in expense_cats:
        cfg = configs.get(c.id)
        bucket = cfg.bucket if cfg else DEFAULT_BUCKET_BY_CAT_NAME.get(c.name, "flexible")
        if bucket not in bucket_cats:
            bucket = "flexible"
        cat_target = (cfg.target_minor if cfg else 0) * multiplier
        cat_spent = spent_by_cat.get(c.id, 0)
        bucket_spent[bucket] += cat_spent
        bucket_cat_targets[bucket] += cat_target
        bucket_cats[bucket].append(
            {
                "category_id": c.id,
                "category_name": c.name,
                "target_minor": cat_target,
                "spent_minor": cat_spent,
                "remaining_minor": cat_target - cat_spent,
            }
        )

    fixed_target = (plan.fixed_target_minor * multiplier) if plan else bucket_cat_targets["fixed"]
    non_monthly_target = (plan.non_monthly_target_minor * multiplier) if plan else bucket_cat_targets["non_monthly"]
    flexible_target = (plan.flexible_target_minor * multiplier) if plan else bucket_cat_targets["flexible"]
    expected_income = (plan.expected_income_minor * multiplier) if plan else actual_income_minor

    targets_map = {
        "fixed": fixed_target,
        "non_monthly": non_monthly_target,
        "flexible": flexible_target,
    }

    buckets_out = []
    for key in ("fixed", "non_monthly", "flexible"):
        t_minor = targets_map[key]
        s_minor = bucket_spent[key]
        util_bps = (
            int((Decimal(s_minor) * Decimal("10000") / Decimal(t_minor)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if t_minor > 0
            else 0
        )
        if s_minor > t_minor and t_minor > 0:
            pace = "over"
        elif t_minor > 0 and util_bps <= expected_pace_bps:
            pace = "ahead"
        else:
            pace = "on_track"
        buckets_out.append(
            {
                "bucket": key,
                "label": BUCKET_LABELS[key],
                "target_minor": t_minor,
                "spent_minor": s_minor,
                "remaining_minor": t_minor - s_minor,
                "utilization_bps": util_bps,
                "pace_status": pace,
                "categories": bucket_cats[key],
            }
        )

    total_budgeted = fixed_target + non_monthly_target + flexible_target
    total_spent = bucket_spent["fixed"] + bucket_spent["non_monthly"] + bucket_spent["flexible"]
    safe_to_spend = flexible_target - bucket_spent["flexible"]

    return {
        "month": month,
        "period": period,
        "period_label": period_label,
        "scope": scope,
        "days_in_month": days_in_month,
        "day_of_month": day_of_month,
        "expected_pace_bps": expected_pace_bps,
        "expected_income_minor": expected_income,
        "actual_income_minor": actual_income_minor,
        "total_budgeted_minor": total_budgeted,
        "total_spent_minor": total_spent,
        "flexible_target_minor": flexible_target,
        "flexible_spent_minor": bucket_spent["flexible"],
        "safe_to_spend_minor": safe_to_spend,
        "buckets": buckets_out,
    }


def upsert_flex_budget(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    *,
    month: str,
    expected_income_minor: int,
    buckets: dict[str, dict[str, int]],
    category_mappings: list[dict[str, Any]],
) -> dict[str, Any]:
    _parse_month(month)
    plan = db.scalar(
        select(FlexBudgetPlan).where(
            and_(FlexBudgetPlan.household_id == ctx.household_id, FlexBudgetPlan.month == month)
        )
    )
    fixed_t = int(buckets.get("fixed", {}).get("target_minor", 0))
    nm_t = int(buckets.get("non_monthly", {}).get("target_minor", 0))
    flex_t = int(buckets.get("flexible", {}).get("target_minor", 0))

    if plan is None:
        plan = FlexBudgetPlan(
            household_id=ctx.household_id,
            month=month,
            expected_income_minor=expected_income_minor,
            fixed_target_minor=fixed_t,
            non_monthly_target_minor=nm_t,
            flexible_target_minor=flex_t,
        )
        db.add(plan)
    else:
        plan.expected_income_minor = expected_income_minor
        plan.fixed_target_minor = fixed_t
        plan.non_monthly_target_minor = nm_t
        plan.flexible_target_minor = flex_t

    for mapping in category_mappings:
        cat_id = str(mapping["category_id"])
        bucket_name = str(mapping["bucket"])
        if bucket_name not in BUCKET_LABELS:
            raise ApiError("VALIDATION_ERROR", f"Invalid bucket {bucket_name!r}", status_code=422)
        cat = db.scalar(
            select(Category).where(and_(Category.id == cat_id, Category.household_id == ctx.household_id))
        )
        if cat is None:
            raise ApiError("NOT_FOUND", "Category not found", status_code=404)
        cfg = db.scalar(
            select(CategoryBudgetConfig).where(
                and_(
                    CategoryBudgetConfig.household_id == ctx.household_id,
                    CategoryBudgetConfig.month == month,
                    CategoryBudgetConfig.category_id == cat_id,
                )
            )
        )
        if cfg is None:
            db.add(
                CategoryBudgetConfig(
                    household_id=ctx.household_id,
                    month=month,
                    category_id=cat_id,
                    bucket=bucket_name,
                    target_minor=int(mapping.get("target_minor", 0)),
                )
            )
        else:
            cfg.bucket = bucket_name
            cfg.target_minor = int(mapping.get("target_minor", 0))

    db.commit()
    return get_flex_budget(db, ctx, scope, month)
