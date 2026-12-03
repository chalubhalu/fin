"""Cashflow actuals suggestions, final-destination flows & YTD paystub breakdown (V36-BE-03)."""
from __future__ import annotations

import json
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AuditLog,
    CashflowModelRecord,
    PaystubSnapshot,
    PlaidRecurringStream,
    PortfolioStatement,
    Transaction,
    User,
    new_uuid,
)
from app.db.repository import ScopeType, ViewerContext, get_account_split_bps, scoped_accounts_stmt
from app.services.portfolio_math import _classify_portfolio_account_type, _is_equity_trade_text, _is_rsu_vest_text, attribute_minor


from app.services.cashflow.flex_budget import _monthly_equivalent
from app.services.cashflow.recurring import (
    get_recurring_streams,
    infer_monthly_investment_flows,
    match_investment_account_from_tx,
)

def get_actuals_suggestion(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    months: int = 6,
) -> dict[str, Any]:
    """Compute Low/Typical/High everyday spending & recurring bill candidates from scoped outflow transactions."""
    inferred_flows = infer_monthly_investment_flows(db, ctx, scope=scope, months=months)
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())
    empty = {
        "scope": scope,
        "months_analyzed": 0,
        "transaction_count": 0,
        "date_range_start": None,
        "date_range_end": None,
        "monthly_low_minor": 0,
        "monthly_typical_minor": 0,
        "monthly_high_minor": 0,
        "categories": [],
        "recurring_candidates": [],
        "inferred_investment_flows": inferred_flows,
    }
    if not acc_ids:
        return empty

    all_txs = list(
        db.scalars(
            select(Transaction)
            .where(
                and_(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.amount_minor != 0,
                    Transaction.status.notin_(("removed", "split_parent")),
                    Transaction.is_internal_transfer.is_(False),
                    Transaction.is_excluded_from_cashflow.is_(False),
                    Transaction.is_quarantined.is_(False),
                )
            )
            .order_by(Transaction.posted_date.asc())
        )
    )
    if not all_txs:
        return empty

    max_dt = all_txs[-1].posted_date
    start_total_months = (max_dt.year * 12 + (max_dt.month - 1)) - (max(1, months) - 1)
    s_yr, s_mon_z = divmod(start_total_months, 12)
    start_dt = date(s_yr, s_mon_z + 1, 1)

    txs = [t for t in all_txs if t.posted_date >= start_dt]
    if not txs:
        return empty

    from app.services.tx_classifier import build_classification_context, classify_transaction_role

    clf_ctx = build_classification_context(db, ctx, scope, txs, accounts=accounts)
    month_totals: dict[str, int] = defaultdict(int)
    cat_month_totals: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    merchant_events: dict[str, list[tuple[str, str, str, int]]] = defaultdict(list)
    counted_tx_count = 0

    for t in txs:
        acc = acc_map[t.account_id]
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
        signed_amt = attribute_minor(t.amount_minor, split_bps)
        if signed_amt == 0:
            continue
        cat = clf_ctx.cats.get(t.category_id) if t.category_id else None
        role = classify_transaction_role(
            t,
            acc,
            cat,
            accounts=clf_ctx.accounts,
            inv_accounts=clf_ctx.inv_accounts,
            dep_accounts=clf_ctx.dep_accounts,
            pair_acc_by_tx_id=clf_ctx.pair_acc_by_tx_id,
            include_transfers=False,
        )
        ym = t.posted_date.strftime("%Y-%m")
        cat_name = cat.name if cat else "Uncategorized"
        if role == "expense_offset":
            month_totals[ym] -= signed_amt
            cat_month_totals[cat_name][ym] -= signed_amt
            counted_tx_count += 1
        elif role == "external_expense":
            amt = abs(signed_amt)
            month_totals[ym] += amt
            cat_month_totals[cat_name][ym] += amt
            raw_merch = (t.merchant_normalized or t.merchant_raw or t.description_raw or "Expense").strip()
            merch_key = " ".join(raw_merch.lower().split())
            merchant_events[merch_key].append((ym, raw_merch, cat_name, amt))
            counted_tx_count += 1

    months_analyzed = len(month_totals)
    if months_analyzed == 0:
        return empty

    m_vals = list(month_totals.values())
    monthly_low = min(m_vals)
    monthly_high = max(m_vals)
    monthly_typical = sum(m_vals) // months_analyzed

    categories = []
    for cat_name, m_map in cat_month_totals.items():
        vals = list(m_map.values())
        categories.append(
            {
                "name": cat_name,
                "low_minor": min(vals),
                "typical_minor": sum(vals) // months_analyzed,
                "high_minor": max(vals),
            }
        )
    categories.sort(key=lambda c: c["typical_minor"], reverse=True)

    recurring_candidates = []
    for _mkey, evs in merchant_events.items():
        distinct_months = {ev[0] for ev in evs}
        if len(distinct_months) < 2:
            continue
        amts = [ev[3] for ev in evs]
        mean_amt = sum(amts) // len(amts)
        if mean_amt <= 0:
            continue
        if max(amts) * 100 <= mean_amt * 115 and min(amts) * 100 >= mean_amt * 85:
            recurring_candidates.append(
                {
                    "name": evs[-1][1],
                    "category": evs[-1][2],
                    "monthly_amount_minor": mean_amt,
                    "occurrences": len(distinct_months),
                }
            )
    recurring_candidates.sort(key=lambda r: r["monthly_amount_minor"], reverse=True)

    return {
        "scope": scope,
        "months_analyzed": months_analyzed,
        "transaction_count": counted_tx_count,
        "date_range_start": txs[0].posted_date.isoformat(),
        "date_range_end": txs[-1].posted_date.isoformat(),
        "monthly_low_minor": monthly_low,
        "monthly_typical_minor": monthly_typical,
        "monthly_high_minor": monthly_high,
        "categories": categories,
        "recurring_candidates": recurring_candidates[:12],
        "inferred_investment_flows": inferred_flows,
    }



def compute_final_destination_savings_flows(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    """Compute net-retained savings and final-destination investment inflows over [start, end)."""
    accounts = [
        a
        for a in db.scalars(scoped_accounts_stmt(ctx, scope))
        if a.is_active and not a.is_hidden and not a.is_liability
    ]
    if not accounts:
        return []

    acc_map = {a.id: a for a in accounts}
    inv_accounts = [
        a
        for a in accounts
        if a.account_class in ("investment", "retirement")
        or _classify_portfolio_account_type(a) in ("hsa", "education", "taxable_brokerage", "retirement")
    ]
    inv_ids = {a.id for a in inv_accounts}
    dep_accounts = [a for a in accounts if a.id not in inv_ids]
    dep_ids = {a.id for a in dep_accounts}

    dest_totals: dict[str, int] = defaultdict(int)
    dest_tx_ids: dict[str, list[str]] = defaultdict(list)
    dest_provenance: dict[str, str] = {}
    dest_source_doc_id: dict[str, str | None] = {}
    dest_source_doc_title: dict[str, str | None] = {}
    dest_off_bank_payroll: dict[str, int] = defaultdict(int)
    dest_off_bank_rsu: dict[str, int] = defaultdict(int)
    dest_model_items: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def _add_dest_tx(aid: str, tx_id: str) -> None:
        if len(dest_tx_ids[aid]) < 200 and tx_id not in dest_tx_ids[aid]:
            dest_tx_ids[aid].append(tx_id)

    # 1. Depository accounts: sum ALL non-removed transactions in [start, end) including transfers.
    # Pass-through accounts (+$5k in, -$5k out) net to $0 and are excluded.
    if dep_ids:
        dep_txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(list(dep_ids)),
                        Transaction.posted_date >= start,
                        Transaction.posted_date < end,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )
        dep_net: dict[str, int] = defaultdict(int)
        dep_txs_by_acc: dict[str, list[str]] = defaultdict(list)
        for tx in dep_txs:
            acc = acc_map[tx.account_id]
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            dep_net[acc.id] += attribute_minor(tx.amount_minor, split_bps)
            if len(dep_txs_by_acc[acc.id]) < 200:
                dep_txs_by_acc[acc.id].append(tx.id)

        for acc in dep_accounts:
            net_ret = dep_net.get(acc.id, 0)
            if net_ret <= 0:
                continue
            sub = (acc.account_subtype or "").lower()
            if sub in ("savings", "money_market", "hysa", "cd", "high_yield_savings", "cash") or (
                sub == "checking" and not inv_accounts
            ):
                dest_totals[acc.id] += net_ret
                dest_provenance[acc.id] = "transactions"
                for tid in dep_txs_by_acc[acc.id]:
                    _add_dest_tx(acc.id, tid)

    # 2. Investment, retirement, 529 & HSA accounts: ALL positive contribution/vesting txs or PortfolioStatement net_contributions_minor
    inv_pos_tx_ids: set[str] = set()
    inv_pos_keys: list[tuple[str, int, date]] = []
    stmt_captured_acc_ids: set[str] = set()
    inv_any_captured: set[str] = set()
    _non_contrib_kws = (
        "dividend",
        "interest",
        "capital gain",
        "distribution",
        "sell ",
        "sold ",
        "redemption",
        "reinvest",
        "sweep",
        "gold",
        "margin",
        "rebate",
        "bonus",
        "promo",
        "cashback",
        "settlement",
        "option",
        "proceeds",
        "journal",
        "fee",
        "credit",
        "adjustment",
    )
    _brokerage_funding_kws = ("deposit", "contribution", "ach", "transfer in", "wire in")
    if inv_ids:
        inv_pos_txs = list(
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
        for tx in inv_pos_txs:
            desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
            if _is_equity_trade_text(desc_low):
                continue
            is_rsu_vest = _is_rsu_vest_text(desc_low)
            if not is_rsu_vest and any(k in desc_low for k in _non_contrib_kws):
                continue
            acc = acc_map[tx.account_id]
            if _classify_portfolio_account_type(acc) == "taxable_brokerage":
                if not is_rsu_vest and not any(k in desc_low for k in _brokerage_funding_kws):
                    continue
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            amt = attribute_minor(tx.amount_minor, split_bps)
            if amt > 0:
                dest_totals[acc.id] += amt
                dest_provenance[acc.id] = "transactions"
                inv_pos_tx_ids.add(tx.id)
                inv_pos_keys.append((acc.id, amt, tx.posted_date))
                inv_any_captured.add(acc.id)
                _add_dest_tx(acc.id, tx.id)

        # Step 2b: Outgoing transfers from depository accounts to investment accounts (BEFORE PortfolioStatement fallback!)
        if dep_ids:
            dep_pos_inflows: list[tuple[str, int, date]] = []
            inflow_window_start = start - timedelta(days=7)
            inflow_window_end = end + timedelta(days=7)
            for in_tx in db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(list(dep_ids)),
                        Transaction.amount_minor > 0,
                        Transaction.posted_date >= inflow_window_start,
                        Transaction.posted_date < inflow_window_end,
                        Transaction.transfer_pair_tx_id.is_(None),
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            ):
                in_acc = acc_map[in_tx.account_id]
                in_split = get_account_split_bps(db, in_acc, ctx.user_id, scope)
                in_amt = attribute_minor(in_tx.amount_minor, in_split)
                if in_amt > 0:
                    dep_pos_inflows.append((in_acc.id, in_amt, in_tx.posted_date))

            out_txs = list(
                db.scalars(
                    select(Transaction).where(
                        and_(
                            Transaction.account_id.in_(list(dep_ids)),
                            Transaction.amount_minor < 0,
                            Transaction.posted_date >= start,
                            Transaction.posted_date < end,
                            Transaction.status.notin_(("removed", "split_parent")),
                            Transaction.is_quarantined.is_(False),
                        )
                    )
                )
            )
            pair_ids = [t.transfer_pair_tx_id for t in out_txs if t.transfer_pair_tx_id]
            pair_acc_by_tx_id: dict[str, str] = {}
            if pair_ids:
                for p_tx in db.scalars(select(Transaction).where(Transaction.id.in_(pair_ids))):
                    pair_acc_by_tx_id[p_tx.id] = p_tx.account_id

            from app.db.models import Category

            cat_name_by_id = {
                c.id: c.name
                for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))
            }
            for tx in out_txs:
                paired_acc_id = pair_acc_by_tx_id.get(tx.transfer_pair_tx_id or "")
                if paired_acc_id and paired_acc_id in dep_ids:
                    continue  # Depository-to-depository hop: skip!
                src_acc = acc_map[tx.account_id]
                split_bps = get_account_split_bps(db, src_acc, ctx.user_id, scope)
                amt = abs(attribute_minor(tx.amount_minor, split_bps))
                if amt <= 0:
                    continue

                # Multi-hop depository check: if another depository account received the exact same amt within +/-7d,
                # this is a depository-to-depository hop (e.g. Checking -> Robinhood Savings), NOT the final investment leg.
                hop_idx = next(
                    (
                        idx
                        for idx, (in_acc_id, in_amt, in_dt) in enumerate(dep_pos_inflows)
                        if in_acc_id != src_acc.id
                        and in_amt == amt
                        and abs((in_dt - tx.posted_date).days) <= 7
                    ),
                    None,
                )
                if hop_idx is not None:
                    dep_pos_inflows.pop(hop_idx)
                    continue

                if paired_acc_id and paired_acc_id in inv_ids:
                    target_inv_id = paired_acc_id
                else:
                    matched_inv = match_investment_account_from_tx(
                        tx,
                        inv_accounts,
                        dep_accounts,
                        cat_name=cat_name_by_id.get(tx.category_id or ""),
                    )
                    target_inv_id = matched_inv.id if matched_inv is not None else None

                if target_inv_id is None:
                    continue
                if tx.transfer_pair_tx_id and tx.transfer_pair_tx_id in inv_pos_tx_ids:
                    continue

                matched_key_idx = next(
                    (
                        idx
                        for idx, (k_acc, k_amt, k_dt) in enumerate(inv_pos_keys)
                        if k_acc == target_inv_id and k_amt == amt and abs((k_dt - tx.posted_date).days) <= 10
                    ),
                    None,
                )
                if matched_key_idx is not None:
                    inv_pos_keys.pop(matched_key_idx)
                    continue

                dest_totals[target_inv_id] += amt
                dest_provenance[target_inv_id] = "transactions"
                inv_any_captured.add(target_inv_id)
                _add_dest_tx(target_inv_id, tx.id)

        span_months = max(1, (end.year - start.year) * 12 + (end.month - start.month))

        # Tier 2: Saved CashflowModelRecord investment_allocations_json for accounts with 0 Tier 1 transactions
        cf_record = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == ctx.household_id))
        if cf_record is not None and cf_record.investment_allocations_json:
            try:
                raw_model_allocs = json.loads(cf_record.investment_allocations_json)
            except Exception:
                raw_model_allocs = []
            if isinstance(raw_model_allocs, list):
                grouped_allocs: dict[str, list[dict[str, Any]]] = defaultdict(list)
                for al in raw_model_allocs:
                    if not isinstance(al, dict):
                        continue
                    tid = al.get("target_account_id")
                    m_amt = int(al.get("monthly_amount_minor") or 0)
                    if not tid or m_amt <= 0 or tid not in acc_map:
                        continue
                    if tid in inv_any_captured or dest_totals.get(tid, 0) > 0:
                        continue
                    grouped_allocs[tid].append(al)

                for tid, items in grouped_allocs.items():
                    first_doc_id: str | None = None
                    first_doc_title: str | None = None
                    for al in items:
                        m_amt = int(al.get("monthly_amount_minor") or 0)
                        scaled_amt = m_amt * span_months
                        src_kind = str(al.get("source") or "post_tax_surplus")
                        doc_id = al.get("source_document_id") or None
                        doc_title = al.get("source_document_title") or None
                        if doc_id and first_doc_id is None:
                            first_doc_id = doc_id
                            first_doc_title = doc_title
                        dest_totals[tid] += scaled_amt
                        if src_kind in ("payroll_pretax", "payroll_aftertax", "employer_match"):
                            dest_off_bank_payroll[tid] += scaled_amt
                        elif src_kind == "payroll_rsu":
                            dest_off_bank_rsu[tid] += scaled_amt
                        dest_model_items[tid].append(
                            {
                                "label": str(al.get("label") or "Investment Allocation"),
                                "monthly_amount_minor": m_amt,
                                "source": src_kind,
                                "is_overridden": bool(al.get("is_overridden", False)),
                                "source_document_id": doc_id,
                                "source_document_title": doc_title,
                            }
                        )
                    dest_source_doc_id[tid] = first_doc_id
                    dest_source_doc_title[tid] = first_doc_title
                    dest_provenance[tid] = "model_ytd" if first_doc_id else "model"
                    inv_any_captured.add(tid)

        # Tier 3: PortfolioStatement fallback ONLY when dest_totals[acc_id] == 0 AND statement fits within [start, end)
        stmts = list(
            db.scalars(
                select(PortfolioStatement).where(
                    and_(
                        PortfolioStatement.account_id.in_(list(inv_ids)),
                        PortfolioStatement.period_start >= start,
                        PortfolioStatement.period_end < end,
                        PortfolioStatement.net_contributions_minor > 0,
                    )
                )
            )
        )
        for st in stmts:
            if dest_totals.get(st.account_id, 0) > 0 or st.account_id in inv_any_captured:
                continue
            acc = acc_map[st.account_id]
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            amt = attribute_minor(st.net_contributions_minor, split_bps)
            if amt > 0:
                dest_totals[acc.id] += amt
                dest_provenance.setdefault(acc.id, "statement")
                stmt_captured_acc_ids.add(acc.id)
                inv_any_captured.add(acc.id)

        # Paystub equity/retirement deductions scaled to window months when not already captured
        for flow in infer_monthly_investment_flows(db, ctx, scope=scope, months=span_months):
            if "Paystub" not in flow["basis_label"]:
                continue
            tid = flow["target_account_id"]
            if tid not in inv_any_captured and dest_totals.get(tid, 0) == 0:
                amt_scaled = int(flow["monthly_amount_minor"]) * span_months
                dest_totals[tid] += amt_scaled
                dest_provenance.setdefault(tid, "paystub")
                if flow["basis_label"] in ("Paystub 401(k)", "Paystub HSA", "Paystub FSA"):
                    dest_off_bank_payroll[tid] += amt_scaled
                inv_any_captured.add(tid)

    out = [
        {
            "account_id": aid,
            "account_name": acc_map[aid].name,
            "institution_id": acc_map[aid].institution_id,
            "amount_minor": amt,
            "kind": acc_map[aid].account_class,
            "tx_ids": dest_tx_ids.get(aid, [])[:200],
            "provenance": dest_provenance.get(aid, "transactions"),
            "source_document_id": dest_source_doc_id.get(aid),
            "source_document_title": dest_source_doc_title.get(aid),
            "off_bank_payroll_minor": dest_off_bank_payroll.get(aid, 0),
            "off_bank_rsu_minor": dest_off_bank_rsu.get(aid, 0),
            "model_items": dest_model_items.get(aid, []),
        }
        for aid, amt in dest_totals.items()
        if amt > 0
    ]
    out.sort(key=lambda x: x["amount_minor"], reverse=True)
    return out


def _elapsed_months_from_pay_date(pay_date: date | str | None) -> int:
    if isinstance(pay_date, date):
        return max(1, pay_date.month)
    if isinstance(pay_date, str) and pay_date:
        try:
            return max(1, date.fromisoformat(pay_date[:10]).month)
        except ValueError:
            pass
    return 1


def _ytd_monthly(ytd_minor: int, elapsed_months: int) -> int:
    if ytd_minor <= 0:
        return 0
    return int((Decimal(ytd_minor) / Decimal(max(1, elapsed_months))).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def get_ytd_paystub_model_breakdown(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
) -> dict[str, Any]:
    """Derive exact monthly salary, RSU, 401(k), match, and HSA suggestions from latest YTD paystubs."""
    stmt = select(PaystubSnapshot).where(PaystubSnapshot.household_id == ctx.household_id)
    if scope == "mine":
        stmt = stmt.where(PaystubSnapshot.partner_user_id == ctx.user_id)
    elif scope == "partner":
        stmt = stmt.where(PaystubSnapshot.partner_user_id != ctx.user_id)

    stubs = list(db.scalars(stmt.order_by(PaystubSnapshot.pay_date.desc(), PaystubSnapshot.created_at.desc())))
    latest_by_owner: dict[str, PaystubSnapshot] = {}
    for stub in stubs:
        owner_key = stub.partner_user_id or ctx.user_id
        if owner_key not in latest_by_owner:
            latest_by_owner[owner_key] = stub

    users_map = {
        u.id: u.display_name
        for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
    }

    income_items: list[dict[str, Any]] = []
    contribution_items: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []

    scoped_accs = [
        a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden and not a.is_liability
    ]

    def _find_target_account(owner_id: str, kind: str) -> tuple[str | None, str | None]:
        def _hay(acc: Account) -> str:
            return " ".join(
                p for p in (acc.institution_id or "", acc.custom_institution_name or "", acc.name or "", acc.account_subtype or "") if p
            ).lower()

        def _score_list(pool: list[Account], keywords: tuple[str, ...], classes: tuple[str, ...] | None = None) -> Account | None:
            filtered = [a for a in pool if classes is None or (a.account_class or "").lower() in classes]
            # Prefer owner's own account first
            ordered = sorted(filtered, key=lambda a: (0 if a.owner_user_id == owner_id else 1))
            for a in ordered:
                h = _hay(a)
                if any(kw in h for kw in keywords):
                    return a
            return None

        if kind == "401k":
            acc = _score_list(scoped_accs, ("401k", "401(k)", "vanguard", "fidelity"), ("retirement",))
            if acc is None:
                acc = _score_list(scoped_accs, ("401k", "401(k)", "retirement"), ("retirement", "investment"))
        elif kind == "hsa":
            acc = _score_list(scoped_accs, ("hsa", "healthequity", "health equity"))
        elif kind == "rsu":
            acc = _score_list(scoped_accs, ("rsu", "google", "goog", "schwab", "morgan stanley", "etrade", "e*trade"), ("investment",))
            if acc is None:
                # Fallback to any taxable brokerage account
                ordered = sorted(
                    [a for a in scoped_accs if _classify_portfolio_account_type(a) == "taxable_brokerage"],
                    key=lambda a: (0 if a.owner_user_id == owner_id else 1),
                )
                acc = ordered[0] if ordered else None
        elif kind == "fsa":
            acc = _score_list(scoped_accs, ("fsa", "limited purpose"))
        else:
            acc = None
        return (acc.id, acc.name) if acc is not None else (None, None)

    tax_agg = {
        "total_tax_minor": 0,
        "ytd_gross_minor": 0,
        "ytd_fed_withheld_minor": 0,
        "ytd_ca_withheld_minor": 0,
        "ytd_medicare_withheld_minor": 0,
        "ytd_ss_withheld_minor": 0,
        "ytd_ca_vpdi_withheld_minor": 0,
    }

    for owner_id, stub in latest_by_owner.items():
        owner_name = users_map.get(owner_id, "Member")
        elapsed_months = _elapsed_months_from_pay_date(stub.pay_date)
        pay_date_iso = stub.pay_date.isoformat() if isinstance(stub.pay_date, date) else str(stub.pay_date or "")
        tax_year = stub.pay_date.year if isinstance(stub.pay_date, date) else (int(pay_date_iso[:4]) if pay_date_iso[:4].isdigit() else None)
        doc_title = stub.source_document_title or f"{stub.employer_name} Paystub ({pay_date_iso})"
        basis_label = f"{elapsed_months} mo YTD"

        stub_tax_total = (
            stub.ytd_fed_withheld_minor
            + stub.ytd_ca_withheld_minor
            + stub.ytd_medicare_withheld_minor
            + stub.ytd_ss_withheld_minor
            + stub.ytd_ca_vpdi_withheld_minor
        )
        tax_agg["total_tax_minor"] += stub_tax_total
        tax_agg["ytd_gross_minor"] += stub.ytd_gross_minor
        tax_agg["ytd_fed_withheld_minor"] += stub.ytd_fed_withheld_minor
        tax_agg["ytd_ca_withheld_minor"] += stub.ytd_ca_withheld_minor
        tax_agg["ytd_medicare_withheld_minor"] += stub.ytd_medicare_withheld_minor
        tax_agg["ytd_ss_withheld_minor"] += stub.ytd_ss_withheld_minor
        tax_agg["ytd_ca_vpdi_withheld_minor"] += stub.ytd_ca_vpdi_withheld_minor

        eff_tax_bps = (
            min(
                6000,
                max(
                    0,
                    int((Decimal(stub_tax_total) / Decimal(stub.ytd_gross_minor) * Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)),
                ),
            )
            if stub.ytd_gross_minor > 0
            else 0
        )
        rsu_tax_bps = (
            min(
                6000,
                max(
                    0,
                    int(
                        (
                            (Decimal(1) - Decimal(stub.ytd_rsu_offset_minor) / Decimal(stub.ytd_rsu_minor))
                            * Decimal(10000)
                        ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
                    ),
                ),
            )
            if stub.ytd_rsu_minor > 0 and stub.ytd_rsu_offset_minor > 0
            else eff_tax_bps
        )
        if stub.ytd_rsu_minor > 0 and stub.ytd_rsu_offset_minor > 0 and stub.ytd_gross_minor > stub.ytd_rsu_minor:
            rsu_tax_minor = max(0, stub.ytd_rsu_minor - stub.ytd_rsu_offset_minor)
            non_rsu_gross_minor = stub.ytd_gross_minor - stub.ytd_rsu_minor
            non_rsu_tax_minor = max(0, stub_tax_total - rsu_tax_minor)
            cash_comp_tax_bps = min(
                6000,
                max(
                    0,
                    int(
                        (Decimal(non_rsu_tax_minor) / Decimal(non_rsu_gross_minor) * Decimal(10000)).quantize(
                            Decimal("1"), rounding=ROUND_HALF_EVEN
                        )
                    ),
                ),
            )
        else:
            cash_comp_tax_bps = eff_tax_bps

        sources.append(
            {
                "document_id": stub.source_document_id or stub.id,
                "title": doc_title,
                "pay_date": pay_date_iso,
                "tax_year": tax_year,
                "elapsed_months": elapsed_months,
                "paystub_id": stub.id,
                "owner_user_id": owner_id,
                "owner_display_name": owner_name,
                "employer_name": stub.employer_name,
                "source_document_id": stub.source_document_id,
                "source_document_title": stub.source_document_title,
            }
        )

        def _base_meta(key: str, label: str, ytd_minor: int) -> dict[str, Any]:
            return {
                "id": f"ytd-{stub.id}-{key}",
                "name": label,
                "label": label,
                "owner_user_id": owner_id,
                "owner_display_name": owner_name,
                "ytd_amount_minor": ytd_minor,
                "ytd_total_minor": ytd_minor,
                "monthly_amount_minor": _ytd_monthly(ytd_minor, elapsed_months),
                "elapsed_months": elapsed_months,
                "pay_date": pay_date_iso,
                "source_document_id": stub.source_document_id,
                "source_document_title": stub.source_document_title,
                "basis_label": basis_label,
            }

        if stub.ytd_regular_minor > 0:
            item = _base_meta("salary", f"{owner_name} — Base Salary", stub.ytd_regular_minor)
            item["category"] = "salary"
            item["kind"] = "salary"
            item["cadence"] = "monthly"
            item["effective_tax_bps"] = cash_comp_tax_bps
            income_items.append(item)
        if stub.ytd_bonus_minor > 0:
            item = _base_meta("bonus", f"{owner_name} — Bonus", stub.ytd_bonus_minor)
            item["category"] = "bonus"
            item["kind"] = "bonus"
            item["cadence"] = "monthly"
            item["effective_tax_bps"] = cash_comp_tax_bps
            income_items.append(item)
        if stub.ytd_rsu_minor > 0:
            inc_rsu = _base_meta("rsu_income", f"{owner_name} — RSU / GSU Vesting", stub.ytd_rsu_minor)
            inc_rsu["category"] = "rsu"
            inc_rsu["kind"] = "rsu"
            inc_rsu["cadence"] = "monthly"
            inc_rsu["effective_tax_bps"] = rsu_tax_bps
            income_items.append(inc_rsu)

            has_offset = stub.ytd_rsu_offset_minor > 0
            net_rsu_minor = stub.ytd_rsu_offset_minor if has_offset else stub.ytd_rsu_minor
            rsu_label = f"{owner_name} — RSU / GSU Net Shares" if has_offset else f"{owner_name} — RSU / GSU Vesting"
            contrib_rsu = _base_meta("rsu_contrib", rsu_label, net_rsu_minor)
            contrib_rsu["source"] = "payroll_rsu"
            t_id, t_name = _find_target_account(owner_id, "rsu")
            contrib_rsu["target_account_id"] = t_id
            contrib_rsu["target_account_name"] = t_name
            contribution_items.append(contrib_rsu)

        k401_id, k401_name = _find_target_account(owner_id, "401k")
        if stub.ytd_pretax_401k_minor > 0:
            item = _base_meta("401k_pretax", f"{owner_name} — 401(k) Pre-Tax", stub.ytd_pretax_401k_minor)
            item["source"] = "payroll_pretax"
            item["target_account_id"] = k401_id
            item["target_account_name"] = k401_name
            contribution_items.append(item)
        if stub.ytd_aftertax_401k_minor > 0:
            item = _base_meta("401k_aftertax", f"{owner_name} — 401(k) After-Tax / Mega Backdoor", stub.ytd_aftertax_401k_minor)
            item["source"] = "payroll_aftertax"
            item["target_account_id"] = k401_id
            item["target_account_name"] = k401_name
            contribution_items.append(item)
        if stub.ytd_employer_401k_match_minor > 0:
            item = _base_meta("401k_match", f"{owner_name} — 401(k) Employer Match", stub.ytd_employer_401k_match_minor)
            item["source"] = "employer_match"
            item["target_account_id"] = k401_id
            item["target_account_name"] = k401_name
            contribution_items.append(item)

        hsa_id, hsa_name = _find_target_account(owner_id, "hsa")
        if stub.ytd_pretax_hsa_minor > 0:
            item = _base_meta("hsa_employee", f"{owner_name} — HSA Employee", stub.ytd_pretax_hsa_minor)
            item["source"] = "payroll_pretax"
            item["target_account_id"] = hsa_id
            item["target_account_name"] = hsa_name
            contribution_items.append(item)
        if stub.ytd_hsa_er_seed_minor > 0:
            item = _base_meta("hsa_employer", f"{owner_name} — HSA Employer Seed", stub.ytd_hsa_er_seed_minor)
            item["source"] = "employer_match"
            item["target_account_id"] = hsa_id
            item["target_account_name"] = hsa_name
            contribution_items.append(item)

        if stub.ytd_pretax_health_fsa_minor > 0:
            fsa_id, fsa_name = _find_target_account(owner_id, "fsa")
            item = _base_meta("health_fsa", f"{owner_name} — Limited Purpose FSA", stub.ytd_pretax_health_fsa_minor)
            item["source"] = "payroll_pretax"
            item["target_account_id"] = fsa_id
            item["target_account_name"] = fsa_name
            contribution_items.append(item)

    overall_eff_tax_bps = (
        min(
            6000,
            max(
                0,
                int(
                    (Decimal(tax_agg["total_tax_minor"]) / Decimal(tax_agg["ytd_gross_minor"]) * Decimal(10000)).quantize(
                        Decimal("1"), rounding=ROUND_HALF_EVEN
                    )
                ),
            ),
        )
        if tax_agg["ytd_gross_minor"] > 0
        else 0
    )

    return {
        "scope": scope,
        "income_items": income_items,
        "contribution_items": contribution_items,
        "sources": sources,
        "tax_summary": {
            "total_tax_minor": tax_agg["total_tax_minor"],
            "effective_tax_bps": overall_eff_tax_bps,
            "ytd_fed_withheld_minor": tax_agg["ytd_fed_withheld_minor"],
            "ytd_ca_withheld_minor": tax_agg["ytd_ca_withheld_minor"],
            "ytd_medicare_withheld_minor": tax_agg["ytd_medicare_withheld_minor"],
            "ytd_ss_withheld_minor": tax_agg["ytd_ss_withheld_minor"],
            "ytd_ca_vpdi_withheld_minor": tax_agg["ytd_ca_vpdi_withheld_minor"],
        },
    }
