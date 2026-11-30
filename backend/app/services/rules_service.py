"""ReDoS-safe Categorization Rules engine (v0.3)."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, CategorizationRule, Category, Transaction
from app.db.repository import ViewerContext
from app.errors import ApiError

MAX_REGEX_LEN = 256
# Reject nested quantifiers / catastrophic backtracking constructs (SEC #31)
_REDOS_PATTERNS = [
    re.compile(r"\([^)]*[+*][^)]*\)\s*[+*{]"),  # e.g. (a+)+, (.*)+, (a+)*
    re.compile(r"\([^)]*\|[^)]*\)\s*[+*{]"),   # e.g. (a|aa)+
    re.compile(r"[+*]\s*[+*]"),                 # e.g. a++ or a**
]


def validate_safe_regex(pattern: str) -> re.Pattern[str]:
    """Validate regex length and reject catastrophic backtracking patterns."""
    if len(pattern) > MAX_REGEX_LEN:
        raise ApiError("VALIDATION_ERROR", f"Regex pattern exceeds {MAX_REGEX_LEN} characters.", status_code=422)
    for bad in _REDOS_PATTERNS:
        if bad.search(pattern):
            raise ApiError("VALIDATION_ERROR", "Unsafe regex pattern rejected (potential ReDoS).", status_code=422)
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise ApiError("VALIDATION_ERROR", f"Invalid regex pattern: {exc}", status_code=422)


_VALID_FIELDS = ("merchant", "description", "any")
_VALID_OPERATORS = ("contains", "equals", "prefix", "regex")
_VALID_COMBINATORS = ("AND", "OR")
_VALID_DIRECTIONS = (None, "inflow", "outflow")


def _is_transfer_category(cat: Category | None) -> bool:
    return (
        cat is not None
        and cat.group_type == "transfer"
        and cat.name.strip().lower() in ("internal transfer", "transfer", "credit card payment")
    )


def _validate_rule_inputs(
    db: Session,
    ctx: ViewerContext,
    *,
    match_field: str,
    match_operator: str,
    match_value: str,
    assign_category_id: str | None,
    account_id: str | None = None,
    match_field_2: str | None = None,
    match_operator_2: str | None = None,
    match_value_2: str | None = None,
    match_combinator: str = "AND",
    amount_direction: str | None = None,
) -> tuple[re.Pattern[str] | None, re.Pattern[str] | None, Category | None, str, str | None]:
    if match_field not in _VALID_FIELDS:
        raise ApiError("VALIDATION_ERROR", "match_field must be merchant, description, or any.", status_code=422)
    if match_operator not in _VALID_OPERATORS:
        raise ApiError("VALIDATION_ERROR", "match_operator must be contains, equals, prefix, or regex.", status_code=422)

    norm_comb = (match_combinator or "AND").strip().upper()
    if norm_comb not in _VALID_COMBINATORS:
        raise ApiError("VALIDATION_ERROR", "match_combinator must be AND or OR.", status_code=422)

    norm_dir = amount_direction.strip().lower() if amount_direction else None
    if norm_dir not in _VALID_DIRECTIONS:
        raise ApiError("VALIDATION_ERROR", "amount_direction must be inflow, outflow, or null.", status_code=422)

    if account_id is not None:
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
            raise ApiError("NOT_FOUND", "Account not found", status_code=404)

    compiled_regex = validate_safe_regex(match_value) if match_operator == "regex" else None

    compiled_regex_2: re.Pattern[str] | None = None
    if match_field_2 is not None and match_field_2 != "":
        if match_field_2 not in _VALID_FIELDS:
            raise ApiError("VALIDATION_ERROR", "match_field_2 must be merchant, description, or any.", status_code=422)
        eff_op2 = match_operator_2 or "contains"
        if eff_op2 not in _VALID_OPERATORS:
            raise ApiError("VALIDATION_ERROR", "match_operator_2 must be contains, equals, prefix, or regex.", status_code=422)
        if eff_op2 == "regex" and match_value_2:
            compiled_regex_2 = validate_safe_regex(match_value_2)
    elif (match_operator_2 or "") == "regex" and match_value_2:
        compiled_regex_2 = validate_safe_regex(match_value_2)

    cat: Category | None = None
    if assign_category_id is not None:
        cat = db.scalar(
            select(Category).where(and_(Category.id == assign_category_id, Category.household_id == ctx.household_id))
        )
        if cat is None:
            raise ApiError("NOT_FOUND", "Category not found", status_code=404)
    return compiled_regex, compiled_regex_2, cat, norm_comb, norm_dir


def create_rule(
    db: Session,
    ctx: ViewerContext,
    *,
    name: str,
    priority: int,
    match_field: str,
    match_operator: str,
    match_value: str,
    assign_category_id: str | None,
    assign_merchant_name: str | None,
    mark_as_transfer: bool,
    account_id: str | None = None,
    match_field_2: str | None = None,
    match_operator_2: str | None = None,
    match_value_2: str | None = None,
    match_combinator: str = "AND",
    amount_direction: str | None = None,
    stop_processing: bool = True,
) -> CategorizationRule:
    _compiled, _compiled2, cat, norm_comb, norm_dir = _validate_rule_inputs(
        db,
        ctx,
        match_field=match_field,
        match_operator=match_operator,
        match_value=match_value,
        assign_category_id=assign_category_id,
        account_id=account_id,
        match_field_2=match_field_2,
        match_operator_2=match_operator_2,
        match_value_2=match_value_2,
        match_combinator=match_combinator,
        amount_direction=amount_direction,
    )
    eff_mark_transfer = bool(mark_as_transfer or _is_transfer_category(cat))
    clean_field_2 = match_field_2 if match_field_2 and match_value_2 else None
    clean_val_2 = match_value_2 if clean_field_2 else None
    clean_op_2 = (match_operator_2 or "contains") if clean_field_2 else None

    rule = CategorizationRule(
        household_id=ctx.household_id,
        name=name.strip(),
        priority=priority,
        match_field=match_field,
        match_operator=match_operator,
        match_value=match_value,
        account_id=account_id,
        match_field_2=clean_field_2,
        match_operator_2=clean_op_2,
        match_value_2=clean_val_2,
        match_combinator=norm_comb,
        amount_direction=norm_dir,
        assign_category_id=assign_category_id,
        assign_merchant_name=assign_merchant_name.strip() if assign_merchant_name else None,
        mark_as_transfer=eff_mark_transfer,
        stop_processing=stop_processing,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


def _matches_field(
    match_field: str,
    match_operator: str,
    match_value: str,
    tx: Transaction,
    compiled_regex: re.Pattern[str] | None,
) -> bool:
    if match_field == "any":
        return _matches_field("merchant", match_operator, match_value, tx, compiled_regex) or _matches_field(
            "description", match_operator, match_value, tx, compiled_regex
        )
    if match_field == "merchant":
        primary = tx.merchant_normalized or tx.merchant_raw or tx.description_raw or ""
        candidates = [primary]
        if tx.merchant_raw and tx.merchant_raw != primary:
            candidates.append(tx.merchant_raw)
    else:
        candidates = [tx.description_raw or tx.merchant_raw or tx.merchant_normalized or ""]

    val_low = match_value.lower()
    val_stripped = match_value.strip().lower()
    for target in candidates:
        if match_operator == "contains" and val_low in target.lower():
            return True
        if match_operator == "equals" and target.strip().lower() == val_stripped:
            return True
        if match_operator == "prefix" and target.lower().startswith(val_low):
            return True
        if match_operator == "regex" and compiled_regex is not None and compiled_regex.search(target) is not None:
            return True
    return False


def _matches_criteria(
    *,
    tx: Transaction,
    account_id: str | None,
    amount_direction: str | None,
    match_field: str,
    match_operator: str,
    match_value: str,
    compiled_regex: re.Pattern[str] | None,
    match_field_2: str | None = None,
    match_operator_2: str | None = None,
    match_value_2: str | None = None,
    match_combinator: str = "AND",
    compiled_regex_2: re.Pattern[str] | None = None,
) -> bool:
    if account_id is not None and tx.account_id != account_id:
        return False
    if amount_direction == "outflow" and tx.amount_minor >= 0:
        return False
    if amount_direction == "inflow" and tx.amount_minor <= 0:
        return False

    c1 = _matches_field(match_field, match_operator, match_value, tx, compiled_regex)
    if match_field_2 and match_value_2:
        c2 = _matches_field(match_field_2, match_operator_2 or "contains", match_value_2, tx, compiled_regex_2)
        if (match_combinator or "AND").upper() == "OR":
            return c1 or c2
        return c1 and c2
    return c1


def _matches_rule(
    rule: CategorizationRule,
    tx: Transaction,
    compiled_regex: re.Pattern[str] | None,
    compiled_regex_2: re.Pattern[str] | None = None,
) -> bool:
    return _matches_criteria(
        tx=tx,
        account_id=rule.account_id,
        amount_direction=rule.amount_direction,
        match_field=rule.match_field,
        match_operator=rule.match_operator,
        match_value=rule.match_value,
        compiled_regex=compiled_regex,
        match_field_2=rule.match_field_2,
        match_operator_2=rule.match_operator_2,
        match_value_2=rule.match_value_2,
        match_combinator=rule.match_combinator,
        compiled_regex_2=compiled_regex_2,
    )


def _would_rule_change_tx(
    tx: Transaction,
    assign_category_id: str | None,
    assign_merchant_name: str | None,
    eff_mark_transfer: bool,
    clear_transfer: bool = False,
) -> bool:
    if assign_category_id is not None and tx.category_id != assign_category_id:
        return True
    if assign_merchant_name is not None and (tx.merchant_normalized or "") != assign_merchant_name:
        return True
    if eff_mark_transfer and (not tx.is_internal_transfer or not tx.is_excluded_from_cashflow):
        return True
    if clear_transfer and (tx.is_internal_transfer or tx.is_excluded_from_cashflow):
        return True
    return False


def _visible_active_txs(db: Session, ctx: ViewerContext) -> list[Transaction]:
    return list(
        db.scalars(
            select(Transaction)
            .join(Account, Transaction.account_id == Account.id)
            .where(
                and_(
                    Account.household_id == ctx.household_id,
                    Account.is_suppressed.is_(False),
                    or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
                    Transaction.status.notin_(("removed", "split_parent")),
                    Transaction.is_quarantined.is_(False),
                )
            )
            .order_by(Transaction.posted_date.desc(), Transaction.id.desc())
        )
    )


def preview_rule(
    db: Session,
    ctx: ViewerContext,
    *,
    match_field: str,
    match_operator: str,
    match_value: str,
    assign_category_id: str | None = None,
    assign_merchant_name: str | None = None,
    mark_as_transfer: bool = False,
    account_id: str | None = None,
    match_field_2: str | None = None,
    match_operator_2: str | None = None,
    match_value_2: str | None = None,
    match_combinator: str = "AND",
    amount_direction: str | None = None,
) -> dict[str, Any]:
    """Evaluate a draft categorization rule without mutating any transactions."""
    compiled_regex, compiled_regex_2, assign_cat, norm_comb, norm_dir = _validate_rule_inputs(
        db,
        ctx,
        match_field=match_field,
        match_operator=match_operator,
        match_value=match_value,
        assign_category_id=assign_category_id,
        account_id=account_id,
        match_field_2=match_field_2,
        match_operator_2=match_operator_2,
        match_value_2=match_value_2,
        match_combinator=match_combinator,
        amount_direction=amount_direction,
    )
    clean_merchant = assign_merchant_name.strip() if assign_merchant_name else None
    eff_mark_transfer = bool(mark_as_transfer or _is_transfer_category(assign_cat))
    clear_transfer = bool(assign_cat is not None and assign_cat.group_type in ("expense", "income") and not eff_mark_transfer)

    cats = list(db.scalars(select(Category).where(Category.household_id == ctx.household_id)))
    cat_name_by_id = {c.id: c.name for c in cats}
    txs = _visible_active_txs(db, ctx)

    matched_count = 0
    would_update_count = 0
    already_matching_count = 0
    will_change_samples: list[dict[str, Any]] = []
    unchanged_samples: list[dict[str, Any]] = []

    for tx in txs:
        if not _matches_criteria(
            tx=tx,
            account_id=account_id,
            amount_direction=norm_dir,
            match_field=match_field,
            match_operator=match_operator,
            match_value=match_value,
            compiled_regex=compiled_regex,
            match_field_2=match_field_2,
            match_operator_2=match_operator_2,
            match_value_2=match_value_2,
            match_combinator=norm_comb,
            compiled_regex_2=compiled_regex_2,
        ):
            continue
        matched_count += 1
        will_change = _would_rule_change_tx(tx, assign_category_id, clean_merchant, eff_mark_transfer, clear_transfer)
        if will_change:
            would_update_count += 1
        else:
            already_matching_count += 1

        curr_cat_name = cat_name_by_id.get(tx.category_id or "", "Uncategorized")
        new_cat_name = (
            assign_cat.name
            if assign_cat is not None
            else ("Internal Transfer" if eff_mark_transfer else curr_cat_name)
        )
        sample = {
            "id": tx.id,
            "posted_date": tx.posted_date.isoformat(),
            "merchant": tx.merchant_normalized or tx.merchant_raw or tx.description_raw or "",
            "description": tx.description_raw or tx.merchant_raw or tx.merchant_normalized or "",
            "amount_minor": tx.amount_minor,
            "current_category_name": curr_cat_name,
            "new_category_name": new_cat_name,
            "will_change": will_change,
        }
        if will_change:
            if len(will_change_samples) < 10:
                will_change_samples.append(sample)
        elif len(unchanged_samples) < 10:
            unchanged_samples.append(sample)

    sample_matches = (will_change_samples + unchanged_samples)[:10]
    return {
        "matched_count": matched_count,
        "would_update_count": would_update_count,
        "already_matching_count": already_matching_count,
        "sample_matches": sample_matches,
    }


def apply_rules(
    db: Session,
    ctx: ViewerContext,
    *,
    dry_run: bool = False,
    rule_id: str | None = None,
) -> dict[str, Any]:
    rule_conds = [CategorizationRule.household_id == ctx.household_id, CategorizationRule.is_active.is_(True)]
    if rule_id is not None:
        rule_conds.append(CategorizationRule.id == rule_id)
    rules = list(
        db.scalars(
            select(CategorizationRule)
            .where(and_(*rule_conds))
            .order_by(CategorizationRule.priority.asc(), CategorizationRule.created_at.asc())
        )
    )
    if not rules:
        return {"matched_count": 0, "updated_count": 0, "dry_run": dry_run}

    compiled: dict[str, re.Pattern[str] | None] = {}
    compiled_2: dict[str, re.Pattern[str] | None] = {}
    for r in rules:
        compiled[r.id] = validate_safe_regex(r.match_value) if r.match_operator == "regex" else None
        compiled_2[r.id] = (
            validate_safe_regex(r.match_value_2)
            if r.match_operator_2 == "regex" and r.match_value_2
            else None
        )

    cat_by_id = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}
    txs = _visible_active_txs(db, ctx)

    matched_count = 0
    updated_count = 0
    for tx in txs:
        tx_changed = False
        for r in rules:
            if _matches_rule(r, tx, compiled[r.id], compiled_2[r.id]):
                matched_count += 1
                assign_cat = cat_by_id.get(r.assign_category_id or "")
                eff_mark_transfer = bool(r.mark_as_transfer or _is_transfer_category(assign_cat))
                clear_transfer = bool(
                    assign_cat is not None and assign_cat.group_type in ("expense", "income") and not eff_mark_transfer
                )
                if _would_rule_change_tx(tx, r.assign_category_id, r.assign_merchant_name, eff_mark_transfer, clear_transfer):
                    tx_changed = True
                    if not dry_run:
                        if r.assign_category_id is not None:
                            tx.category_id = r.assign_category_id
                        if r.assign_merchant_name is not None:
                            tx.merchant_normalized = r.assign_merchant_name
                        if eff_mark_transfer:
                            tx.is_internal_transfer = True
                            tx.is_excluded_from_cashflow = True
                        elif clear_transfer:
                            tx.is_internal_transfer = False
                            tx.is_excluded_from_cashflow = False
                if getattr(r, "stop_processing", True):
                    break
        if tx_changed:
            updated_count += 1

    if not dry_run and updated_count > 0:
        db.commit()

    return {"matched_count": matched_count, "updated_count": updated_count, "dry_run": dry_run}
