"""Cashflow Sankey, account flow graph, ledger network, and cashflow audit facade (v3.4.0)."""

from __future__ import annotations

import copy
import statistics
import time
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import Integer, and_, cast, func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    Category,
    PaystubSnapshot,
    Transaction,
)
from app.db.repository import (
    ScopeType,
    ViewerContext,
    get_account_split_bps,
    scoped_accounts_stmt,
)
from app.services.analytics.shared import (
    _classify_portfolio_account_type,
    _is_equity_trade_text,
    _is_rsu_vest_text,
    _is_schwab_or_equity_account,
    _resolve_cashflow_window,
    attribute_minor,
)

from app.services.analytics.cashflow_audit import compute_cashflow_audit as compute_cashflow_audit
from app.services.analytics.cashflow_flows import (
    compute_account_flow_graph as compute_account_flow_graph,
    compute_ledger_network as compute_ledger_network,
)
from app.services.analytics.cashflow_plan import (
    _EXTERNAL_PAYMENT_RE as _EXTERNAL_PAYMENT_RE,
    _af_expense_macro_bucket as _af_expense_macro_bucket,
    _af_income_bucket_label as _af_income_bucket_label,
    _allocate_retained_cash_to_bank_accounts as _allocate_retained_cash_to_bank_accounts,
    _build_plan_cashflow_summary as _build_plan_cashflow_summary,
    _has_explicit_expense_category as _has_explicit_expense_category,
    _is_external_transfer_payment_text as _is_external_transfer_payment_text,
    _slugify_flow_key as _slugify_flow_key,
    _verify_sankey_balance_sheet as _verify_sankey_balance_sheet,
)

_CASHFLOW_SUMMARY_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_CASHFLOW_SUMMARY_TTL_SECONDS = 15.0
_CASHFLOW_SUMMARY_CACHE_MAX = 64


def _cashflow_state_stamp(db: Session, ctx: ViewerContext) -> tuple[Any, ...]:
    tx_row = db.execute(
        select(
            func.count(Transaction.id),
            func.max(Transaction.created_at),
            func.coalesce(func.sum(Transaction.amount_minor), 0),
            func.coalesce(func.sum(cast(Transaction.is_internal_transfer, Integer)), 0),
            func.coalesce(func.sum(cast(Transaction.is_excluded_from_cashflow, Integer)), 0),
            func.count(Transaction.category_id),
            func.max(Transaction.category_id),
            func.min(Transaction.category_id),
        ).where(Transaction.household_id == ctx.household_id)
    ).one()
    acc_row = db.execute(
        select(
            func.count(Account.id),
            func.max(Account.created_at),
            func.coalesce(func.sum(Account.current_balance_minor), 0),
            func.coalesce(func.sum(cast(Account.is_active, Integer)), 0),
            func.coalesce(func.sum(cast(Account.is_hidden, Integer)), 0),
        ).where(Account.household_id == ctx.household_id)
    ).one()
    ps_row = db.execute(
        select(
            func.count(PaystubSnapshot.id),
            func.max(PaystubSnapshot.created_at),
            func.coalesce(func.sum(PaystubSnapshot.ytd_gross_minor), 0),
        ).where(PaystubSnapshot.household_id == ctx.household_id)
    ).one()
    return (
        int(tx_row[0] or 0),
        tx_row[1],
        int(tx_row[2] or 0),
        int(tx_row[3] or 0),
        int(tx_row[4] or 0),
        int(tx_row[5] or 0),
        tx_row[6],
        tx_row[7],
        int(acc_row[0] or 0),
        acc_row[1],
        int(acc_row[2] or 0),
        int(acc_row[3] or 0),
        int(acc_row[4] or 0),
        int(ps_row[0] or 0),
        ps_row[1],
        int(ps_row[2] or 0),
    )


def _compute_ytd_monthly_income_breakdown(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    target_year: int,
) -> dict[str, Any]:
    """Compute consistent monthly W-2 take-home, RSU net, and payroll retirement flows from latest PaystubSnapshots."""
    base_cond = PaystubSnapshot.household_id == ctx.household_id
    if scope == "mine":
        base_cond = and_(base_cond, PaystubSnapshot.partner_user_id == ctx.user_id)
    elif scope == "partner":
        base_cond = and_(base_cond, PaystubSnapshot.partner_user_id != ctx.user_id)

    stubs = list(
        db.scalars(
            select(PaystubSnapshot)
            .where(and_(base_cond, PaystubSnapshot.tax_year == target_year))
            .order_by(PaystubSnapshot.pay_date.desc(), PaystubSnapshot.created_at.desc())
        )
    )
    if not stubs:
        stubs = list(
            db.scalars(
                select(PaystubSnapshot)
                .where(base_cond)
                .order_by(
                    PaystubSnapshot.tax_year.desc(),
                    PaystubSnapshot.pay_date.desc(),
                    PaystubSnapshot.created_at.desc(),
                )
            )
        )

    latest_by_partner: dict[str, PaystubSnapshot] = {}
    for s in stubs:
        if s.partner_user_id not in latest_by_partner:
            latest_by_partner[s.partner_user_id] = s

    annual_gross = 0
    annual_taxes = 0
    annual_pretax = 0
    annual_401k = 0
    annual_hsa = 0
    annual_aftertax_401k = 0
    annual_er_match = 0
    total_rsu_net = 0
    source_doc_id: str | None = None
    source_doc_title: str | None = None

    for s in latest_by_partner.values():
        if source_doc_id is None and s.source_document_id:
            source_doc_id = s.source_document_id
            source_doc_title = s.source_document_title
        as_is = bool(s.is_full_year_summary) or (s.periods_elapsed >= s.pay_periods_per_year)
        periods_per_yr = max(1, int(s.pay_periods_per_year or 24))
        periods_el = max(1, int(s.periods_elapsed or 1))

        def _val(ytd: int) -> int:
            if as_is:
                return int(ytd or 0)
            return int(
                (Decimal(int(ytd or 0)) * Decimal(periods_per_yr) / Decimal(periods_el)).quantize(
                    Decimal("1"), rounding=ROUND_HALF_EVEN
                )
            )

        has_itemized = any(
            int(v or 0) > 0
            for v in (
                s.ytd_regular_minor,
                s.ytd_bonus_minor,
                s.ytd_rsu_minor,
                s.ytd_hsa_er_seed_minor,
                s.ytd_imputed_minor,
            )
        )
        if has_itemized:
            p_gross = (
                _val(s.ytd_regular_minor)
                + int(s.ytd_bonus_minor or 0)
                + int(s.ytd_rsu_minor or 0)
                + int(s.ytd_hsa_er_seed_minor or 0)
                + int(s.ytd_imputed_minor or 0)
            )
        else:
            p_gross = _val(s.ytd_gross_minor)

        p_taxes = (
            _val(s.ytd_fed_withheld_minor)
            + _val(s.ytd_ca_withheld_minor)
            + _val(s.ytd_ss_withheld_minor)
            + _val(s.ytd_medicare_withheld_minor)
            + _val(s.ytd_ca_vpdi_withheld_minor)
        )
        p_401k = _val(s.ytd_pretax_401k_minor)
        p_hsa = _val(s.ytd_pretax_hsa_minor)
        p_health_fsa = _val(s.ytd_pretax_health_fsa_minor)
        p_pretax = p_401k + p_hsa + p_health_fsa
        p_aftertax = _val(s.ytd_aftertax_401k_minor)
        p_er_match = _val(s.ytd_employer_401k_match_minor)
        p_rsu_gross = int(s.ytd_rsu_minor or 0)

        eff_rate = (Decimal(p_taxes) / Decimal(p_gross)) if p_gross > 0 else Decimal("0")
        p_rsu_net = (
            max(
                0,
                int((Decimal(p_rsu_gross) * (Decimal("1") - eff_rate)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)),
            )
            if p_rsu_gross > 0
            else 0
        )

        annual_gross += p_gross
        annual_taxes += p_taxes
        annual_pretax += p_pretax
        annual_401k += p_401k
        annual_hsa += p_hsa
        annual_aftertax_401k += p_aftertax
        annual_er_match += p_er_match
        total_rsu_net += p_rsu_net

    monthly_payroll_retirement_minor = int(
        (Decimal(annual_401k + annual_hsa + annual_aftertax_401k + annual_er_match) / Decimal("12")).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
    )
    monthly_rsu_minor = int(
        (Decimal(total_rsu_net) / Decimal("12")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
    )
    monthly_net_total = int(
        (Decimal(max(0, annual_gross - annual_taxes - annual_pretax - annual_aftertax_401k)) / Decimal("12")).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
    )
    monthly_salary_net_minor = max(0, monthly_net_total - monthly_rsu_minor)
    has_paystubs = (monthly_salary_net_minor + monthly_rsu_minor + monthly_payroll_retirement_minor) > 0
    return {
        "has_paystubs": has_paystubs,
        "monthly_salary_net_minor": monthly_salary_net_minor,
        "monthly_rsu_minor": monthly_rsu_minor,
        "monthly_payroll_retirement_minor": monthly_payroll_retirement_minor,
        "source_document_id": source_doc_id,
        "source_document_title": source_doc_title,
    }


def _compute_expense_coverage_bounds(
    db: Session,
    acc_ids: list[str],
    selected_month: str,
) -> dict[str, Any]:
    """Determine earliest/latest months with complete expense coverage and available trailing months."""
    empty = {
        "earliest_valid_month": None,
        "latest_valid_month": None,
        "available_months_through_selected": None,
    }
    if not acc_ids:
        return empty

    ym_expr = func.strftime("%Y-%m", Transaction.posted_date)
    rows = db.execute(
        select(
            ym_expr.label("ym"),
            func.count(Transaction.id),
            func.coalesce(func.sum(-Transaction.amount_minor), 0),
            func.min(Transaction.posted_date),
        )
        .where(
            and_(
                Transaction.account_id.in_(acc_ids),
                Transaction.amount_minor < 0,
                Transaction.status.notin_(("removed", "split_parent")),
                Transaction.is_internal_transfer.is_(False),
                Transaction.is_excluded_from_cashflow.is_(False),
                Transaction.is_quarantined.is_(False),
            )
        )
        .group_by(ym_expr)
    ).all()

    month_stats: list[tuple[str, int, int, int]] = []
    for ym, cnt, spend, min_dt in rows:
        if not ym:
            continue
        if hasattr(min_dt, "day"):
            min_day = int(min_dt.day)
        else:
            try:
                min_day = int(str(min_dt)[8:10])
            except Exception:
                min_day = 1
        month_stats.append((str(ym), int(cnt or 0), int(spend or 0), min_day))
    if not month_stats:
        return empty

    median_spend = statistics.median([spend for _ym, _cnt, spend, _md in month_stats])
    spend_thresh = max(10_000, int(median_spend * 0.20))
    candidates = sorted(
        [(ym, cnt, spend, min_day) for ym, cnt, spend, min_day in month_stats if cnt >= 3 or spend >= spend_thresh],
        key=lambda t: t[0],
    )
    if len(month_stats) >= 2:
        while len(candidates) > 1:
            _ym0, _cnt0, spend0, min_day0 = candidates[0]
            if spend0 < int(median_spend * 0.35) or (min_day0 > 7 and spend0 < int(median_spend * 0.65)):
                candidates.pop(0)
            else:
                break
    valid_months = [ym for ym, _cnt, _spend, _md in candidates]
    if not valid_months:
        valid_months = [ym for ym, _cnt, _spend, _md in month_stats]

    earliest = min(valid_months)
    latest = max(valid_months)
    avail: int | None
    try:
        sel_y, sel_m = int(selected_month[:4]), int(selected_month[5:7])
        ear_y, ear_m = int(earliest[:4]), int(earliest[5:7])
        if selected_month >= earliest:
            avail = max(1, (sel_y - ear_y) * 12 + (sel_m - ear_m) + 1)
        else:
            avail = 0
    except Exception:
        avail = None

    return {
        "earliest_valid_month": earliest,
        "latest_valid_month": latest,
        "available_months_through_selected": avail,
    }


def compute_cashflow_summary(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    month: str,
    months: int | None = None,
    include_transfers: bool = False,
    source: str = "auto",
) -> dict:
    if source == "plan":
        plan = _build_plan_cashflow_summary(db, ctx, scope, month, include_transfers, months=max(1, months or 1))
        acc_ids = [a.id for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
        plan["data_coverage"] = _compute_expense_coverage_bounds(db, acc_ids, month)
        return plan

    from app.services.read_cache import cached_call

    return cached_call(
        "cashflow_summary",
        ctx,
        scope,
        (id(db.get_bind()), month, months, include_transfers, source),
        lambda: _compute_cashflow_summary_uncached(
            db,
            ctx,
            scope,
            month,
            months=months,
            include_transfers=include_transfers,
            source=source,
        ),
    )


def _compute_cashflow_summary_uncached(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    month: str,
    months: int | None = None,
    include_transfers: bool = False,
    source: str = "auto",
) -> dict:
    start, end = _resolve_cashflow_window(month, months)
    span = max(1, months or 1)

    stamp = _cashflow_state_stamp(db, ctx)
    cache_key = (
        id(db.get_bind()),
        ctx.household_id,
        ctx.user_id,
        scope,
        month,
        months,
        include_transfers,
        source,
        *stamp,
    )
    now_ts = time.monotonic()
    cached_entry = _CASHFLOW_SUMMARY_CACHE.get(cache_key)
    if cached_entry is not None:
        cached_ts, cached_val = cached_entry
        if (now_ts - cached_ts) < _CASHFLOW_SUMMARY_TTL_SECONDS:
            return copy.deepcopy(cached_val)

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())
    coverage = _compute_expense_coverage_bounds(db, acc_ids, month)

    if not acc_ids:
        if source == "auto":
            plan = _build_plan_cashflow_summary(db, ctx, scope, month, include_transfers, months=span)
            if plan["sankey_nodes"]:
                plan["data_coverage"] = coverage
                return plan
        return {
            "month": month,
            "period_start": start.isoformat(),
            "period_end": (end - timedelta(days=1)).isoformat(),
            "period_months": span,
            "data_source": "actuals",
            "income_source": "transactions",
            "data_coverage": coverage,
            "include_transfers": include_transfers,
            "income_minor": 0,
            "expense_minor": 0,
            "income_total_minor": 0,
            "expense_total_minor": 0,
            "net_cashflow_minor": 0,
            "savings_rate_bps": None,
            "by_category": [],
            "sankey_nodes": [],
            "sankey_links": [],
            "account_flow_nodes": [],
            "account_flow_links": [],
        }

    tx_conds = [
        Transaction.account_id.in_(acc_ids),
        Transaction.posted_date >= start,
        Transaction.posted_date < end,
        Transaction.status.notin_(("removed", "split_parent")),
        Transaction.is_excluded_from_cashflow.is_(False),
        Transaction.is_quarantined.is_(False),
    ]
    if not include_transfers:
        tx_conds.append(Transaction.is_internal_transfer.is_(False))

    txs = list(db.scalars(select(Transaction).where(and_(*tx_conds))))
    if not txs and source == "auto":
        plan = _build_plan_cashflow_summary(db, ctx, scope, month, include_transfers, months=span)
        if plan["sankey_nodes"]:
            plan["data_coverage"] = coverage
            return plan
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}

    income_minor = 0
    expense_minor = 0
    by_cat: dict[str | None, int] = defaultdict(int)
    income_by_bucket: dict[str, int] = defaultdict(int)
    income_cats_by_bucket: dict[str, set[str]] = defaultdict(set)
    income_txs_by_bucket: dict[str, list[str]] = defaultdict(list)
    expense_by_cat: dict[str | None, int] = defaultdict(int)
    expense_txs_by_cat: dict[str | None, list[str]] = defaultdict(list)
    external_payment_minor = 0
    external_payment_tx_ids: list[str] = []
    all_tx_ids: list[str] = []

    def _income_bucket_label(
        tx: Transaction,
        cat: Category | None,
        matched_rsu_ids: set[str] | None = None,
        acc: Account | None = None,
    ) -> str:
        if tx.is_internal_transfer and include_transfers:
            return "Transfers In"
        cl = (cat.name if cat else "").lower()
        dl = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
        combined = f"{cl} {dl}"
        if (matched_rsu_ids and tx.id in matched_rsu_ids) or _is_rsu_vest_text(combined):
            return "RSU / Equity Vesting"
        if any(k in combined for k in ("dividend", "interest", "investment", "capital gain", "distribution")):
            return "Investments & Dividends"
        if any(
            k in combined
            for k in ("payroll", "direct dep", "salary", "paycheck", "wages", "bonus", "gusto", "adp", "workday")
        ) or (cat is not None and cat.group_type == "income" and "income" in cl):
            return "Salary & Payroll"
        if _is_schwab_or_equity_account(acc) and not tx.is_internal_transfer and not _is_equity_trade_text(dl):
            return "RSU / Equity Vesting"
        return "Other Income"

    def _expense_macro_bucket(cat_name: str) -> str:
        cl = cat_name.lower()
        if any(k in cl for k in ("housing", "rent", "mortgage", "utilities", "internet", "electric", "water", "hoa", "property", "home")):
            return "Housing & Utilities"
        if any(k in cl for k in ("grocer", "food", "dining", "restaurant", "coffee", "cafe", "delivery", "bar")):
            return "Food & Dining"
        if any(k in cl for k in ("travel", "flight", "hotel", "airline", "uber", "lyft", "transit", "gas", "auto", "car", "parking", "toll", "transport")):
            return "Travel & Transport"
        if any(k in cl for k in ("health", "medical", "dental", "pharmacy", "insurance", "childcare", "education", "tuition", "529", "debt", "loan", "student", "credit")):
            return "Health, Family & Debt"
        if any(k in cl for k in ("shop", "retail", "cloth", "apparel", "electronic", "entertain", "subscri", "stream", "personal", "fitness", "gym", "lifestyle")):
            return "Shopping & Lifestyle"
        return cat_name or "Uncategorized"

    from app.services.tx_classifier import build_classification_context, classify_transaction_role

    clf_ctx = build_classification_context(db, ctx, scope, txs, accounts=accounts, cats=cats)
    inv_accounts = clf_ctx.inv_accounts
    dep_accounts = clf_ctx.dep_accounts
    pair_acc_by_tx_id = clf_ctx.pair_acc_by_tx_id
    inv_ids = clf_ctx.inv_ids
    tx_id_set = {t.id for t in txs}

    # Cross-check RSU / Equity vesting rows on investment accounts (including internal_transfer / excluded rows)
    inv_vest_txs: list[Transaction] = []
    matched_rsu_tx_ids: set[str] = set()
    if inv_ids:
        cand_inv_pos = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(list(inv_ids)),
                        Transaction.amount_minor > 0,
                        Transaction.posted_date >= start,
                        Transaction.posted_date < end,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )
        for itx in cand_inv_pos:
            idesc = f"{itx.merchant_normalized or ''} {itx.description_raw or ''} {itx.merchant_raw or ''}"
            if _is_rsu_vest_text(idesc):
                inv_vest_txs.append(itx)

        if inv_vest_txs:
            for tx in txs:
                if tx.amount_minor > 0 and not acc_map[tx.account_id].is_liability:
                    for itx in inv_vest_txs:
                        if itx.amount_minor == tx.amount_minor and abs((itx.posted_date - tx.posted_date).days) <= 5:
                            matched_rsu_tx_ids.add(tx.id)
                            break

    for tx in txs:
        acc = acc_map[tx.account_id]
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
        amt = attribute_minor(tx.amount_minor, split_bps)
        cat = cats.get(tx.category_id) if tx.category_id else None
        cid_key = tx.category_id or "__uncategorized__"
        if len(all_tx_ids) < 200:
            all_tx_ids.append(tx.id)
        role = classify_transaction_role(
            tx,
            acc,
            cat,
            accounts=accounts,
            inv_accounts=inv_accounts,
            dep_accounts=dep_accounts,
            pair_acc_by_tx_id=pair_acc_by_tx_id,
            include_transfers=include_transfers,
        )
        if role in ("equity_trade", "internal_transfer", "investment_contribution"):
            continue
        if role == "expense_offset":
            expense_minor -= amt
            expense_by_cat[tx.category_id] -= amt
            if len(expense_txs_by_cat[tx.category_id]) < 200:
                expense_txs_by_cat[tx.category_id].append(tx.id)
        elif role == "external_income":
            income_minor += amt
            ib = _income_bucket_label(tx, cat, matched_rsu_tx_ids, acc=acc)
            income_by_bucket[ib] += amt
            income_cats_by_bucket[ib].add(cid_key)
            if len(income_txs_by_bucket[ib]) < 200:
                income_txs_by_bucket[ib].append(tx.id)
        elif role == "external_expense" and amt < 0:
            abs_amt = abs(amt)
            expense_minor += abs_amt
            if not tx.transfer_pair_tx_id and not tx.is_internal_transfer and not _has_explicit_expense_category(cat) and _is_external_transfer_payment_text(tx):
                external_payment_minor += abs_amt
                if len(external_payment_tx_ids) < 200:
                    external_payment_tx_ids.append(tx.id)
            else:
                exp_cat_key = tx.category_id
                if cat is not None and (
                    cat.group_type == "income"
                    or cat.name.strip().lower() in ("income", "salary", "payroll", "other income", "rsu / equity vesting")
                ):
                    desc_l = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
                    exp_cat_key = "__income_outflow_tax__" if any(k in desc_l for k in ("tax", "withhold", "irs", "ftb")) else "__income_outflow_other__"
                expense_by_cat[exp_cat_key] += abs_amt
                if len(expense_txs_by_cat[exp_cat_key]) < 200:
                    expense_txs_by_cat[exp_cat_key].append(tx.id)
        by_cat[tx.category_id] += amt

    target_year = (end - timedelta(days=1)).year
    ytd_breakdown = (
        _compute_ytd_monthly_income_breakdown(db, ctx, scope, target_year)
        if source == "auto"
        else {"has_paystubs": False}
    )
    use_ytd_income = bool(source == "auto" and ytd_breakdown.get("has_paystubs"))

    from app.services.cashflow_service import compute_final_destination_savings_flows

    dest_flows = compute_final_destination_savings_flows(db, ctx, scope, start, end)
    total_dest_flows = sum(int(f["amount_minor"]) for f in dest_flows)

    income_meta_by_bucket: dict[str, dict[str, Any]] = {}
    if use_ytd_income:
        # Replace erratic bank payroll / RSU deposit buckets with consistent duration-scaled W-2/YTD buckets
        for bkt_key in ("Salary & Payroll", "RSU / Equity Vesting", "Payroll Retirement & HSA"):
            income_by_bucket.pop(bkt_key, None)
            income_cats_by_bucket.pop(bkt_key, None)
            income_txs_by_bucket.pop(bkt_key, None)

        ytd_meta = {
            "provenance": "model_ytd",
            "source_document_id": ytd_breakdown.get("source_document_id"),
            "source_document_title": ytd_breakdown.get("source_document_title"),
            "model_items": [],
        }
        sal_amt = int(ytd_breakdown["monthly_salary_net_minor"]) * span
        if sal_amt > 0:
            income_by_bucket["Salary & Payroll"] = sal_amt
            income_meta_by_bucket["Salary & Payroll"] = dict(ytd_meta)
        rsu_amt = int(ytd_breakdown["monthly_rsu_minor"]) * span
        if rsu_amt > 0:
            income_by_bucket["RSU / Equity Vesting"] = rsu_amt
            income_meta_by_bucket["RSU / Equity Vesting"] = dict(ytd_meta)
        ret_amt = int(ytd_breakdown["monthly_payroll_retirement_minor"]) * span
        if ret_amt > 0:
            income_by_bucket["Payroll Retirement & HSA"] = ret_amt
            income_meta_by_bucket["Payroll Retirement & HSA"] = dict(ytd_meta)

        income_minor = sum(income_by_bucket.values())
    else:
        # Surface RSU/equity vesting rows on investment accounts not already counted in txs
        for itx in inv_vest_txs:
            if itx.id in tx_id_set:
                continue
            acc = acc_map[itx.account_id]
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            amt = attribute_minor(itx.amount_minor, split_bps)
            if amt <= 0:
                continue
            income_minor += amt
            income_by_bucket["RSU / Equity Vesting"] += amt
            income_cats_by_bucket["RSU / Equity Vesting"].add(itx.category_id or "__uncategorized__")
            if len(income_txs_by_bucket["RSU / Equity Vesting"]) < 200:
                income_txs_by_bucket["RSU / Equity Vesting"].append(itx.id)
            if len(all_tx_ids) < 200:
                all_tx_ids.append(itx.id)
            by_cat[itx.category_id] += amt

        model_payroll_flows = [
            f for f in dest_flows if int(f.get("off_bank_payroll_minor") or 0) > 0 and f.get("provenance") in ("model", "model_ytd")
        ]
        tier2_payroll_amt = sum(int(f.get("off_bank_payroll_minor") or 0) for f in model_payroll_flows)
        tier2_rsu_amt = sum(int(f.get("off_bank_rsu_minor") or 0) for f in dest_flows)
        if tier2_payroll_amt > 0:
            p_doc_id = next((f.get("source_document_id") for f in model_payroll_flows if f.get("source_document_id")), None)
            p_doc_title = next((f.get("source_document_title") for f in model_payroll_flows if f.get("source_document_title")), None)
            p_items = [
                it
                for f in model_payroll_flows
                for it in (f.get("model_items") or [])
                if it.get("source") in ("payroll_pretax", "payroll_aftertax", "employer_match")
            ]
            income_minor += tier2_payroll_amt
            income_by_bucket["Payroll Retirement & HSA"] += tier2_payroll_amt
            income_meta_by_bucket["Payroll Retirement & HSA"] = {
                "provenance": "model_ytd" if p_doc_id else "model",
                "source_document_id": p_doc_id,
                "source_document_title": p_doc_title,
                "model_items": p_items,
            }
        else:
            paystub_payroll_flows = [
                f for f in dest_flows if int(f.get("off_bank_payroll_minor") or 0) > 0 and f.get("provenance") == "paystub"
            ]
            paystub_payroll_amt = sum(int(f.get("off_bank_payroll_minor") or 0) for f in paystub_payroll_flows)
            if paystub_payroll_amt > 0 and total_dest_flows > max(0, income_minor - expense_minor):
                income_minor += paystub_payroll_amt
                income_by_bucket["Payroll Retirement & HSA"] += paystub_payroll_amt
                income_meta_by_bucket["Payroll Retirement & HSA"] = {
                    "provenance": "paystub",
                    "source_document_id": None,
                    "source_document_title": None,
                    "model_items": [],
                }

        if tier2_rsu_amt > 0 and income_by_bucket.get("RSU / Equity Vesting", 0) == 0:
            rsu_flows = [f for f in dest_flows if int(f.get("off_bank_rsu_minor") or 0) > 0]
            r_doc_id = next((f.get("source_document_id") for f in rsu_flows if f.get("source_document_id")), None)
            r_doc_title = next((f.get("source_document_title") for f in rsu_flows if f.get("source_document_title")), None)
            r_items = [
                it
                for f in rsu_flows
                for it in (f.get("model_items") or [])
                if it.get("source") == "payroll_rsu"
            ]
            income_minor += tier2_rsu_amt
            income_by_bucket["RSU / Equity Vesting"] += tier2_rsu_amt
            income_meta_by_bucket["RSU / Equity Vesting"] = {
                "provenance": "model_ytd" if r_doc_id else "model",
                "source_document_id": r_doc_id,
                "source_document_title": r_doc_title,
                "model_items": r_items,
            }

        # Paystub RSU fallback when no RSU vest tx was recorded in [start, end) and Tier 2 did not provide RSU
        if income_by_bucket.get("RSU / Equity Vesting", 0) == 0:
            from app.services.cashflow_service import infer_monthly_investment_flows

            for flow in infer_monthly_investment_flows(db, ctx, scope=scope, months=span):
                if "Paystub RSU" in flow.get("basis_label", "") and int(flow.get("monthly_amount_minor", 0)) > 0:
                    rsu_amt = int(flow["monthly_amount_minor"]) * span
                    income_minor += rsu_amt
                    income_by_bucket["RSU / Equity Vesting"] += rsu_amt

    net_cashflow_minor = income_minor - expense_minor
    savings_rate_bps = None
    if income_minor > 0:
        savings_rate_bps = int(
            (Decimal(net_cashflow_minor) * Decimal("10000") / Decimal(income_minor)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )

    by_category = []
    for cat_id, total_minor in sorted(by_cat.items(), key=lambda kv: abs(kv[1]), reverse=True):
        cat = cats.get(cat_id) if cat_id else None
        by_category.append(
            {
                "category_id": cat_id,
                "category_name": cat.name if cat else "Uncategorized",
                "group_type": cat.group_type if cat else ("income" if total_minor > 0 else "expense"),
                "amount_minor": total_minor,
            }
        )

    # 4-Level Bucket Sankey:
    # Level 0: Income Sources (+ From Existing Savings when deficit or dest_flows > surplus)
    # Level 1: Total Income (exact income_minor)
    # Level 2: Total Expenses (exact expense_minor) + Investments & Savings
    # Level 3: Macro Expense Buckets / External Payments / Other Expenses + Per-Account Investment Flows / Unallocated Cash
    # Level 4: Leaf Expense Categories

    if income_minor >= expense_minor:
        surplus_minor = income_minor - expense_minor
        savings_from_income = surplus_minor
        savings_from_tapped = max(0, total_dest_flows - surplus_minor)
        savings_node_amount = savings_from_income + savings_from_tapped
        expense_from_income = expense_minor
        expense_from_tapped = 0
    else:
        savings_from_income = 0
        savings_from_tapped = total_dest_flows
        savings_node_amount = total_dest_flows
        expense_from_income = income_minor
        expense_from_tapped = expense_minor - income_minor

    tapped_total = expense_from_tapped + savings_from_tapped
    lvl_offset = 1 if tapped_total > 0 else 0

    sankey_nodes: list[dict] = []
    sankey_links: list[dict] = []
    node_ids: set[str] = set()
    hub_amount = (
        (income_minor + tapped_total)
        if tapped_total > 0
        else (income_minor if income_minor > 0 else max(expense_minor, savings_node_amount))
    )

    def _add_node(
        nid: str,
        label: str,
        level: int,
        kind: str,
        amount: int,
        color: str,
        *,
        category_ids: list[str] | None = None,
        tx_ids: list[str] | None = None,
        account_id: str | None = None,
        provenance: str | None = None,
        source_document_id: str | None = None,
        source_document_title: str | None = None,
        model_items: list[dict] | None = None,
    ) -> None:
        if nid in node_ids or amount <= 0:
            return
        node_ids.add(nid)
        pct_bps = (
            int((Decimal(amount) * Decimal("10000") / Decimal(hub_amount)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if hub_amount > 0
            else None
        )
        node_obj: dict[str, Any] = {
            "id": nid,
            "label": label,
            "level": level,
            "kind": kind,
            "amount_minor": amount,
            "color": color,
            "pct_of_income_bps": pct_bps,
            "category_ids": category_ids or [],
            "tx_ids": (tx_ids or [])[:200],
            "account_id": account_id,
        }
        if provenance is not None:
            node_obj["provenance"] = provenance
        if source_document_id is not None:
            node_obj["source_document_id"] = source_document_id
        if source_document_title is not None:
            node_obj["source_document_title"] = source_document_title
        if model_items:
            node_obj["model_items"] = model_items
        sankey_nodes.append(node_obj)

    if income_minor > 0 or expense_minor > 0 or savings_node_amount > 0:
        if income_minor > 0:
            _add_node("hub-income", "Total Income", 1, "hub", income_minor, "#059669", tx_ids=all_tx_ids)
            for idx, (src_label, val) in enumerate(sorted(income_by_bucket.items(), key=lambda kv: kv[1], reverse=True)):
                if val <= 0:
                    continue
                src_id = f"src-bucket-{idx}"
                src_color = "#8B5CF6" if src_label == "RSU / Equity Vesting" else "#10B981"
                meta = income_meta_by_bucket.get(src_label, {})
                _add_node(
                    src_id,
                    src_label,
                    0,
                    "source",
                    val,
                    src_color,
                    category_ids=sorted(income_cats_by_bucket[src_label]),
                    tx_ids=income_txs_by_bucket[src_label],
                    provenance=meta.get("provenance"),
                    source_document_id=meta.get("source_document_id"),
                    source_document_title=meta.get("source_document_title"),
                    model_items=meta.get("model_items"),
                )
                sankey_links.append({"source": src_id, "target": "hub-income", "amount_minor": val})

        if tapped_total > 0:
            _add_node("src-tapped-savings", "From Existing Savings", 1, "source", tapped_total, "#0EA5E9")
            pool_total = income_minor + tapped_total
            _add_node("hub-cash-pool", "Total Cash Available", 2, "hub", pool_total, "#0284C7", tx_ids=all_tx_ids)
            if income_minor > 0:
                sankey_links.append({"source": "hub-income", "target": "hub-cash-pool", "amount_minor": income_minor})
            sankey_links.append({"source": "src-tapped-savings", "target": "hub-cash-pool", "amount_minor": tapped_total})

        if expense_minor > 0:
            _add_node("out-expenses", "Total Expenses", 2 + lvl_offset, "category", expense_minor, "#F97316")
            if tapped_total > 0:
                sankey_links.append({"source": "hub-cash-pool", "target": "out-expenses", "amount_minor": expense_minor})
            elif expense_from_income > 0:
                sankey_links.append({"source": "hub-income", "target": "out-expenses", "amount_minor": expense_from_income})

        if savings_node_amount > 0:
            _add_node("out-savings", "Investments & Savings", 2 + lvl_offset, "savings", savings_node_amount, "#2563EB")
            if tapped_total > 0:
                sankey_links.append({"source": "hub-cash-pool", "target": "out-savings", "amount_minor": savings_node_amount})
            elif savings_from_income > 0:
                sankey_links.append({"source": "hub-income", "target": "out-savings", "amount_minor": savings_from_income})

            dest_children: list[dict[str, Any]] = []
            for i_idx, flow in enumerate(dest_flows):
                flow_amt = int(flow["amount_minor"])
                if flow_amt <= 0:
                    continue
                dest_children.append(
                    {
                        "id": f"sub-inv-{i_idx}",
                        "label": str(flow["account_name"])[:40],
                        "amount": flow_amt,
                        "color": "#8B5CF6",
                        "account_id": flow["account_id"],
                        "tx_ids": list(flow.get("tx_ids") or []),
                        "provenance": flow.get("provenance"),
                        "source_document_id": flow.get("source_document_id"),
                        "source_document_title": flow.get("source_document_title"),
                        "model_items": flow.get("model_items") or [],
                    }
                )
            unalloc_sav = savings_node_amount - total_dest_flows
            if unalloc_sav > 0:
                bank_acc_ids = {
                    a.id
                    for a in accounts
                    if not a.is_liability
                    and (a.account_class or "").lower() == "depository"
                    and _classify_portfolio_account_type(a) not in ("hsa", "education")
                }
                period_net_by_acc: dict[str, int] = defaultdict(int)
                for tx in txs:
                    if tx.account_id in bank_acc_ids:
                        period_net_by_acc[tx.account_id] += int(tx.amount_minor)
                for ra in _allocate_retained_cash_to_bank_accounts(
                    accounts, unalloc_sav, period_net_by_acc=period_net_by_acc
                ):
                    existing_ch = next(
                        (ch for ch in dest_children if ra["account_id"] and ch.get("account_id") == ra["account_id"]),
                        None,
                    )
                    if existing_ch is not None:
                        existing_ch["amount"] += ra["amount_minor"]
                    else:
                        dest_children.append(
                            {
                                "id": f"sub-bank-{ra['account_id'] or 'reserve'}",
                                "label": ra["label"],
                                "amount": ra["amount_minor"],
                                "color": "#10B981",
                                "account_id": ra["account_id"],
                                "tx_ids": [],
                                "provenance": None,
                                "source_document_id": None,
                                "source_document_title": None,
                                "model_items": [],
                            }
                        )
            if len(dest_children) >= 1:
                for ch in dest_children:
                    _add_node(
                        ch["id"],
                        ch["label"],
                        3 + lvl_offset,
                        "subcategory",
                        ch["amount"],
                        ch["color"],
                        account_id=ch["account_id"],
                        tx_ids=ch["tx_ids"],
                        provenance=ch["provenance"],
                        source_document_id=ch["source_document_id"],
                        source_document_title=ch["source_document_title"],
                        model_items=ch["model_items"],
                    )
                    sankey_links.append({"source": "out-savings", "target": ch["id"], "amount_minor": ch["amount"]})

        # Dynamic elevation: keep Other Expenses strictly < 10% of expense_minor, with NO Level 3 children
        bucket_totals: dict[str, int] = defaultdict(int)
        bucket_cats: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        bucket_cat_ids: dict[str, set[str]] = defaultdict(set)
        bucket_tx_ids: dict[str, list[str]] = defaultdict(list)
        cat_label_to_ids: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        cat_label_to_txs: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))

        for cat_id, val in expense_by_cat.items():
            if val <= 0:
                continue
            if cat_id == "__income_outflow_tax__":
                cat_label = "Taxes & Withholding"
            elif cat_id == "__income_outflow_other__":
                cat_label = "Other Expenses"
            else:
                cat = cats.get(cat_id) if cat_id else None
                cat_label = cat.name if cat else "Uncategorized"
            cid_key = cat_id or "__uncategorized__"
            bkt = _expense_macro_bucket(cat_label)
            bucket_totals[bkt] += val
            bucket_cats[bkt][cat_label] += val
            bucket_cat_ids[bkt].add(cid_key)
            cat_label_to_ids[bkt][cat_label].add(cid_key)
            for tid in expense_txs_by_cat.get(cat_id, []):
                if len(bucket_tx_ids[bkt]) < 200:
                    bucket_tx_ids[bkt].append(tid)
                if len(cat_label_to_txs[bkt][cat_label]) < 200:
                    cat_label_to_txs[bkt][cat_label].append(tid)

        sorted_buckets = sorted(bucket_totals.items(), key=lambda kv: kv[1], reverse=True)
        elevated: list[tuple[str, int]] = []
        total_exp = sum(v for _, v in sorted_buckets)
        other_total = total_exp
        for bkt_label, b_val in sorted_buckets:
            if other_total * 10 < total_exp and len(elevated) >= 1:
                break
            elevated.append((bkt_label, b_val))
            other_total -= b_val

        elevated_names = {b for b, _ in elevated}
        cat_palette = ["#F97316", "#FB7185", "#A855F7", "#F59E0B", "#EC4899", "#64748B"]
        sub_palette = ["#FB923C", "#FDA4AF", "#C084FC", "#FBBF24", "#F472B6", "#94A3B8"]
        for m_idx, (macro_label, m_val) in enumerate(elevated):
            if m_val <= 0:
                continue
            macro_id = f"macro-{m_idx}"
            _add_node(
                macro_id,
                macro_label,
                3 + lvl_offset,
                "category",
                m_val,
                cat_palette[m_idx % len(cat_palette)],
                category_ids=sorted(bucket_cat_ids[macro_label]),
                tx_ids=bucket_tx_ids[macro_label],
            )
            sankey_links.append({"source": "out-expenses", "target": macro_id, "amount_minor": m_val})

            sorted_cats = sorted(bucket_cats[macro_label].items(), key=lambda kv: kv[1], reverse=True)
            if len(sorted_cats) >= 2:
                kept_cats: list[tuple[str, int]] = []
                dust_val = 0
                dust_cids: set[str] = set()
                dust_tids: list[str] = []
                for c_idx, (cat_label, c_val) in enumerate(sorted_cats):
                    if c_idx < 5 and c_val * 50 >= m_val:  # >= 2% of bucket
                        kept_cats.append((cat_label, c_val))
                    else:
                        dust_val += c_val
                        dust_cids.update(cat_label_to_ids[macro_label][cat_label])
                        for tid in cat_label_to_txs[macro_label][cat_label]:
                            if len(dust_tids) < 200:
                                dust_tids.append(tid)
                if not kept_cats and sorted_cats:
                    kept_cats = sorted_cats[:4]
                    dust_val = sum(v for _, v in sorted_cats[4:])
                    dust_cids = set()
                    dust_tids = []
                    for cl, _ in sorted_cats[4:]:
                        dust_cids.update(cat_label_to_ids[macro_label][cl])
                        for tid in cat_label_to_txs[macro_label][cl]:
                            if len(dust_tids) < 200:
                                dust_tids.append(tid)
                for c_idx, (cat_label, c_val) in enumerate(kept_cats):
                    if c_val <= 0:
                        continue
                    sub_id = f"sub-macro-{m_idx}-{c_idx}"
                    _add_node(
                        sub_id,
                        cat_label,
                        4 + lvl_offset,
                        "subcategory",
                        c_val,
                        sub_palette[m_idx % len(sub_palette)],
                        category_ids=sorted(cat_label_to_ids[macro_label][cat_label]),
                        tx_ids=cat_label_to_txs[macro_label][cat_label],
                    )
                    sankey_links.append({"source": macro_id, "target": sub_id, "amount_minor": c_val})
                if dust_val > 0:
                    sub_other_id = f"sub-macro-{m_idx}-other"
                    _add_node(
                        sub_other_id,
                        f"Other {macro_label}",
                        4 + lvl_offset,
                        "subcategory",
                        dust_val,
                        sub_palette[m_idx % len(sub_palette)],
                        category_ids=sorted(dust_cids),
                        tx_ids=dust_tids,
                    )
                    sankey_links.append({"source": macro_id, "target": sub_other_id, "amount_minor": dust_val})

        if external_payment_minor > 0:
            _add_node(
                "macro-external-payments",
                "External Payments",
                3 + lvl_offset,
                "external_payment",
                external_payment_minor,
                "#EA580C",
                category_ids=[],
                tx_ids=external_payment_tx_ids,
            )
            sankey_links.append(
                {
                    "source": "out-expenses",
                    "target": "macro-external-payments",
                    "amount_minor": external_payment_minor,
                    "flow_type": "external_payment",
                }
            )

        if other_total > 0:
            other_cids: set[str] = set()
            other_tids: list[str] = []
            for bkt_label, _ in sorted_buckets:
                if bkt_label not in elevated_names:
                    other_cids.update(bucket_cat_ids[bkt_label])
                    for tid in bucket_tx_ids[bkt_label]:
                        if len(other_tids) < 200:
                            other_tids.append(tid)
            _add_node(
                "macro-other-expenses",
                "Other Expenses",
                3 + lvl_offset,
                "category",
                other_total,
                "#64748B",
                category_ids=sorted(other_cids),
                tx_ids=other_tids,
            )
            sankey_links.append({"source": "out-expenses", "target": "macro-other-expenses", "amount_minor": other_total})

    account_flow_nodes, account_flow_links = compute_account_flow_graph(db, ctx, scope, start, end)

    result = {
        "month": month,
        "period_start": start.isoformat(),
        "period_end": (end - timedelta(days=1)).isoformat(),
        "period_months": span,
        "data_source": "actuals",
        "income_source": "ytd_paystubs" if use_ytd_income else "transactions",
        "data_coverage": coverage,
        "include_transfers": include_transfers,
        "income_minor": income_minor,
        "expense_minor": expense_minor,
        "income_total_minor": income_minor,
        "expense_total_minor": expense_minor,
        "net_cashflow_minor": net_cashflow_minor,
        "savings_rate_bps": savings_rate_bps,
        "by_category": by_category,
        "sankey_nodes": sankey_nodes,
        "sankey_links": sankey_links,
        "account_flow_nodes": account_flow_nodes,
        "account_flow_links": account_flow_links,
    }
    from app.services.finance_invariants import log_invariant_violations, validate_cashflow_summary_invariants

    log_invariant_violations("cashflow", validate_cashflow_summary_invariants(result))
    if len(_CASHFLOW_SUMMARY_CACHE) >= _CASHFLOW_SUMMARY_CACHE_MAX:
        oldest_key = min(_CASHFLOW_SUMMARY_CACHE, key=lambda k: _CASHFLOW_SUMMARY_CACHE[k][0])
        _CASHFLOW_SUMMARY_CACHE.pop(oldest_key, None)
    _CASHFLOW_SUMMARY_CACHE[cache_key] = (time.monotonic(), copy.deepcopy(result))
    return result
