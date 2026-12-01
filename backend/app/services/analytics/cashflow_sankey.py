"""Cashflow Sankey, account flow graph, ledger network, and cashflow audit (v2.25.0)."""

from __future__ import annotations

import copy
import re
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import Integer, and_, cast, func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    BalanceSnapshot,
    Category,
    Holding,
    HouseholdWealthSnapshot,
    PortfolioStatement,
    ProjectionSettings,
    Security,
    SecurityQuote,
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
    _is_own_account_inflow_transfer,
    _is_rsu_vest_text,
    _is_schwab_or_equity_account,
    _resolve_cashflow_window,
    attribute_minor,
)

def _allocate_retained_cash_to_bank_accounts(
    accounts: list[Account],
    unalloc_minor: int,
    *,
    period_net_by_acc: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Route retained/surplus cash to real depository bank account(s) (never 'Unallocated Cash')."""
    if unalloc_minor <= 0:
        return []

    bank_accs = [
        a
        for a in accounts
        if a.is_active
        and not a.is_hidden
        and not a.is_liability
        and (a.account_class or "").lower() == "depository"
        and _classify_portfolio_account_type(a) not in ("hsa", "education")
    ]

    if period_net_by_acc:
        pos = [(a, int(period_net_by_acc.get(a.id, 0))) for a in bank_accs if int(period_net_by_acc.get(a.id, 0)) > 0]
        if pos:
            total_w = sum(w for _a, w in pos)
            floors: list[int] = []
            remainders: list[tuple[int, int]] = []
            for idx, (_a, w) in enumerate(pos):
                fl = (unalloc_minor * w) // total_w
                rem = (unalloc_minor * w) % total_w
                floors.append(fl)
                remainders.append((rem, -idx))
            deficit = unalloc_minor - sum(floors)
            for _rem, neg_idx in sorted(remainders, reverse=True)[:deficit]:
                floors[-neg_idx] += 1
            return [
                {"account_id": a.id, "label": a.name[:40], "amount_minor": amt}
                for (a, _w), amt in zip(pos, floors)
                if amt > 0
            ]

    if bank_accs:
        checking_accs = [
            a
            for a in bank_accs
            if "checking" in (a.account_subtype or "").lower() or "checking" in a.name.lower()
        ]
        pool = checking_accs or bank_accs
        primary = max(pool, key=lambda a: (int(a.current_balance_minor or 0), a.name.lower()))
        return [{"account_id": primary.id, "label": primary.name[:40], "amount_minor": unalloc_minor}]

    return [{"account_id": None, "label": "Cash Reserve", "amount_minor": unalloc_minor}]


def _verify_sankey_balance_sheet(nodes: list[dict], links: list[dict]) -> dict[str, Any]:
    """Verify strict Sankey conservation: intermediate in==node==out, sum(sources)==sum(sinks), zero Unallocated Cash."""
    by_id = {n["id"]: n for n in nodes}
    in_sums: dict[str, int] = defaultdict(int)
    out_sums: dict[str, int] = defaultdict(int)
    for ln in links:
        amt = int(ln["amount_minor"])
        out_sums[ln["source"]] += amt
        in_sums[ln["target"]] += amt

    intermediate_mismatches: list[dict[str, Any]] = []
    source_total = 0
    sink_total = 0
    unallocated_nodes: list[str] = []

    for n in nodes:
        nid = n["id"]
        if n.get("label") == "Unallocated Cash":
            unallocated_nodes.append(nid)
        in_v = in_sums.get(nid, 0)
        out_v = out_sums.get(nid, 0)
        amt = int(n["amount_minor"])
        if in_v > 0 and out_v > 0:
            if not (in_v == amt == out_v):
                intermediate_mismatches.append({"id": nid, "in": in_v, "node": amt, "out": out_v})
        elif in_v == 0 and out_v > 0:
            source_total += out_v
        elif out_v == 0 and in_v > 0:
            sink_total += in_v

    ok = (not intermediate_mismatches) and (source_total == sink_total) and (not unallocated_nodes)
    return {
        "ok": ok,
        "intermediate_mismatches": intermediate_mismatches,
        "source_total": source_total,
        "sink_total": sink_total,
        "unallocated_nodes": unallocated_nodes,
    }


def _build_plan_cashflow_summary(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    month: str,
    include_transfers: bool,
) -> dict:
    from app.services.cashflow_service import get_cashflow_model

    cf = get_cashflow_model(db, ctx, scope=scope)
    summ = cf["summary"]
    gross_m = int(summ.get("monthly_gross_income_minor", 0))
    tax_m = int(summ.get("monthly_tax_minor", 0))
    pretax_m = sum(int(i.get("pretax_deductions_monthly_minor", 0)) for i in cf.get("income_streams", []))
    tax_and_pretax = tax_m + pretax_m
    net_m = int(summ.get("monthly_net_income_minor", summ.get("monthly_income_minor", 0)))

    fixed_m = int(summ.get("monthly_fixed_minor", 0))
    ev_m = int(summ.get("monthly_everyday_typical_minor", 0))
    spor_m = int(summ.get("monthly_sporadic_minor", 0))
    expense_m = fixed_m + ev_m + spor_m
    surplus_m = net_m - expense_m

    savings_rate_bps = None
    if net_m > 0:
        savings_rate_bps = int(
            (Decimal(surplus_m) * Decimal("10000") / Decimal(net_m)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
        )

    sankey_nodes: list[dict] = []
    sankey_links: list[dict] = []
    node_ids: set[str] = set()

    def _add_node(
        nid: str,
        label: str,
        level: int,
        kind: str,
        amount: int,
        color: str,
        *,
        account_id: str | None = None,
        provenance: str | None = None,
        source_document_id: str | None = None,
        source_document_title: str | None = None,
        model_items: list[dict] | None = None,
    ) -> None:
        if nid in node_ids or amount <= 0:
            return
        node_ids.add(nid)
        node_obj: dict[str, Any] = {
            "id": nid,
            "label": label,
            "level": level,
            "kind": kind,
            "amount_minor": amount,
            "color": color,
        }
        if account_id is not None:
            node_obj["account_id"] = account_id
        if provenance is not None:
            node_obj["provenance"] = provenance
        if source_document_id is not None:
            node_obj["source_document_id"] = source_document_id
        if source_document_title is not None:
            node_obj["source_document_title"] = source_document_title
        if model_items:
            node_obj["model_items"] = model_items
        sankey_nodes.append(node_obj)

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    inflow_streams = [
        (idx, inc, int(inc.get("gross_monthly_minor") or inc.get("monthly_equivalent_minor") or 0))
        for idx, inc in enumerate(cf.get("income_streams", []))
        if int(inc.get("gross_monthly_minor") or inc.get("monthly_equivalent_minor") or 0) > 0
    ]
    inflow_total = sum(amt for _i, _inc, amt in inflow_streams)

    raw_allocs = [al for al in cf.get("investment_allocations", []) if int(al.get("monthly_amount_minor") or 0) > 0]
    grouped_plan_allocs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for al in raw_allocs:
        gkey = str(al.get("target_account_id") or f"label:{al.get('label') or 'Investment'}")
        grouped_plan_allocs[gkey].append(al)

    plan_children: list[dict[str, Any]] = []
    for g_idx, (_gkey, items) in enumerate(grouped_plan_allocs.items()):
        grp_amt = sum(int(it.get("monthly_amount_minor") or 0) for it in items)
        if grp_amt <= 0:
            continue
        acc_id = items[0].get("target_account_id") or None
        acc_label = str(items[0].get("account_name") or items[0].get("label") or "Investment")[:40]
        first_doc_id = next((it.get("source_document_id") for it in items if it.get("source_document_id")), None)
        first_doc_title = next((it.get("source_document_title") for it in items if it.get("source_document_title")), None)
        prov = "model_ytd" if first_doc_id else "model"
        m_items = [
            {
                "label": str(it.get("label") or "Investment Allocation"),
                "monthly_amount_minor": int(it.get("monthly_amount_minor") or 0),
                "source": str(it.get("source") or "post_tax_surplus"),
                "is_overridden": bool(it.get("is_overridden", False)),
                "source_document_id": it.get("source_document_id"),
                "source_document_title": it.get("source_document_title"),
            }
            for it in items
        ]
        plan_children.append(
            {
                "id": f"sub-plan-inv-{g_idx}",
                "label": acc_label,
                "amount_minor": grp_amt,
                "color": "#8B5CF6",
                "account_id": acc_id,
                "provenance": prov,
                "source_document_id": first_doc_id,
                "source_document_title": first_doc_title,
                "model_items": m_items,
            }
        )

    employer_match_total = sum(
        int(al.get("monthly_amount_minor") or 0)
        for al in raw_allocs
        if str(al.get("source") or "") == "employer_match"
    )
    planned_alloc_total = sum(ch["amount_minor"] for ch in plan_children)
    employee_alloc_total = planned_alloc_total - employer_match_total
    required_out = tax_and_pretax + expense_m + employee_alloc_total
    hub_amt = max(inflow_total, gross_m, net_m, expense_m)
    if inflow_total <= 0 and hub_amt > 0:
        inflow_total = hub_amt
    tapped = 0

    if hub_amt > 0:
        if inflow_total > 0:
            _add_node("hub-income", "Income", 1, "hub", inflow_total, "#6366F1")
            for idx, inc, inc_amt in inflow_streams:
                src_id = f"src-plan-{idx}"
                _add_node(src_id, str(inc.get("name") or "Income"), 0, "source", inc_amt, "#F59E0B")
                sankey_links.append({"source": src_id, "target": "hub-income", "amount_minor": inc_amt})

        tapped = max(0, required_out - inflow_total)
        lvl_off = 1 if tapped > 0 else 0
        if tapped > 0:
            _add_node("src-tapped-savings", "From Existing Savings", 1, "source", tapped, "#0EA5E9")
            _add_node("hub-cash-pool", "Total Cash Available", 2, "hub", required_out, "#0284C7")
            if inflow_total > 0:
                sankey_links.append({"source": "hub-income", "target": "hub-cash-pool", "amount_minor": inflow_total})
            sankey_links.append({"source": "src-tapped-savings", "target": "hub-cash-pool", "amount_minor": tapped})
            root_hub = "hub-cash-pool"
            savings_from_hub = employee_alloc_total
        else:
            root_hub = "hub-income"
            retained = max(0, inflow_total - required_out)
            if retained > 0:
                for ra in _allocate_retained_cash_to_bank_accounts(accounts, retained):
                    existing_ch = next(
                        (ch for ch in plan_children if ra["account_id"] and ch.get("account_id") == ra["account_id"]),
                        None,
                    )
                    if existing_ch is not None:
                        existing_ch["amount_minor"] += ra["amount_minor"]
                    else:
                        plan_children.append(
                            {
                                "id": f"sub-plan-bank-{ra['account_id'] or 'reserve'}",
                                "label": ra["label"],
                                "amount_minor": ra["amount_minor"],
                                "color": "#10B981",
                                "account_id": ra["account_id"],
                                "provenance": "model",
                                "source_document_id": None,
                                "source_document_title": None,
                                "model_items": [],
                            }
                        )
            savings_from_hub = employee_alloc_total + retained
        savings_node_amt = savings_from_hub + employer_match_total

        if tax_and_pretax > 0:
            _add_node("out-taxes", "Taxes & Pretax", 2 + lvl_off, "category", tax_and_pretax, "#94A3B8")
            sankey_links.append({"source": root_hub, "target": "out-taxes", "amount_minor": tax_and_pretax})

        if expense_m > 0:
            _add_node("out-expenses", "Expenses", 2 + lvl_off, "category", expense_m, "#F97316")
            sankey_links.append({"source": root_hub, "target": "out-expenses", "amount_minor": expense_m})

            for f_idx, fx in enumerate(cf.get("fixed_expenses", [])):
                f_amt = int(fx.get("monthly_amount_minor", 0))
                if f_amt > 0:
                    sub_id = f"sub-fixed-{f_idx}"
                    _add_node(sub_id, str(fx.get("name") or fx.get("category") or "Fixed"), 3 + lvl_off, "subcategory", f_amt, "#FB923C")
                    sankey_links.append({"source": "out-expenses", "target": sub_id, "amount_minor": f_amt})

            if ev_m > 0:
                ev_cats = [c for c in cf.get("everyday_expenses", {}).get("categories", []) if int(c.get("typical_minor", 0)) > 0]
                if ev_cats:
                    top_ev_sum = 0
                    for c_idx, ec in enumerate(ev_cats[:4]):
                        c_amt = int(ec.get("typical_minor", 0))
                        top_ev_sum += c_amt
                        sub_id = f"sub-ev-{c_idx}"
                        _add_node(sub_id, str(ec.get("name") or "Living"), 3 + lvl_off, "subcategory", c_amt, "#FBBF24")
                        sankey_links.append({"source": "out-expenses", "target": sub_id, "amount_minor": c_amt})
                    ev_rem = ev_m - top_ev_sum
                    if ev_rem > 0:
                        _add_node("sub-ev-other", "Other Everyday Living", 3 + lvl_off, "subcategory", ev_rem, "#FBBF24")
                        sankey_links.append({"source": "out-expenses", "target": "sub-ev-other", "amount_minor": ev_rem})
                else:
                    _add_node("sub-everyday", "Everyday Living", 3 + lvl_off, "subcategory", ev_m, "#FBBF24")
                    sankey_links.append({"source": "out-expenses", "target": "sub-everyday", "amount_minor": ev_m})

            if spor_m > 0:
                _add_node("sub-sporadic", "Sporadic Reserves", 3 + lvl_off, "subcategory", spor_m, "#FDA4AF")
                sankey_links.append({"source": "out-expenses", "target": "sub-sporadic", "amount_minor": spor_m})

            exp_children_sum = sum(ln["amount_minor"] for ln in sankey_links if ln["source"] == "out-expenses")
            if expense_m > exp_children_sum:
                _add_node("sub-exp-other", "Other Expenses", 3 + lvl_off, "subcategory", expense_m - exp_children_sum, "#FB923C")
                sankey_links.append({"source": "out-expenses", "target": "sub-exp-other", "amount_minor": expense_m - exp_children_sum})

        if savings_node_amt > 0:
            _add_node("out-savings", "Investments & Savings", 2 + lvl_off, "savings", savings_node_amt, "#10B981")
            if savings_from_hub > 0:
                sankey_links.append({"source": root_hub, "target": "out-savings", "amount_minor": savings_from_hub})
            if employer_match_total > 0:
                _add_node("src-employer-match", "Employer Match", 1 + lvl_off, "source", employer_match_total, "#8B5CF6")
                sankey_links.append({"source": "src-employer-match", "target": "out-savings", "amount_minor": employer_match_total})

            for ch in plan_children:
                _add_node(
                    ch["id"],
                    ch["label"],
                    3 + lvl_off,
                    "subcategory",
                    ch["amount_minor"],
                    ch.get("color", "#8B5CF6"),
                    account_id=ch["account_id"],
                    provenance=ch["provenance"],
                    source_document_id=ch["source_document_id"],
                    source_document_title=ch["source_document_title"],
                    model_items=ch["model_items"],
                )
                sankey_links.append({"source": "out-savings", "target": ch["id"], "amount_minor": ch["amount_minor"]})

    if hub_amt > 0:
        sankey_total_inflow = max(1, (inflow_total if inflow_total > 0 else hub_amt) + tapped + employer_match_total)
    else:
        sankey_total_inflow = max(1, net_m)
    for node in sankey_nodes:
        node["pct_of_income_bps"] = int(
            (Decimal(node["amount_minor"]) * Decimal("10000") / Decimal(sankey_total_inflow)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )

    year_s, mon_s = month.split("-")
    year_i, mon_i = int(year_s), int(mon_s)
    p_start = date(year_i, mon_i, 1)
    p_end = (date(year_i + 1, 1, 1) if mon_i == 12 else date(year_i, mon_i + 1, 1)) - timedelta(days=1)

    return {
        "month": month,
        "period_start": p_start.isoformat(),
        "period_end": p_end.isoformat(),
        "data_source": "plan",
        "include_transfers": include_transfers,
        "income_minor": net_m,
        "expense_minor": expense_m,
        "income_total_minor": sankey_total_inflow,
        "expense_total_minor": expense_m,
        "net_cashflow_minor": surplus_m,
        "savings_rate_bps": savings_rate_bps,
        "by_category": [],
        "sankey_nodes": sankey_nodes,
        "sankey_links": sankey_links,
    }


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
    )


def compute_cashflow_summary(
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

    if source == "plan":
        return _build_plan_cashflow_summary(db, ctx, scope, month, include_transfers)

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

    if not acc_ids:
        if source == "auto":
            plan = _build_plan_cashflow_summary(db, ctx, scope, month, include_transfers)
            if plan["sankey_nodes"]:
                return plan
        return {
            "month": month,
            "period_start": start.isoformat(),
            "period_end": (end - timedelta(days=1)).isoformat(),
            "data_source": "actuals",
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
        plan = _build_plan_cashflow_summary(db, ctx, scope, month, include_transfers)
        if plan["sankey_nodes"]:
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

    from app.services.cashflow_service import compute_final_destination_savings_flows

    dest_flows = compute_final_destination_savings_flows(db, ctx, scope, start, end)
    total_dest_flows = sum(int(f["amount_minor"]) for f in dest_flows)

    income_meta_by_bucket: dict[str, dict[str, Any]] = {}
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
        "data_source": "actuals",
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
    if len(_CASHFLOW_SUMMARY_CACHE) >= _CASHFLOW_SUMMARY_CACHE_MAX:
        oldest_key = min(_CASHFLOW_SUMMARY_CACHE, key=lambda k: _CASHFLOW_SUMMARY_CACHE[k][0])
        _CASHFLOW_SUMMARY_CACHE.pop(oldest_key, None)
    _CASHFLOW_SUMMARY_CACHE[cache_key] = (time.monotonic(), copy.deepcopy(result))
    return result


def _slugify_flow_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "other"


_EXTERNAL_PAYMENT_RE = re.compile(
    r"(?:zelle|venmo|paypal|cash\s*app|wire|bill\s*pay|external\s+transfer|\bp2p\b|\bcheck\b|\btransfer\b)",
    re.IGNORECASE,
)


def _has_explicit_expense_category(cat: Category | None) -> bool:
    return (
        cat is not None
        and cat.group_type == "expense"
        and cat.name.strip().lower()
        not in ("uncategorized", "transfer out", "external payment", "external payments", "other", "other expenses")
    )


def _is_external_transfer_payment_text(tx: Transaction) -> bool:
    desc = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}"
    return bool(_EXTERNAL_PAYMENT_RE.search(desc))


def _af_income_bucket_label(
    tx: Transaction,
    cat: Category | None,
    matched_rsu_ids: set[str] | None = None,
    acc: Account | None = None,
) -> str:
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


def _af_expense_macro_bucket(cat_name: str) -> str:
    cl = cat_name.lower()
    if any(k in cl for k in ("housing", "rent", "mortgage", "utilities", "internet", "electric", "water", "hoa", "property", "home")):
        return "Housing & Utilities"
    if any(k in cl for k in ("grocer", "food", "dining", "restaurant", "coffee", "cafe", "delivery", "bar")):
        return "Food & Dining"
    if any(k in cl for k in ("travel", "flight", "hotel", "airline", "uber", "lyft", "transit", "gas", "auto", "car", "parking", "toll", "transport")):
        return "Travel & Transport"
    if any(k in cl for k in ("shop", "retail", "cloth", "apparel", "electronic", "entertain", "subscri", "stream", "personal", "fitness", "gym", "lifestyle")):
        return "Shopping & Lifestyle"
    return "Other Expenses"


def compute_account_flow_graph(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    start: date,
    end: date,
) -> tuple[list[dict], list[dict]]:
    """Build an end-to-end directed acyclic account-to-account money flow graph for [start, end)."""
    from app.services.cashflow_service import infer_monthly_investment_flows, match_investment_account_from_tx

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    if not accounts:
        return [], []

    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())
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
    non_inv_accounts = [a for a in accounts if a not in inv_accounts]

    txs = list(
        db.scalars(
            select(Transaction).where(
                and_(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.posted_date >= start,
                    Transaction.posted_date < end,
                    Transaction.status.notin_(("removed", "split_parent")),
                    Transaction.is_quarantined.is_(False),
                )
            )
        )
    )
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}

    tx_by_id: dict[str, Transaction] = {t.id: t for t in txs}
    missing_pair_ids = [t.transfer_pair_tx_id for t in txs if t.transfer_pair_tx_id and t.transfer_pair_tx_id not in tx_by_id]
    if missing_pair_ids:
        for p_tx in db.scalars(select(Transaction).where(Transaction.id.in_(missing_pair_ids))):
            tx_by_id[p_tx.id] = p_tx

    edge_weights: dict[tuple[str, str], int] = defaultdict(int)
    edge_txs: dict[tuple[str, str], list[str]] = defaultdict(list)
    edge_flow_types: dict[tuple[str, str], str] = {}
    node_meta: dict[str, dict] = {}

    def _acc_tier(acc: Account) -> int:
        if acc in inv_accounts:
            return 3
        if acc.is_liability or acc.account_class == "credit":
            return 2
        sub = (acc.account_subtype or "").lower()
        if sub in ("savings", "money_market", "hysa", "cd", "high_yield_savings", "cash"):
            return 2
        return 1

    def _ensure_acc_node(acc: Account) -> str:
        nid = f"af-acc-{acc.id}"
        if nid not in node_meta:
            tier = _acc_tier(acc)
            color = "#8B5CF6" if tier == 3 else ("#F97316" if (acc.is_liability or acc.account_class == "credit") else ("#0EA5E9" if tier == 2 else "#2563EB"))
            node_meta[nid] = {
                "label": acc.name,
                "level": tier,
                "kind": "account",
                "color": color,
                "account_id": acc.id,
            }
        return nid

    def _ensure_src_node(nid: str, label: str, color: str = "#10B981") -> str:
        if nid not in node_meta:
            node_meta[nid] = {
                "label": label,
                "level": 0,
                "kind": "source",
                "color": color,
                "account_id": None,
            }
        return nid

    def _ensure_exp_node(macro_label: str) -> str:
        nid = f"af-exp-{_slugify_flow_key(macro_label)}"
        if nid not in node_meta:
            node_meta[nid] = {
                "label": macro_label,
                "level": 4,
                "kind": "category",
                "color": "#FB7185",
                "account_id": None,
            }
        return nid

    def _ensure_ext_pay_node() -> str:
        nid = "af-ext-payments"
        if nid not in node_meta:
            node_meta[nid] = {
                "label": "External Payments",
                "level": 4,
                "kind": "external_payment",
                "color": "#EA580C",
                "account_id": None,
            }
        return nid

    def _add_edge(src_id: str, dst_id: str, amount: int, tx_id: str | None = None, flow_type: str = "external_payment") -> None:
        if amount <= 0 or src_id == dst_id:
            return
        edge_weights[(src_id, dst_id)] += amount
        if (src_id, dst_id) not in edge_flow_types:
            edge_flow_types[(src_id, dst_id)] = flow_type
        if tx_id and len(edge_txs[(src_id, dst_id)]) < 200:
            edge_txs[(src_id, dst_id)].append(tx_id)

    # 1. Paired Account -> Account Transfers (tx.transfer_pair_tx_id)
    handled_tx_ids: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    for tx in txs:
        if not tx.transfer_pair_tx_id:
            continue
        pair = tx_by_id.get(tx.transfer_pair_tx_id)
        if pair is None or pair.account_id not in acc_map or pair.account_id == tx.account_id:
            continue
        pair_key = (min(tx.id, pair.id), max(tx.id, pair.id))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        if tx.amount_minor < 0 and pair.amount_minor > 0:
            out_tx, in_tx = tx, pair
        elif pair.amount_minor < 0 and tx.amount_minor > 0:
            out_tx, in_tx = pair, tx
        else:
            continue

        out_acc = acc_map[out_tx.account_id]
        in_acc = acc_map[in_tx.account_id]
        amt = abs(attribute_minor(out_tx.amount_minor, get_account_split_bps(db, out_acc, ctx.user_id, scope)))
        if amt > 0:
            src_nid = _ensure_acc_node(out_acc)
            dst_nid = _ensure_acc_node(in_acc)
            ftype = "investment" if in_acc in inv_accounts else "own_transfer"
            _add_edge(src_nid, dst_nid, amt, out_tx.id, flow_type=ftype)
            if in_tx.id in tx_by_id and len(edge_txs[(src_nid, dst_nid)]) < 200:
                edge_txs[(src_nid, dst_nid)].append(in_tx.id)
        handled_tx_ids.add(out_tx.id)
        handled_tx_ids.add(in_tx.id)

    # 2. Remaining transactions: external income, unpaired investment/depository transfers, outward spending
    plaid_inv_captured_acc_ids: set[str] = set()
    raw_spending_by_acc_macro: dict[tuple[str, str], int] = defaultdict(int)
    raw_spending_txs: dict[tuple[str, str], list[str]] = defaultdict(list)

    for tx in txs:
        if tx.id in handled_tx_ids:
            continue
        acc = acc_map[tx.account_id]
        amt = attribute_minor(tx.amount_minor, get_account_split_bps(db, acc, ctx.user_id, scope))
        if amt == 0:
            continue

        if amt > 0:
            desc_comb = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}"
            if acc in inv_accounts and _is_rsu_vest_text(desc_comb):
                plaid_inv_captured_acc_ids.add(acc.id)
                _add_edge(
                    _ensure_src_node("af-src-rsu-equity-vesting", "RSU / Equity Vesting", color="#8B5CF6"),
                    _ensure_acc_node(acc),
                    amt,
                    tx.id,
                    flow_type="income",
                )
            elif (tx.external_tx_id or "").startswith("plaid_inv:") and acc in inv_accounts:
                plaid_inv_captured_acc_ids.add(acc.id)
                _add_edge(
                    _ensure_src_node("af-src-contrib", "Direct Contributions"),
                    _ensure_acc_node(acc),
                    amt,
                    tx.id,
                    flow_type="investment",
                )
            elif not tx.is_internal_transfer and not acc.is_liability:
                cat = cats.get(tx.category_id) if tx.category_id else None
                if _is_own_account_inflow_transfer(tx, acc, accounts, cat):
                    continue
                ib = _af_income_bucket_label(tx, cat, acc=acc)
                src_col = "#8B5CF6" if ib == "RSU / Equity Vesting" else "#10B981"
                src_nid = _ensure_src_node(f"af-src-{_slugify_flow_key(ib)}", ib, color=src_col)
                _add_edge(src_nid, _ensure_acc_node(acc), amt, tx.id, flow_type="income")
            continue

        # amt < 0 (Outflow)
        abs_amt = abs(amt)
        if acc.account_class == "depository" and not acc.is_liability:
            matched_inv = match_investment_account_from_tx(tx, inv_accounts, dep_accounts)
            if matched_inv is not None and matched_inv.id != acc.id:
                plaid_inv_captured_acc_ids.add(matched_inv.id)
                _add_edge(_ensure_acc_node(acc), _ensure_acc_node(matched_inv), abs_amt, tx.id, flow_type="investment")
                continue

        # Unpaired depository/credit transfer by keyword
        desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
        if tx.is_internal_transfer or acc.account_class == "depository":
            matched_other: Account | None = None
            for other in non_inv_accounts:
                if other.id == acc.id:
                    continue
                other_name = (other.name or "").strip().lower()
                if len(other_name) >= 4 and other_name in desc_low:
                    matched_other = other
                    break
            if matched_other is not None:
                _add_edge(_ensure_acc_node(acc), _ensure_acc_node(matched_other), abs_amt, tx.id, flow_type="own_transfer")
                continue

        # Unmatched outflow: external payment (Zelle/Venmo/Wire/Transfer/etc.) or regular merchant spending
        if not tx.is_internal_transfer:
            cat = cats.get(tx.category_id) if tx.category_id else None
            if not _has_explicit_expense_category(cat) and _is_external_transfer_payment_text(tx):
                _add_edge(
                    _ensure_acc_node(acc),
                    _ensure_ext_pay_node(),
                    abs_amt,
                    tx.id,
                    flow_type="external_payment",
                )
            else:
                macro = _af_expense_macro_bucket(cat.name if cat else "Uncategorized")
                raw_spending_by_acc_macro[(acc.id, macro)] += abs_amt
                if len(raw_spending_txs[(acc.id, macro)]) < 200:
                    raw_spending_txs[(acc.id, macro)].append(tx.id)

    # Roll spending into top 4 macro buckets + Other Expenses, and roll <3% per-account hairlines into Other Expenses
    macro_totals: dict[str, int] = defaultdict(int)
    acc_spend_totals: dict[str, int] = defaultdict(int)
    for (acc_id, macro), w in raw_spending_by_acc_macro.items():
        macro_totals[macro] += w
        acc_spend_totals[acc_id] += w
    top_macros = {m for m, _ in sorted(macro_totals.items(), key=lambda kv: kv[1], reverse=True)[:4] if m != "Other Expenses"}
    for (acc_id, macro), w in raw_spending_by_acc_macro.items():
        acc_tot = acc_spend_totals[acc_id]
        is_minor_hairline = acc_tot > 0 and (w * 100 < acc_tot * 3)
        bucket_label = macro if (macro in top_macros and not is_minor_hairline) else "Other Expenses"
        src_nid = _ensure_acc_node(acc_map[acc_id])
        dst_nid = _ensure_exp_node(bucket_label)
        _add_edge(src_nid, dst_nid, w, flow_type="external_payment")
        for tid in raw_spending_txs[(acc_id, macro)]:
            if len(edge_txs[(src_nid, dst_nid)]) < 200:
                edge_txs[(src_nid, dst_nid)].append(tid)

    # 3. Paystub Direct Equity/Retirement -> Investment Account
    span_months = max(1, (end.year - start.year) * 12 + (end.month - start.month))
    for flow in infer_monthly_investment_flows(db, ctx, scope=scope, months=span_months):
        if "Paystub" not in flow["basis_label"]:
            continue
        tid = flow["target_account_id"]
        if tid in acc_map and tid not in plaid_inv_captured_acc_ids:
            p_amt = int(flow["monthly_amount_minor"]) * span_months
            if p_amt > 0:
                _add_edge(
                    _ensure_src_node("af-src-paystub", "Paystub Deductions & Equity"),
                    _ensure_acc_node(acc_map[tid]),
                    p_amt,
                    flow_type="investment",
                )

    # 4. Net opposite edges and enforce strict DAG for d3-sankey
    dag_edges: dict[tuple[str, str], int] = {}
    dag_txs: dict[tuple[str, str], list[str]] = {}
    dag_flow_types: dict[tuple[str, str], str] = {}
    seen_unordered: set[tuple[str, str]] = set()
    for u, v in list(edge_weights.keys()):
        if u == v:
            continue
        pair = (u, v) if u < v else (v, u)
        if pair in seen_unordered:
            continue
        seen_unordered.add(pair)
        w_uv = edge_weights.get((u, v), 0)
        w_vu = edge_weights.get((v, u), 0)
        if w_uv > w_vu:
            dag_edges[(u, v)] = w_uv - w_vu
            dag_txs[(u, v)] = list(dict.fromkeys(edge_txs.get((u, v), []) + edge_txs.get((v, u), [])))[:200]
            dag_flow_types[(u, v)] = edge_flow_types.get((u, v), "external_payment")
        elif w_vu > w_uv:
            dag_edges[(v, u)] = w_vu - w_uv
            dag_txs[(v, u)] = list(dict.fromkeys(edge_txs.get((v, u), []) + edge_txs.get((u, v), [])))[:200]
            dag_flow_types[(v, u)] = edge_flow_types.get((v, u), "external_payment")

    def _find_cycle_edge() -> tuple[str, str] | None:
        adj: dict[str, list[str]] = defaultdict(list)
        for s, d in dag_edges:
            adj[s].append(d)
        state: dict[str, int] = {}
        parent_edge: dict[str, tuple[str, str]] = {}

        def _dfs(node: str) -> list[tuple[str, str]] | None:
            state[node] = 1
            for nxt in adj.get(node, ()):
                st = state.get(nxt, 0)
                if st == 0:
                    parent_edge[nxt] = (node, nxt)
                    cyc = _dfs(nxt)
                    if cyc:
                        return cyc
                elif st == 1:
                    cyc_edges = [(node, nxt)]
                    cur = node
                    while cur != nxt and cur in parent_edge:
                        pe = parent_edge[cur]
                        cyc_edges.append(pe)
                        cur = pe[0]
                    return cyc_edges
            state[node] = 2
            return None

        for n in list(adj.keys()):
            if state.get(n, 0) == 0:
                cyc = _dfs(n)
                if cyc:
                    return min(cyc, key=lambda e: dag_edges.get(e, 0))
        return None

    while True:
        back_edge = _find_cycle_edge()
        if back_edge is None:
            break
        dag_edges.pop(back_edge, None)
        dag_txs.pop(back_edge, None)

    # 5. Flow conservation:
    #    a) Connect any account spending shortfall (out_sum > in_sum) from Prior Balance / Statement Float (level 0)
    #    b) Consolidate depository hub surpluses (Checking/Savings where in_sum > out_sum) into a single Retained Cash node (level 4)
    #    c) Do NOT create Retained leaf nodes for investment/retirement/529/HSA accounts (they are already destinations)
    for acc in accounts:
        acc_nid = f"af-acc-{acc.id}"
        in_sum = sum(w for (_, d), w in dag_edges.items() if d == acc_nid)
        out_sum = sum(w for (s, _), w in dag_edges.items() if s == acc_nid)
        if out_sum > in_sum:
            prior_nid = _ensure_src_node("af-src-prior-balance", "Prior Balance / Statement Float", color="#94A3B8")
            dag_edges[(prior_nid, acc_nid)] = out_sum - in_sum
            dag_txs[(prior_nid, acc_nid)] = []
            dag_flow_types[(prior_nid, acc_nid)] = "income"
        elif in_sum > out_sum and not acc.is_liability and acc not in inv_accounts:
            ret_nid = f"af-ret-{acc.id}"
            if ret_nid not in node_meta:
                node_meta[ret_nid] = {
                    "label": f"{acc.name[:30]} (Ending Cash)",
                    "level": 4,
                    "kind": "savings",
                    "color": "#34D399",
                    "account_id": acc.id,
                }
            dag_edges[(acc_nid, ret_nid)] = in_sum - out_sum
            dag_txs[(acc_nid, ret_nid)] = []
            dag_flow_types[(acc_nid, ret_nid)] = "retained"

    if not dag_edges:
        return [], []

    # 6. Build nodes & links
    total_src_inflow = sum(w for (s, _), w in dag_edges.items() if s.startswith("af-src-"))
    active_node_ids: set[str] = set()
    for s, d in dag_edges:
        active_node_ids.add(s)
        active_node_ids.add(d)

    af_nodes: list[dict] = []
    for nid in active_node_ids:
        meta = node_meta.get(nid)
        if meta is None:
            continue
        in_w = sum(w for (_, d), w in dag_edges.items() if d == nid)
        out_w = sum(w for (s, _), w in dag_edges.items() if s == nid)
        node_amt = max(in_w, out_w)
        if node_amt <= 0:
            continue
        incident_txs: list[str] = []
        for (s, d), tids in dag_txs.items():
            if s == nid or d == nid:
                for tid in tids:
                    if tid not in incident_txs:
                        incident_txs.append(tid)
                    if len(incident_txs) >= 200:
                        break
            if len(incident_txs) >= 200:
                break
        pct_bps = (
            int((Decimal(node_amt) * Decimal("10000") / Decimal(total_src_inflow)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if total_src_inflow > 0
            else None
        )
        af_nodes.append(
            {
                "id": nid,
                "label": meta["label"],
                "level": meta["level"],
                "kind": meta["kind"],
                "amount_minor": node_amt,
                "color": meta["color"],
                "pct_of_income_bps": pct_bps,
                "category_ids": [],
                "tx_ids": incident_txs,
                "account_id": meta["account_id"],
            }
        )

    af_nodes.sort(key=lambda n: (n["level"], -n["amount_minor"], n["id"]))
    af_links = [
        {"source": s, "target": d, "amount_minor": w, "flow_type": dag_flow_types.get((s, d))}
        for (s, d), w in sorted(dag_edges.items(), key=lambda kv: kv[1], reverse=True)
        if w > 0
    ]
    return af_nodes, af_links


def compute_ledger_network(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    start: date,
    end: date,
) -> dict:
    """Compute exact 1-to-1 Internal vs External Account Money Network and double-entry ledger reconciliation."""
    from app.services.cashflow_service import match_investment_account_from_tx

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())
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
    inv_id_set = {a.id for a in inv_accounts}

    def _acc_role(acc: Account) -> str:
        if acc.id in inv_id_set or acc.account_class in ("investment", "retirement"):
            return "investment"
        if acc.account_class == "credit":
            return "credit"
        if acc.is_liability:
            return "loan"
        return "depository"

    def _match_other_internal_account(tx: Transaction, src_acc: Account, pool: list[Account]) -> Account | None:
        desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
        for other in pool:
            if other.id == src_acc.id:
                continue
            name_low = (other.name or "").strip().lower()
            if len(name_low) >= 4 and name_low in desc_low:
                return other
            tokens = [
                t.strip().lower()
                for t in f"{other.name or ''} {other.institution_id or ''} {other.custom_institution_name or ''}".split()
                if len(t.strip()) >= 4 and t.strip().lower() not in ("custom", "plaid", "account", "bank", "manual", "savings", "checking")
            ]
            if any(tok in desc_low for tok in tokens):
                return other
        return None

    txs: list[Transaction] = []
    if acc_ids:
        txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.posted_date >= start,
                        Transaction.posted_date < end,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}

    tx_by_id: dict[str, Transaction] = {t.id: t for t in txs}
    missing_pair_ids = [t.transfer_pair_tx_id for t in txs if t.transfer_pair_tx_id and t.transfer_pair_tx_id not in tx_by_id]
    if missing_pair_ids:
        for p_tx in db.scalars(select(Transaction).where(Transaction.id.in_(missing_pair_ids))):
            tx_by_id[p_tx.id] = p_tx

    # Per-account accumulators
    acc_stats: dict[str, dict[str, int]] = {
        a.id: {
            "tx_count": 0,
            "external_in_minor": 0,
            "internal_in_minor": 0,
            "internal_out_minor": 0,
            "external_out_minor": 0,
        }
        for a in accounts
    }
    ext_nodes: dict[str, dict] = {}
    edge_agg: dict[tuple[str, str, str, bool, str | None], dict] = {}

    def _ensure_ext_node(nid: str, label: str, role: str) -> None:
        if nid not in ext_nodes:
            ext_nodes[nid] = {
                "id": nid,
                "label": label,
                "party": "external",
                "role": role,
                "account_id": None,
                "institution_name": "",
                "account_class": "external",
                "account_subtype": "",
                "is_liability": False,
                "ledger_coverage": "full",
                "tx_count": 0,
                "opening_balance_minor": None,
                "closing_balance_minor": None,
                "balance_delta_minor": None,
                "external_in_minor": 0,
                "internal_in_minor": 0,
                "internal_out_minor": 0,
                "external_out_minor": 0,
                "ledger_net_flow_minor": 0,
                "variance_minor": None,
                "variance_reason": None,
            }

    def _add_edge(
        src_id: str,
        dst_id: str,
        src_label: str,
        dst_label: str,
        src_party: str,
        dst_party: str,
        edge_kind: str,
        reconciled: bool,
        amount_minor: int,
        tx_id: str | None = None,
        note: str | None = None,
    ) -> None:
        if amount_minor <= 0:
            return
        key = (src_id, dst_id, edge_kind, reconciled, note)
        entry = edge_agg.get(key)
        if entry is None:
            entry = {
                "id": f"ln-{len(edge_agg) + 1}",
                "source_id": src_id,
                "target_id": dst_id,
                "source_label": src_label,
                "target_label": dst_label,
                "source_party": src_party,
                "target_party": dst_party,
                "edge_kind": edge_kind,
                "reconciled": reconciled,
                "amount_minor": 0,
                "tx_count": 0,
                "tx_ids": [],
                "note": note,
            }
            edge_agg[key] = entry
        entry["amount_minor"] += amount_minor
        entry["tx_count"] += 1
        if tx_id and len(entry["tx_ids"]) < 100 and tx_id not in entry["tx_ids"]:
            entry["tx_ids"].append(tx_id)

    equity_trades_excluded_count = 0
    handled_tx_ids: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()

    # 1. Paired internal transfers
    for tx in txs:
        if not tx.transfer_pair_tx_id:
            continue
        pair = tx_by_id.get(tx.transfer_pair_tx_id)
        if pair is None or pair.account_id not in acc_map or pair.account_id == tx.account_id:
            continue
        pair_key = (min(tx.id, pair.id), max(tx.id, pair.id))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        if tx.amount_minor < 0 and pair.amount_minor > 0:
            out_tx, in_tx = tx, pair
        elif pair.amount_minor < 0 and tx.amount_minor > 0:
            out_tx, in_tx = pair, tx
        else:
            continue

        out_acc = acc_map[out_tx.account_id]
        in_acc = acc_map[in_tx.account_id]
        amt = abs(attribute_minor(out_tx.amount_minor, get_account_split_bps(db, out_acc, ctx.user_id, scope)))
        if amt > 0:
            acc_stats[out_acc.id]["internal_out_minor"] += amt
            acc_stats[out_acc.id]["tx_count"] += 1
            acc_stats[in_acc.id]["internal_in_minor"] += amt
            acc_stats[in_acc.id]["tx_count"] += 1
            _add_edge(
                f"int:{out_acc.id}",
                f"int:{in_acc.id}",
                out_acc.name,
                in_acc.name,
                "internal",
                "internal",
                "internal_paired",
                True,
                amt,
                out_tx.id,
            )
            if in_tx.id in tx_by_id:
                key = (f"int:{out_acc.id}", f"int:{in_acc.id}", "internal_paired", True, None)
                if key in edge_agg and len(edge_agg[key]["tx_ids"]) < 100 and in_tx.id not in edge_agg[key]["tx_ids"]:
                    edge_agg[key]["tx_ids"].append(in_tx.id)
        handled_tx_ids.add(out_tx.id)
        handled_tx_ids.add(in_tx.id)

    # 2. Remaining transactions: exact 1-to-1 partitioning
    for tx in txs:
        if tx.id in handled_tx_ids:
            continue
        acc = acc_map[tx.account_id]
        desc_full = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}"
        if acc.id in inv_id_set and _is_equity_trade_text(desc_full):
            equity_trades_excluded_count += 1
            continue

        amt = attribute_minor(tx.amount_minor, get_account_split_bps(db, acc, ctx.user_id, scope))
        if amt == 0:
            continue

        acc_stats[acc.id]["tx_count"] += 1
        cat = cats.get(tx.category_id) if tx.category_id else None

        if amt < 0:
            abs_amt = abs(amt)
            matched_target: Account | None = None
            if acc.account_class == "depository" and not acc.is_liability:
                matched_target = match_investment_account_from_tx(tx, inv_accounts, dep_accounts)
            if matched_target is None and (tx.is_internal_transfer or (cat is not None and cat.group_type == "transfer")):
                matched_target = _match_other_internal_account(tx, acc, accounts)

            if matched_target is not None and matched_target.id != acc.id:
                acc_stats[acc.id]["internal_out_minor"] += abs_amt
                _add_edge(
                    f"int:{acc.id}",
                    f"int:{matched_target.id}",
                    acc.name,
                    matched_target.name,
                    "internal",
                    "internal",
                    "internal_one_sided",
                    False,
                    abs_amt,
                    tx.id,
                    note=f"Missing credit leg on {matched_target.name}",
                )
            else:
                if (not _has_explicit_expense_category(cat) and _is_external_transfer_payment_text(tx)) or tx.is_internal_transfer:
                    ext_id = "ext-out:unlinked-external-transfers"
                    ext_lbl = "Unlinked / External Transfers"
                    is_rec = not tx.is_internal_transfer
                    edge_note = "Unpaired transfer outflow (no matching internal credit account)" if tx.is_internal_transfer else None
                else:
                    macro = _af_expense_macro_bucket(cat.name if cat else "Uncategorized")
                    ext_id = f"ext-out:{_slugify_flow_key(macro)}"
                    ext_lbl = macro
                    is_rec = True
                    edge_note = None
                _ensure_ext_node(ext_id, ext_lbl, "external_destination")
                ext_nodes[ext_id]["tx_count"] += 1
                ext_nodes[ext_id]["external_in_minor"] += abs_amt
                ext_nodes[ext_id]["ledger_net_flow_minor"] += abs_amt
                acc_stats[acc.id]["external_out_minor"] += abs_amt
                _add_edge(
                    f"int:{acc.id}",
                    ext_id,
                    acc.name,
                    ext_lbl,
                    "internal",
                    "external",
                    "external_outflow",
                    is_rec,
                    abs_amt,
                    tx.id,
                    note=edge_note,
                )
        else:
            # amt > 0
            is_xfer_in = bool(tx.is_internal_transfer or _is_own_account_inflow_transfer(tx, acc, accounts, cat))
            if is_xfer_in and not _is_rsu_vest_text(desc_full):
                matched_src = _match_other_internal_account(tx, acc, accounts)
                if matched_src is not None and matched_src.id != acc.id:
                    acc_stats[acc.id]["internal_in_minor"] += amt
                    _add_edge(
                        f"int:{matched_src.id}",
                        f"int:{acc.id}",
                        matched_src.name,
                        acc.name,
                        "internal",
                        "internal",
                        "internal_one_sided",
                        False,
                        amt,
                        tx.id,
                        note=f"Missing debit leg on {matched_src.name}",
                    )
                else:
                    ext_id = "ext-in:unlinked-external-transfers"
                    ext_lbl = "Unlinked / External Transfers"
                    _ensure_ext_node(ext_id, ext_lbl, "external_source")
                    ext_nodes[ext_id]["tx_count"] += 1
                    ext_nodes[ext_id]["external_out_minor"] += amt
                    ext_nodes[ext_id]["ledger_net_flow_minor"] -= amt
                    acc_stats[acc.id]["external_in_minor"] += amt
                    _add_edge(
                        ext_id,
                        f"int:{acc.id}",
                        ext_lbl,
                        acc.name,
                        "external",
                        "internal",
                        "external_inflow",
                        False,
                        amt,
                        tx.id,
                        note="Unpaired transfer inflow (no matching internal debit account)",
                    )
            else:
                ib = _af_income_bucket_label(tx, cat, acc=acc)
                ext_id = f"ext-in:{_slugify_flow_key(ib)}"
                _ensure_ext_node(ext_id, ib, "external_source")
                ext_nodes[ext_id]["tx_count"] += 1
                ext_nodes[ext_id]["external_out_minor"] += amt
                ext_nodes[ext_id]["ledger_net_flow_minor"] -= amt
                acc_stats[acc.id]["external_in_minor"] += amt
                _add_edge(
                    ext_id,
                    f"int:{acc.id}",
                    ib,
                    acc.name,
                    "external",
                    "internal",
                    "external_inflow",
                    True,
                    amt,
                    tx.id,
                )

    # 3. Per-account balance reconciliation & coverage
    today = date.today()
    internal_nodes: list[dict] = []
    total_depository_credit_variance_minor = 0
    accounts_with_ledger = 0
    accounts_balance_only = 0

    for acc in accounts:
        st = acc_stats[acc.id]
        role = _acc_role(acc)
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)

        snaps = list(
            db.scalars(
                select(BalanceSnapshot)
                .where(BalanceSnapshot.account_id == acc.id)
                .order_by(BalanceSnapshot.snapshot_date.asc())
            )
        )
        variance_reason: str | None = None
        opening_raw: int | None = None
        pre_snaps = [s for s in snaps if s.snapshot_date <= start]
        if pre_snaps:
            opening_raw = int(pre_snaps[-1].balance_minor)
        else:
            in_win_snaps = [s for s in snaps if start < s.snapshot_date < end]
            if in_win_snaps:
                opening_raw = int(in_win_snaps[0].balance_minor)
                variance_reason = "Opening balance snapshot starts mid-period"

        closing_raw: int | None = None
        up_to_end_snaps = [s for s in snaps if s.snapshot_date < end]
        if up_to_end_snaps:
            closing_raw = int(up_to_end_snaps[-1].balance_minor)
        elif end > today:
            closing_raw = int(acc.current_balance_minor)

        opening_minor = attribute_minor(opening_raw, split_bps) if opening_raw is not None else None
        closing_minor = attribute_minor(closing_raw, split_bps) if closing_raw is not None else None

        is_liab_or_cc = bool(acc.is_liability or acc.account_class == "credit")
        balance_delta: int | None = None
        if opening_minor is not None and closing_minor is not None:
            balance_delta = (opening_minor - closing_minor) if is_liab_or_cc else (closing_minor - opening_minor)

        ledger_net = (st["external_in_minor"] + st["internal_in_minor"]) - (st["external_out_minor"] + st["internal_out_minor"])
        variance_minor: int | None = (balance_delta - ledger_net) if balance_delta is not None else None

        if st["tx_count"] == 0:
            coverage = "balance_only"
            accounts_balance_only += 1
            if variance_reason is None:
                variance_reason = "Balance-only account (0 synced transactions)"
        else:
            accounts_with_ledger += 1
            if role == "investment":
                if variance_minor is not None and variance_minor != 0:
                    coverage = "partial"
                    if variance_reason is None:
                        variance_reason = "Market/unrealized change or unlinked cash ledger"
                elif variance_minor is None:
                    coverage = "partial"
                    if variance_reason is None:
                        variance_reason = "Missing opening or closing balance snapshot"
                else:
                    coverage = "full"
            else:
                if variance_minor is not None and variance_minor != 0:
                    coverage = "partial"
                    if variance_reason is None:
                        variance_reason = "Balance delta differs from synced transactions"
                    total_depository_credit_variance_minor += abs(variance_minor)
                elif variance_reason is not None or variance_minor is None:
                    coverage = "partial"
                    if variance_reason is None:
                        variance_reason = "Missing opening or closing balance snapshot"
                else:
                    coverage = "full"

        internal_nodes.append(
            {
                "id": f"int:{acc.id}",
                "label": acc.name,
                "party": "internal",
                "role": role,
                "account_id": acc.id,
                "institution_name": getattr(acc, "institution_name", None) or acc.custom_institution_name or acc.institution_id or "",
                "account_class": acc.account_class,
                "account_subtype": acc.account_subtype or "",
                "is_liability": bool(acc.is_liability),
                "ledger_coverage": coverage,
                "tx_count": st["tx_count"],
                "opening_balance_minor": opening_minor,
                "closing_balance_minor": closing_minor,
                "balance_delta_minor": balance_delta,
                "external_in_minor": st["external_in_minor"],
                "internal_in_minor": st["internal_in_minor"],
                "internal_out_minor": st["internal_out_minor"],
                "external_out_minor": st["external_out_minor"],
                "ledger_net_flow_minor": ledger_net,
                "variance_minor": variance_minor,
                "variance_reason": variance_reason,
            }
        )

    edges_out = sorted(edge_agg.values(), key=lambda e: e["amount_minor"], reverse=True)
    ext_in_total = sum(st["external_in_minor"] for st in acc_stats.values())
    ext_out_total = sum(st["external_out_minor"] for st in acc_stats.values())
    paired_vol = sum(e["amount_minor"] for e in edges_out if e["edge_kind"] == "internal_paired")
    one_sided_out = sum(e["amount_minor"] for e in edges_out if e["edge_kind"] == "internal_one_sided" and e["note"] and "Missing credit leg" in e["note"])
    one_sided_in = sum(e["amount_minor"] for e in edges_out if e["edge_kind"] == "internal_one_sided" and e["note"] and "Missing debit leg" in e["note"])
    unmatched_gap = one_sided_out - one_sided_in
    total_ledger_net = sum(n["ledger_net_flow_minor"] for n in internal_nodes)

    reconciliation = {
        "external_inflows_minor": ext_in_total,
        "external_outflows_minor": ext_out_total,
        "net_external_cashflow_minor": ext_in_total - ext_out_total,
        "internal_paired_volume_minor": paired_vol,
        "internal_one_sided_out_minor": one_sided_out,
        "internal_one_sided_in_minor": one_sided_in,
        "unmatched_transfer_gap_minor": unmatched_gap,
        "total_ledger_net_flow_minor": total_ledger_net,
        "total_depository_credit_variance_minor": total_depository_credit_variance_minor,
        "accounts_total": len(accounts),
        "accounts_with_ledger": accounts_with_ledger,
        "accounts_balance_only": accounts_balance_only,
        "equity_trades_excluded_count": equity_trades_excluded_count,
        "is_balanced": (
            unmatched_gap == 0
            and total_depository_credit_variance_minor == 0
            and accounts_balance_only == 0
        ),
    }

    nodes_out = internal_nodes + sorted(
        ext_nodes.values(),
        key=lambda n: (0 if n["role"] == "external_source" else 1, -abs(n["ledger_net_flow_minor"]), n["label"]),
    )
    return {
        "scope": scope,
        "start_date": start.isoformat(),
        "end_date": (end - timedelta(days=1)).isoformat(),
        "nodes": nodes_out,
        "edges": edges_out,
        "reconciliation": reconciliation,
    }

def compute_cashflow_audit(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    month: str,
    months: int = 1,
) -> dict[str, Any]:
    """Evaluate 6 proactive data-health integrity checks for Cashflow."""
    from datetime import datetime, timezone
    from app.db.models import CashflowModelRecord, InstitutionConnection
    from app.services.tx_classifier import build_classification_context, classify_transaction_role

    start, end = _resolve_cashflow_window(month, months)
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_ids = [a.id for a in accounts]
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}

    flags: list[dict[str, Any]] = []

    # Current window transactions
    cur_txs: list[Transaction] = []
    if acc_ids:
        cur_txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.posted_date >= start,
                        Transaction.posted_date < end,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )

    # 1. MISSING_RECURRING_BILL: recurring outflows >= $100 in >=2 of previous 3 months missing in [start, end)
    prev_m_total = (start.year * 12 + (start.month - 1)) - 3
    p_yr, p_mon_z = divmod(prev_m_total, 12)
    prev3_start = date(p_yr, p_mon_z + 1, 1)
    if acc_ids:
        prev_outflows = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.posted_date >= prev3_start,
                        Transaction.posted_date < start,
                        Transaction.amount_minor < 0,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_internal_transfer.is_(False),
                        Transaction.is_excluded_from_cashflow.is_(False),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )
        cur_merch_keys = {
            " ".join((t.merchant_normalized or t.merchant_raw or t.description_raw or "").lower().split())
            for t in cur_txs
            if t.amount_minor < 0
        }
        rec_months: dict[str, set[str]] = defaultdict(set)
        rec_max_amt: dict[str, int] = defaultdict(int)
        rec_label: dict[str, str] = {}
        for pt in prev_outflows:
            raw_m = (pt.merchant_normalized or pt.merchant_raw or pt.description_raw or "").strip()
            mk = " ".join(raw_m.lower().split())
            if not mk:
                continue
            rec_months[mk].add(pt.posted_date.strftime("%Y-%m"))
            rec_max_amt[mk] = max(rec_max_amt[mk], abs(pt.amount_minor))
            rec_label.setdefault(mk, raw_m)
        missing_bills = [
            (rec_label[mk], rec_max_amt[mk])
            for mk, mset in rec_months.items()
            if len(mset) >= 2 and rec_max_amt[mk] >= 10_000 and mk not in cur_merch_keys
        ]
        if missing_bills:
            total_miss = sum(a for _, a in missing_bills)
            names_preview = ", ".join(n for n, _ in missing_bills[:3])
            flags.append(
                {
                    "code": "MISSING_RECURRING_BILL",
                    "severity": "warning",
                    "title": f"{len(missing_bills)} recurring bill(s) missing in period",
                    "detail": f"Expected recurring outflows >= $100 not seen in {start.isoformat()}..{end.isoformat()}: {names_preview}.",
                    "amount_minor": total_miss,
                    "count": len(missing_bills),
                    "action_route": "/transactions",
                    "action_label": "Review Transactions",
                }
            )

    # 2. BALANCE_ONLY_ACCOUNTS: active non-hidden accounts with abs(balance) > 0 and 0 txns in [start, end)
    tx_acc_ids = {t.account_id for t in cur_txs}
    bal_only_accs = [a for a in accounts if abs(a.current_balance_minor) > 0 and a.id not in tx_acc_ids]
    if bal_only_accs:
        flags.append(
            {
                "code": "BALANCE_ONLY_ACCOUNTS",
                "severity": "info",
                "title": f"{len(bal_only_accs)} account(s) have balances but no period transactions",
                "detail": "Accounts without statement or Plaid activity in this window: "
                + ", ".join(a.name for a in bal_only_accs[:3]),
                "amount_minor": sum(abs(a.current_balance_minor) for a in bal_only_accs),
                "count": len(bal_only_accs),
                "action_route": "/accounts",
                "action_label": "Upload Statement / Sync",
            }
        )

    # 3. UNMATCHED_INTERNAL_TRANSFERS
    ledger_net = compute_ledger_network(db, ctx, scope, start, end)
    unmatched_gap = int(ledger_net.get("unmatched_transfer_gap_minor") or 0)
    one_sided_edges = [e for e in ledger_net.get("edges", []) if e.get("edge_kind") == "internal_one_sided"]
    unpaired_xfers = [t for t in cur_txs if t.is_internal_transfer and not t.transfer_pair_tx_id]
    if unmatched_gap != 0 or one_sided_edges or unpaired_xfers:
        xfer_cnt = len(one_sided_edges) or len(unpaired_xfers) or 1
        xfer_amt = abs(unmatched_gap) or sum(int(e.get("amount_minor") or 0) for e in one_sided_edges) or sum(abs(t.amount_minor) for t in unpaired_xfers)
        flags.append(
            {
                "code": "UNMATCHED_INTERNAL_TRANSFERS",
                "severity": "warning",
                "title": "Unmatched internal transfer leg(s) detected",
                "detail": f"{xfer_cnt} one-sided internal transfer(s) could not be paired across accounts.",
                "amount_minor": xfer_amt,
                "count": xfer_cnt,
                "action_route": "/cashflow?tab=network",
                "action_label": "Inspect Ledger Network",
            }
        )

    # 4. UNCATEGORIZED_SPEND
    active_cur = [t for t in cur_txs if not t.is_excluded_from_cashflow]
    clf_ctx = build_classification_context(db, ctx, scope, active_cur, accounts=accounts, cats=cats)
    uncat_count = 0
    uncat_amt = 0
    for tx in active_cur:
        acc = clf_ctx.acc_map[tx.account_id]
        cat = cats.get(tx.category_id) if tx.category_id else None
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
        if role == "external_expense" and (
            tx.category_id is None or (cat is not None and cat.name.strip().lower() == "uncategorized")
        ):
            uncat_count += 1
            uncat_amt += abs(tx.amount_minor)
    if uncat_count > 0:
        flags.append(
            {
                "code": "UNCATEGORIZED_SPEND",
                "severity": "warning",
                "title": f"{uncat_count} uncategorized expense(s)",
                "detail": "Categorize uncategorized outflows so Cashflow and Flex Budget buckets stay accurate.",
                "amount_minor": uncat_amt,
                "count": uncat_count,
                "action_route": "/transactions?category_id=__uncategorized__",
                "action_label": "Categorize Transactions",
            }
        )

    # 5. PLAN_VS_ACTUALS_DRIFT
    cf_rec = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == ctx.household_id))
    if cf_rec is not None:
        plan = _build_plan_cashflow_summary(db, ctx, scope, month, False)
        exp_net_inc = int(plan.get("income_minor") or 0)
        exp_exp = int(plan.get("expense_minor") or 0)
        if exp_net_inc > 0 or exp_exp > 0:
            summary = compute_cashflow_summary(db, ctx, scope, month, months=months, include_transfers=False, source="actuals")
            act_inc_avg = int(summary["income_minor"]) // max(1, months)
            act_exp_avg = int(summary["expense_minor"]) // max(1, months)
            inc_drift = abs(act_inc_avg - exp_net_inc) / exp_net_inc if exp_net_inc > 0 else 0.0
            exp_drift = abs(act_exp_avg - exp_exp) / exp_exp if exp_exp > 0 else 0.0
            if inc_drift > 0.20 or exp_drift > 0.20:
                drift_amt = max(abs(act_inc_avg - exp_net_inc), abs(act_exp_avg - exp_exp))
                flags.append(
                    {
                        "code": "PLAN_VS_ACTUALS_DRIFT",
                        "severity": "info",
                        "title": "Actuals deviate > 20% from Cashflow Model",
                        "detail": "Comparing Net monthly actuals against Cashflow Model Net take-home / planned expenses (not Gross pay).",
                        "amount_minor": drift_amt,
                        "count": 1,
                        "action_route": "/cashflow?tab=model",
                        "action_label": "Review Cashflow Model",
                    }
                )

    # 6. STALE_OR_REAUTH_CONNECTIONS
    conns = list(
        db.scalars(
            select(InstitutionConnection).where(
                and_(
                    InstitutionConnection.household_id == ctx.household_id,
                    InstitutionConnection.status != "archived",
                )
            )
        )
    )
    stale_cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    stale_conns: list[InstitutionConnection] = []
    for c_obj in conns:
        if c_obj.status in ("needs_reauth", "error"):
            stale_conns.append(c_obj)
            continue
        if not c_obj.last_synced_at:
            stale_conns.append(c_obj)
            continue
        try:
            ls_dt = datetime.fromisoformat(c_obj.last_synced_at.replace("Z", "+00:00"))
            if ls_dt.tzinfo is None:
                ls_dt = ls_dt.replace(tzinfo=timezone.utc)
            if ls_dt < stale_cutoff:
                stale_conns.append(c_obj)
        except Exception:
            stale_conns.append(c_obj)
    if stale_conns:
        flags.append(
            {
                "code": "STALE_OR_REAUTH_CONNECTIONS",
                "severity": "warning",
                "title": f"{len(stale_conns)} connection(s) stale or needing re-auth",
                "detail": "Connections needing attention: " + ", ".join(c_obj.display_name for c_obj in stale_conns[:3]),
                "amount_minor": None,
                "count": len(stale_conns),
                "action_route": "/accounts",
                "action_label": "Check Connections",
            }
        )

    checks_total = 6
    checks_passed = checks_total - len(flags)
    return {
        "scope": scope,
        "month": month,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "status": "healthy" if not flags else "attention",
        "checks_passed": checks_passed,
        "checks_total": checks_total,
        "flags": flags,
    }
