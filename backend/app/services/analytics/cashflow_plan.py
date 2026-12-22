"""Monthly Plan Cashflow Sankey, retained cash routing & flow classification helpers."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    Category,
    Transaction,
)
from app.db.repository import (
    ScopeType,
    ViewerContext,
    scoped_accounts_stmt,
)
from app.services.analytics.shared import (
    _classify_portfolio_account_type,
    _is_equity_trade_text,
    _is_rsu_vest_text,
    _is_schwab_or_equity_account,
    _resolve_cashflow_window,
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
                for (a, _w), amt in zip(pos, floors, strict=True)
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
    months: int = 1,
) -> dict:
    from app.services.cashflow_service import get_cashflow_model

    span = max(1, int(months or 1))
    cf = get_cashflow_model(db, ctx, scope=scope)
    summ = cf["summary"]
    gross_m = int(summ.get("monthly_gross_income_minor", 0)) * span
    tax_m = int(summ.get("monthly_tax_minor", 0)) * span
    pretax_m = sum(int(i.get("pretax_deductions_monthly_minor", 0)) for i in cf.get("income_streams", [])) * span
    tax_and_pretax = tax_m + pretax_m
    net_m = int(summ.get("monthly_net_income_minor", summ.get("monthly_income_minor", 0))) * span

    fixed_m = int(summ.get("monthly_fixed_minor", 0)) * span
    ev_m = int(summ.get("monthly_everyday_typical_minor", 0)) * span
    spor_m = int(summ.get("monthly_sporadic_minor", 0)) * span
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
        (idx, inc, int(inc.get("gross_monthly_minor") or inc.get("monthly_equivalent_minor") or 0) * span)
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
        grp_amt = sum(int(it.get("monthly_amount_minor") or 0) for it in items) * span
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

    employer_match_total = (
        sum(
            int(al.get("monthly_amount_minor") or 0)
            for al in raw_allocs
            if str(al.get("source") or "") == "employer_match"
        )
        * span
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
                f_amt = int(fx.get("monthly_amount_minor", 0)) * span
                if f_amt > 0:
                    sub_id = f"sub-fixed-{f_idx}"
                    _add_node(sub_id, str(fx.get("name") or fx.get("category") or "Fixed"), 3 + lvl_off, "subcategory", f_amt, "#FB923C")
                    sankey_links.append({"source": "out-expenses", "target": sub_id, "amount_minor": f_amt})

            if ev_m > 0:
                ev_cats = [c for c in cf.get("everyday_expenses", {}).get("categories", []) if int(c.get("typical_minor", 0)) > 0]
                if ev_cats:
                    top_ev_sum = 0
                    for c_idx, ec in enumerate(ev_cats[:4]):
                        c_amt = int(ec.get("typical_minor", 0)) * span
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

    p_start, p_end_excl = _resolve_cashflow_window(month, span)
    p_end = p_end_excl - timedelta(days=1)

    result = {
        "month": month,
        "period_start": p_start.isoformat(),
        "period_end": p_end.isoformat(),
        "period_months": span,
        "data_source": "plan",
        "income_source": "plan",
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
    from app.services.finance_invariants import log_invariant_violations, validate_cashflow_summary_invariants

    log_invariant_violations("cashflow_plan", validate_cashflow_summary_invariants(result))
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
