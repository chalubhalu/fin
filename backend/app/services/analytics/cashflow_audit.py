"""Cashflow proactive 6-check data-health integrity audit."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, UTC
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Category,
    Transaction,
)
from app.db.repository import (
    ScopeType,
    ViewerContext,
    scoped_accounts_stmt,
)
from app.services.analytics.shared import (
    _resolve_cashflow_window,
)

from app.services.analytics.cashflow_flows import compute_ledger_network
from app.services.analytics.cashflow_plan import _build_plan_cashflow_summary

def compute_cashflow_audit(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    month: str,
    months: int = 1,
) -> dict[str, Any]:
    """Evaluate 6 proactive data-health integrity checks for Cashflow."""
    from app.db.models import CashflowModelRecord, InstitutionConnection
    from app.services.analytics.cashflow_sankey import compute_cashflow_summary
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
    stale_cutoff = datetime.now(UTC) - timedelta(days=7)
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
                ls_dt = ls_dt.replace(tzinfo=UTC)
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
