"""Net Worth calculation, anomaly guardrails, snapshot sanitization, and date breakdown (v2.25.0)."""

from __future__ import annotations

import copy
import re
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, or_, select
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
    STALE_AFTER_DAYS,
    _build_inv_tokens,
    _classify_portfolio_account_type,
    _is_equity_trade_text,
    _is_misplaced_my529_holding,
    _is_non_nw_transfer_tx,
    _is_own_account_inflow_transfer,
    attribute_minor,
    compute_market_value_minor,
    currency_exponent,
    is_account_stale,
)

def _holdings_sum_by_account(db: Session, acc_ids: list[str]) -> dict[str, int]:
    if not acc_ids:
        return {}
    sums: dict[str, int] = defaultdict(int)
    rows = db.execute(
        select(Holding, Account, Security)
        .join(Account, Holding.account_id == Account.id)
        .join(Security, Holding.security_id == Security.id)
        .where(Holding.account_id.in_(acc_ids))
    ).all()
    for h, acc, sec in rows:
        if _is_misplaced_my529_holding(acc, sec.symbol, sec.name):
            continue
        sums[h.account_id] += h.market_value_minor
    return sums


def _effective_account_balance_minor(acc: Account, holdings_sum: int) -> int:
    """Crash guardrail: if an investment/retirement account has holdings > 0 and balance is 0 or <50% of holdings, use holdings_sum."""
    if not acc.is_liability and acc.account_class in ("investment", "retirement") and holdings_sum > 0:
        if acc.current_balance_minor == 0 or acc.current_balance_minor * 2 < holdings_sum:
            return holdings_sum
    return acc.current_balance_minor


def _guarded_today_account_balances(
    db: Session,
    active_accounts: list[Account],
    holdings_sums: dict[str, int],
) -> tuple[dict[str, int], list[dict]]:
    """Hold prior verified balance when an unexplained >=15% (>$10k) asset drop or >=50% (>$10k) liability spike occurs."""
    eff_bal_by_acc: dict[str, int] = {}
    anomalies: list[dict] = []
    if not active_accounts:
        return eff_bal_by_acc, anomalies

    today_dt = date.today()
    min_prior_dt = today_dt - timedelta(days=30)
    snap_floor_dt = today_dt - timedelta(days=65)
    cutoff_tx_dt = today_dt - timedelta(days=7)
    acc_ids = [a.id for a in active_accounts]

    # Batch 1: load all relevant BalanceSnapshots across all active accounts in one query
    snaps = list(
        db.scalars(
            select(BalanceSnapshot)
            .where(
                and_(
                    BalanceSnapshot.account_id.in_(acc_ids),
                    BalanceSnapshot.snapshot_date >= snap_floor_dt,
                    or_(
                        and_(
                            BalanceSnapshot.snapshot_date == today_dt,
                            BalanceSnapshot.source == "manual_verified",
                        ),
                        and_(
                            BalanceSnapshot.snapshot_date < today_dt,
                            BalanceSnapshot.balance_minor > 0,
                        ),
                    ),
                )
            )
            .order_by(BalanceSnapshot.account_id.asc(), BalanceSnapshot.snapshot_date.desc())
        )
    )
    manual_today_by_acc: dict[str, BalanceSnapshot] = {}
    prior_snaps_by_acc: dict[str, list[BalanceSnapshot]] = defaultdict(list)
    for s in snaps:
        if s.snapshot_date == today_dt and s.source == "manual_verified":
            if s.account_id not in manual_today_by_acc:
                manual_today_by_acc[s.account_id] = s
        elif s.snapshot_date < today_dt:
            prior_snaps_by_acc[s.account_id].append(s)

    # Batch 2: load qualifying recent transaction amounts across all active accounts in one query
    tx_rows = db.execute(
        select(Transaction.account_id, Transaction.amount_minor).where(
            and_(
                Transaction.account_id.in_(acc_ids),
                Transaction.posted_date >= cutoff_tx_dt,
                Transaction.status.notin_(("removed", "split_parent")),
            )
        )
    ).all()
    recent_tx_amts_by_acc: dict[str, list[int]] = defaultdict(list)
    for aid, amt in tx_rows:
        recent_tx_amts_by_acc[aid].append(int(amt))

    for acc in active_accounts:
        cur_bal = _effective_account_balance_minor(acc, holdings_sums.get(acc.id, 0))
        eff_bal_by_acc[acc.id] = cur_bal

        manual_today = manual_today_by_acc.get(acc.id)
        if manual_today is not None:
            eff_bal_by_acc[acc.id] = manual_today.balance_minor
            continue

        prior_list = prior_snaps_by_acc.get(acc.id, [])
        prev_snap = next((s for s in prior_list if s.snapshot_date >= min_prior_dt and s.balance_minor > 0), None)
        if prev_snap is None or prev_snap.balance_minor <= 0:
            continue

        prev_bal = prev_snap.balance_minor
        recent_amts = recent_tx_amts_by_acc.get(acc.id, [])
        if not acc.is_liability:
            drop_minor = prev_bal - cur_bal
            if drop_minor > 1_000_000 and drop_minor * 100 >= prev_bal * 15:
                prior_floor = prev_snap.snapshot_date - timedelta(days=30)
                prior_before_prev = next(
                    (
                        s
                        for s in prior_list
                        if prior_floor <= s.snapshot_date < prev_snap.snapshot_date and s.balance_minor > 0
                    ),
                    None,
                )
                if (
                    prior_before_prev is not None
                    and prev_bal > prior_before_prev.balance_minor * 2
                    and cur_bal <= prior_before_prev.balance_minor * 2
                ):
                    continue
                half_drop = -(drop_minor // 2)
                if not any(amt <= half_drop for amt in recent_amts):
                    eff_bal_by_acc[acc.id] = prev_bal
                    drop_bps = int(
                        (Decimal(drop_minor) * Decimal("10000") / Decimal(prev_bal)).quantize(
                            Decimal("1"), rounding=ROUND_HALF_EVEN
                        )
                    )
                    anomalies.append(
                        {
                            "account_id": acc.id,
                            "account_name": acc.name,
                            "institution_id": acc.institution_id,
                            "previous_balance_minor": prev_bal,
                            "reported_balance_minor": cur_bal,
                            "protected_balance_minor": prev_bal,
                            "current_balance_minor": prev_bal,
                            "drop_minor": drop_minor,
                            "drop_pct_bps": drop_bps,
                            "drop_bps": drop_bps,
                            "direction": "asset_drop",
                            "reason": "Unexplained >=15% balance drop with no matching outflow transaction — held at prior verified balance pending your confirmation",
                            "recommended_actions": ["restore_prior", "accept_reported"],
                        }
                    )
        else:
            spike_minor = cur_bal - prev_bal
            if spike_minor > 1_000_000 and spike_minor * 100 >= prev_bal * 50:
                half_spike = spike_minor // 2
                if not any(amt >= half_spike for amt in recent_amts):
                    eff_bal_by_acc[acc.id] = prev_bal
                    spike_bps = int(
                        (Decimal(spike_minor) * Decimal("10000") / Decimal(prev_bal)).quantize(
                            Decimal("1"), rounding=ROUND_HALF_EVEN
                        )
                    )
                    anomalies.append(
                        {
                            "account_id": acc.id,
                            "account_name": acc.name,
                            "institution_id": acc.institution_id,
                            "previous_balance_minor": prev_bal,
                            "reported_balance_minor": cur_bal,
                            "protected_balance_minor": prev_bal,
                            "current_balance_minor": prev_bal,
                            "drop_minor": -spike_minor,
                            "drop_pct_bps": spike_bps,
                            "drop_bps": spike_bps,
                            "direction": "liability_spike",
                            "reason": "Unexplained >=50% liability spike with no matching transaction — held at prior verified balance pending your confirmation",
                            "recommended_actions": ["restore_prior", "accept_reported"],
                        }
                    )
    return eff_bal_by_acc, anomalies


def resolve_net_worth_anomaly(
    db: Session,
    ctx: ViewerContext,
    account_id: str,
    action: str,
) -> dict:
    """Resolve a Net Worth circuit-breaker anomaly via restore_prior or accept_reported."""
    from app.db.models import AuditLog
    from app.errors import ApiError

    acc = db.scalar(
        select(Account).where(
            and_(
                Account.id == account_id,
                Account.household_id == ctx.household_id,
            )
        )
    )
    if acc is None:
        raise ApiError("NOT_FOUND", "Account not found.", status_code=404)

    today_dt = date.today()
    if action == "restore_prior":
        prev_snap = db.scalar(
            select(BalanceSnapshot)
            .where(
                and_(
                    BalanceSnapshot.account_id == acc.id,
                    BalanceSnapshot.snapshot_date < today_dt,
                    BalanceSnapshot.balance_minor > 0,
                )
            )
            .order_by(BalanceSnapshot.snapshot_date.desc())
            .limit(1)
        )
        if prev_snap is None:
            raise ApiError("VALIDATION_ERROR", "No prior verified balance snapshot found to restore.", status_code=400)
        target_bal = prev_snap.balance_minor
        acc.current_balance_minor = target_bal
    elif action == "accept_reported":
        target_bal = acc.current_balance_minor
    else:
        raise ApiError("VALIDATION_ERROR", f"Invalid action: {action}", status_code=400)

    today_snap = db.scalar(
        select(BalanceSnapshot).where(
            and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == today_dt)
        )
    )
    if today_snap is None:
        db.add(
            BalanceSnapshot(
                account_id=acc.id,
                snapshot_date=today_dt,
                balance_minor=target_bal,
                source="manual_verified",
            )
        )
    else:
        today_snap.balance_minor = target_bal
        today_snap.source = "manual_verified"

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action=f"net_worth.anomaly_{action}",
            target_type="account",
            target_id=acc.id,
            metadata_json=f'{{"balance_minor": {target_bal}}}',
        )
    )
    db.commit()
    return {
        "account_id": acc.id,
        "action": action,
        "balance_minor": target_bal,
        "status": "resolved",
    }


def compute_net_worth_summary(db: Session, ctx: ViewerContext, scope: ScopeType) -> dict:
    accounts = list(db.scalars(scoped_accounts_stmt(ctx, scope)))
    active_accounts = [a for a in accounts if a.is_active and not a.is_hidden]
    holdings_sums = _holdings_sum_by_account(db, [a.id for a in active_accounts])
    eff_bal_by_acc, crash_anomalies = _guarded_today_account_balances(db, active_accounts, holdings_sums)

    by_ccy: dict[str, dict[str, int]] = {}
    for acc in active_accounts:
        ccy = (acc.currency or "USD").upper()
        if ccy not in by_ccy:
            by_ccy[ccy] = {"assets_minor": 0, "liabilities_minor": 0, "account_count": 0}
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
        val = attribute_minor(eff_bal_by_acc[acc.id], split_bps)
        if acc.is_liability:
            by_ccy[ccy]["liabilities_minor"] += abs(val)
        else:
            by_ccy[ccy]["assets_minor"] += val
        by_ccy[ccy]["account_count"] += 1

    currency_breakdowns = [
        {
            "currency": ccy,
            "currency_exponent": currency_exponent(ccy),
            "assets_minor": vals["assets_minor"],
            "liabilities_minor": vals["liabilities_minor"],
            "net_worth_minor": vals["assets_minor"] - vals["liabilities_minor"],
            "account_count": vals["account_count"],
        }
        for ccy, vals in sorted(by_ccy.items(), key=lambda kv: (kv[0] != "USD", kv[0]))
    ]

    usd_vals = by_ccy.get("USD", {"assets_minor": 0, "liabilities_minor": 0})
    assets_minor = usd_vals["assets_minor"]
    liabilities_minor = usd_vals["liabilities_minor"]
    net_worth_minor = assets_minor - liabilities_minor
    has_multi_currency = any(ccy != "USD" for ccy in by_ccy)

    # Compute 30-day delta for base currency (USD) if historical snapshots exist
    target_date = date.today() - timedelta(days=30)
    delta_30d_minor: int | None = None
    usd_accounts = [a for a in active_accounts if (a.currency or "USD").upper() == "USD"]
    if usd_accounts:
        prior_assets = 0
        prior_liabilities = 0
        found_any_prior = False
        for acc in usd_accounts:
            snap = db.scalar(
                select(BalanceSnapshot)
                .where(and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date <= target_date))
                .order_by(BalanceSnapshot.snapshot_date.desc())
                .limit(1)
            )
            if snap is not None:
                found_any_prior = True
                split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
                val = attribute_minor(snap.balance_minor, split_bps)
                if acc.is_liability:
                    prior_liabilities += abs(val)
                else:
                    prior_assets += val
        if found_any_prior:
            delta_30d_minor = net_worth_minor - (prior_assets - prior_liabilities)

    return {
        "scope": scope,
        "currency": "USD",
        "assets_minor": assets_minor,
        "liabilities_minor": liabilities_minor,
        "net_worth_minor": net_worth_minor,
        "delta_30d_minor": delta_30d_minor,
        "as_of": datetime.now(timezone.utc).isoformat(),
        "account_count": len(active_accounts),
        "has_multi_currency": has_multi_currency,
        "currency_breakdowns": currency_breakdowns,
        "crash_anomalies": crash_anomalies,
    }


def compute_realtime_net_worth(db: Session, ctx: ViewerContext, scope: ScopeType) -> dict:
    """Compute Robinhood-style realtime Net Worth with intraday day-change, constant_untracked flags, and crash anomalies."""
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_ids = [a.id for a in accounts]
    holdings_rows = (
        db.execute(
            select(Holding, Security, SecurityQuote)
            .join(Security, Holding.security_id == Security.id)
            .outerjoin(SecurityQuote, SecurityQuote.security_id == Security.id)
            .where(Holding.account_id.in_(acc_ids))
        ).all()
        if acc_ids
        else []
    )
    holdings_by_acc: dict[str, list[tuple[Holding, Security, SecurityQuote | None]]] = defaultdict(list)
    acc_by_id = {a.id: a for a in accounts}
    for h, s, q in holdings_rows:
        acc_obj = acc_by_id.get(h.account_id)
        if acc_obj is not None and _is_misplaced_my529_holding(acc_obj, s.symbol, s.name):
            continue
        holdings_by_acc[h.account_id].append((h, s, q))

    assets_minor = 0
    liabilities_minor = 0
    total_day_change_minor = 0
    live_priced_count = 0
    untracked_accounts: list[dict] = []
    account_dtos: list[dict] = []
    holdings_sums = _holdings_sum_by_account(db, acc_ids)
    guarded_bal_by_acc, crash_anomalies = _guarded_today_account_balances(db, accounts, holdings_sums)
    guarded_ids = {a["account_id"] for a in crash_anomalies}
    eff_bal_by_acc: dict[str, int] = {}

    for acc in accounts:
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
        acc_holdings = holdings_by_acc.get(acc.id, [])
        is_inv = acc.account_class in ("investment", "retirement") or _classify_portfolio_account_type(acc) in (
            "hsa",
            "education",
            "taxable_brokerage",
            "retirement",
        )

        acc_day_change = 0
        reason: str | None = None
        if acc.is_liability or not is_inv:
            pricing_mode = "cash_or_liability"
            raw_val = guarded_bal_by_acc.get(acc.id, acc.current_balance_minor)
        else:
            quoted_holdings = [
                (h, s, q)
                for h, s, q in acc_holdings
                if not h.price_is_stale and h.quote_source != "account_balance" and h.market_value_minor > 0
            ]
            holdings_total = sum(h.market_value_minor for h, _s, _q in quoted_holdings)
            if acc.id in guarded_ids:
                pricing_mode = "constant_untracked" if not quoted_holdings else "live_holdings"
                raw_val = guarded_bal_by_acc[acc.id]
            elif quoted_holdings and holdings_total > 0:
                pricing_mode = "live_holdings"
                live_priced_count += 1
                raw_val = guarded_bal_by_acc.get(acc.id, acc.current_balance_minor)
                for h, _s, q in quoted_holdings:
                    prev_dec = q.previous_close_decimal if q is not None else None
                    if prev_dec:
                        try:
                            if Decimal(prev_dec) > 0:
                                prev_mv = int(
                                    (Decimal(h.quantity_decimal) * Decimal(prev_dec) * Decimal("100")).quantize(
                                        Decimal("1"), rounding=ROUND_HALF_EVEN
                                    )
                                )
                                acc_day_change += h.market_value_minor - prev_mv
                        except Exception:
                            pass
            else:
                pricing_mode = "constant_untracked"
                reason = "Holdings unknown — assumed constant"
                raw_val = guarded_bal_by_acc.get(acc.id, acc.current_balance_minor)

        eff_bal_by_acc[acc.id] = raw_val
        attr_val = attribute_minor(raw_val, split_bps)
        attr_day = attribute_minor(acc_day_change, split_bps)

        if acc.is_liability:
            liabilities_minor += abs(attr_val)
        else:
            assets_minor += attr_val
            total_day_change_minor += attr_day

        dto = {
            "account_id": acc.id,
            "account_name": acc.name,
            "institution_id": acc.institution_id,
            "account_class": acc.account_class,
            "pricing_mode": pricing_mode,
            "value_minor": attr_val,
            "day_change_minor": attr_day,
            "reason": reason,
        }
        account_dtos.append(dto)
        if pricing_mode == "constant_untracked":
            untracked_accounts.append(dto)

    net_worth_minor = assets_minor - liabilities_minor
    prev_nw = net_worth_minor - total_day_change_minor
    day_change_bps = (
        int((Decimal(total_day_change_minor) * Decimal("10000") / Decimal(prev_nw)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if prev_nw > 0
        else 0
    )
    return {
        "scope": scope,
        "currency": "USD",
        "net_worth_minor": net_worth_minor,
        "assets_minor": assets_minor,
        "liabilities_minor": liabilities_minor,
        "day_change_minor": total_day_change_minor,
        "day_change_bps": day_change_bps,
        "live_priced_count": live_priced_count,
        "untracked_accounts": untracked_accounts,
        "crash_anomalies": crash_anomalies,
        "accounts": account_dtos,
        "as_of": datetime.now(timezone.utc).isoformat(),
    }


def _build_range_dates(
    range_key: str,
    today: date,
    extra_dates: set[date],
    *,
    floor_date: date | None = None,
) -> tuple[date, int | None, list[date]]:
    """Build a dense range-appropriate date grid plus all real snapshot/statement dates."""
    range_days = {"1D": 1, "1W": 7, "1M": 30, "3M": 90, "6M": 180, "1Y": 365, "3Y": 1095, "5Y": 1825}.get(range_key)
    if range_key == "YTD":
        start_date = date(today.year, 1, 1)
    elif range_days is not None:
        start_date = today - timedelta(days=range_days)
    else:
        start_date = min(extra_dates) if extra_dates else (today - timedelta(days=365))
    if floor_date is not None:
        start_date = max(start_date, floor_date)
    if start_date > today:
        start_date = today

    dates: set[date] = {start_date, today}
    dates.update(d for d in extra_dates if start_date <= d <= today)

    if range_key == "1D":
        pass
    elif range_key in ("1W", "1M", "3M", "6M", "YTD", "1Y") or (today - start_date).days <= 370:
        cur = start_date
        while cur <= today:
            dates.add(cur)
            cur += timedelta(days=1)
    else:
        cur_y, cur_m = start_date.year, start_date.month
        while True:
            for day_num in (1, 15):
                cand = date(cur_y, cur_m, day_num)
                if start_date <= cand < today:
                    dates.add(cand)
            cur_m += 1
            if cur_m > 12:
                cur_m = 1
                cur_y += 1
            if date(cur_y, cur_m, 1) >= today:
                break

    return start_date, range_days, sorted(dates)

_SNAPSHOT_SOURCE_PRIORITY: dict[str, int] = {
    "manual_verified": 6,
    "manual": 5,
    "plaid": 4,
    "sync": 4,
    "statement_pdf": 3,
    "statement": 3,
    "statement_balance": 3,
    "portfolio_statement": 2,
    "market_backfill": 1,
}


def _snapshot_priority(source: str | None) -> int:
    return _SNAPSHOT_SOURCE_PRIORITY.get((source or "manual").strip().lower(), 1)


def _build_sanitized_account_snapshots(
    acc: Account,
    snaps: list[BalanceSnapshot],
    stmts: list[PortfolioStatement],
    today: date,
    *,
    anchor_today_val: int | None = None,
) -> tuple[list[tuple[date, int, str]], list[dict]]:
    """Deduplicate by source priority and filter V-dip / V-spike / $0-cliff outliers on historical points."""
    eff_today = int(anchor_today_val if anchor_today_val is not None else (acc.current_balance_minor or 0))
    by_date: dict[date, tuple[int, str, int]] = {}

    for s in snaps:
        src = (s.source or "manual").strip().lower()
        prio = _snapshot_priority(src)
        cur = by_date.get(s.snapshot_date)
        if cur is None or prio > cur[2]:
            by_date[s.snapshot_date] = (int(s.balance_minor), src, prio)

    for st in stmts:
        end_val = int(st.ending_value_minor)
        if end_val <= 0 and eff_today > 0:
            continue
        prio = _snapshot_priority("portfolio_statement")
        cur = by_date.get(st.period_end)
        if cur is None or prio > cur[2]:
            by_date[st.period_end] = (end_val, "portfolio_statement", prio)

    if anchor_today_val is not None:
        for dt_key, (_v, src_key, prio_key) in list(by_date.items()):
            if dt_key >= today and src_key != "manual_verified":
                by_date[dt_key] = (eff_today, src_key, prio_key)

    candidates = sorted((d, val, src) for d, (val, src, _p) in by_date.items())
    accepted: list[tuple[date, int, str]] = []
    excluded: list[dict] = []

    for idx, (d, val, src) in enumerate(candidates):
        if d >= today or src == "manual_verified":
            accepted.append((d, val, src))
            continue

        prev_val = accepted[-1][1] if accepted else None
        next_dt, next_val = (
            (candidates[idx + 1][0], candidates[idx + 1][1])
            if idx + 1 < len(candidates)
            else (today, eff_today)
        )

        is_anomaly = False
        if acc.is_liability:
            if prev_val is not None:
                ref_max = max(prev_val, next_val)
                spike_ceil = max(
                    int((Decimal(ref_max) * Decimal("2.5")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)),
                    ref_max + 5_000_000,
                )
                if val > spike_ceil:
                    is_anomaly = True
            elif (next_dt - d).days <= 35:
                spike_ceil = max(
                    int((Decimal(next_val) * Decimal("2.5")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)),
                    next_val + 5_000_000,
                )
                if val > spike_ceil:
                    is_anomaly = True
        else:
            if val == 0 and next_val >= 100_000:
                is_anomaly = True
            elif prev_val is None and next_val >= 100_000 and (next_dt - d).days <= 35:
                dip_floor = int((Decimal(next_val) * Decimal("0.35")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                spike_ceil = int((Decimal(next_val) * Decimal("2.8")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                if val < dip_floor or val > spike_ceil:
                    is_anomaly = True
            elif prev_val is not None and prev_val >= 100_000 and next_val >= 100_000:
                dip_floor = int((Decimal(min(prev_val, next_val)) * Decimal("0.45")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                spike_ceil = int((Decimal(max(prev_val, next_val)) * Decimal("2.5")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                if val < dip_floor or val > spike_ceil:
                    is_anomaly = True

        if is_anomaly:
            excluded.append({"date": d.isoformat(), "balance_minor": val, "source": src})
        else:
            accepted.append((d, val, src))

    # Backward Cliff Filter: strip consecutive corrupted/partial snapshots right before today's full balance
    if (
        not acc.is_liability
        and (acc.account_class or "").lower() in ("investment", "retirement")
        and eff_today >= 5_000_000
    ):
        anchor_dt = today
        anchor_val = eff_today
        kept_rev: list[tuple[date, int, str]] = []
        for d, val, src in reversed(accepted):
            if d >= today or src == "manual_verified":
                kept_rev.append((d, val, src))
                anchor_dt, anchor_val = d, val
                continue
            age_days = (anchor_dt - d).days
            diff = abs(anchor_val - val)
            if (
                age_days <= 60
                and diff >= 5_000_000
                and (val * 100 < anchor_val * 45 or val * 100 > anchor_val * 250)
            ):
                excluded.append(
                    {
                        "date": d.isoformat(),
                        "balance_minor": val,
                        "source": src,
                        "reason": "backward_cliff_outlier",
                    }
                )
            elif (
                age_days <= 365
                and diff >= 10_000_000
                and (val * 100 < anchor_val * 20 or val * 100 > anchor_val * 500)
            ):
                excluded.append(
                    {
                        "date": d.isoformat(),
                        "balance_minor": val,
                        "source": src,
                        "reason": "partial_account_outlier",
                    }
                )
            else:
                kept_rev.append((d, val, src))
                anchor_dt, anchor_val = d, val
        accepted = list(reversed(kept_rev))

    return accepted, excluded


def _smooth_series_single_day_glitches(points: list[dict], today_iso: str) -> list[dict]:
    """Defense-in-depth circuit breaker smoothing single-day V-dips (>=25% & >=$50k) or V-spikes (>=50% & >=$100k)."""
    if len(points) < 3:
        return points
    for i in range(1, len(points) - 1):
        pt = points[i]
        if pt["date"] >= today_iso:
            continue
        prev_pt = points[i - 1]
        next_pt = points[i + 1]
        nw = int(pt["net_worth_minor"])
        prev_nw = int(prev_pt["net_worth_minor"])
        next_nw = int(next_pt["net_worth_minor"])
        ref_min = min(prev_nw, next_nw)
        ref_max = max(prev_nw, next_nw)
        if ref_min < 1_000_000:
            continue
        dip_thresh = max(
            int((Decimal(ref_min) * Decimal("0.25")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)),
            5_000_000,
        )
        spike_thresh = max(
            int((Decimal(ref_max) * Decimal("0.50")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)),
            10_000_000,
        )
        if (ref_min - nw) >= dip_thresh or (nw - ref_max) >= spike_thresh:
            d0 = date.fromisoformat(prev_pt["date"][:10])
            di = date.fromisoformat(pt["date"][:10])
            d1 = date.fromisoformat(next_pt["date"][:10])
            denom = max(1, (d1 - d0).days)
            frac = Decimal(max(0, (di - d0).days)) / Decimal(denom)
            new_assets = int(
                (Decimal(prev_pt["assets_minor"]) + (Decimal(next_pt["assets_minor"]) - Decimal(prev_pt["assets_minor"])) * frac).quantize(
                    Decimal("1"), rounding=ROUND_HALF_EVEN
                )
            )
            new_liab = int(
                (
                    Decimal(prev_pt["liabilities_minor"])
                    + (Decimal(next_pt["liabilities_minor"]) - Decimal(prev_pt["liabilities_minor"])) * frac
                ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )
            pt["assets_minor"] = new_assets
            pt["liabilities_minor"] = new_liab
            pt["net_worth_minor"] = new_assets - new_liab
            if "is_interpolated" in pt:
                pt["is_interpolated"] = True
    return points


def _reconstruct_account_balance(
    acc: Account,
    d: date,
    today: date,
    snaps_for_acc: list[tuple[date, int]],
    txs_for_acc: list[Transaction],
    start_date: date,
    range_days: int | None,
    *,
    today_balance_override: int | None = None,
) -> int:
    """Reconstruct account balance on date `d` using exact snapshots, interpolation, or reverse tx walk."""
    eff_today = today_balance_override if today_balance_override is not None else acc.current_balance_minor
    exact = [pair for pair in snaps_for_acc if pair[0] == d]
    if exact:
        return exact[-1][1]
    if d == today:
        return eff_today

    has_historical_snaps = any(pair[0] < today for pair in snaps_for_acc)
    if acc.account_class in ("investment", "retirement") or (acc.is_liability and has_historical_snaps):
        # Never reverse-walk investment trades, and never reverse-walk liabilities when snapshots exist
        # (since internal transfer payments are excluded from txs_for_acc).
        if not snaps_for_acc:
            return eff_today
        prior = [pair for pair in snaps_for_acc if pair[0] < d]
        after = [pair for pair in snaps_for_acc if pair[0] > d]
        if prior and after:
            d0, v0 = prior[-1]
            d1, v1 = after[0]
        elif prior and d < today:
            d0, v0 = prior[-1]
            d1, v1 = today, eff_today
        else:
            # Before earliest known snapshot: carry flat from earliest known snapshot (never drop to 0)
            return snaps_for_acc[0][1]
        denom = max(1, (d1 - d0).days)
        frac = Decimal(max(0, (d - d0).days)) / Decimal(denom)
        return int((Decimal(v0) + (Decimal(v1) - Decimal(v0)) * frac).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

    if txs_for_acc:
        # Walk back from earliest snapshot strictly after d, or today's current_balance_minor
        after_snaps = [pair for pair in snaps_for_acc if pair[0] > d]
        if after_snaps:
            anchor_date, anchor_bal = after_snaps[0]
        else:
            anchor_date, anchor_bal = today, eff_today

        delta_sum = sum(
            tx.amount_minor for tx in txs_for_acc if d < tx.posted_date <= anchor_date
        )
        if acc.is_liability:
            return max(0, abs(anchor_bal) + delta_sum)
        return max(0, anchor_bal - delta_sum)

    prior = [pair for pair in snaps_for_acc if pair[0] <= d]
    if prior:
        return prior[-1][1]
    return snaps_for_acc[0][1] if snaps_for_acc else eff_today


def _build_intraday_points(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    range_key: str,
    today: date,
    accounts: list[Account],
    guarded_bal_by_acc: dict[str, int],
    daily_points: list[dict],
    intraday_fetcher: Any | None = None,
) -> list[dict]:
    """Build high-resolution 1D (15m/30m) or 1W (60m/6h) Net Worth points anchored to guarded today NW."""
    has_stale = any(is_account_stale(a) for a in accounts)
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())

    realtime_day_change_minor = 0
    live_priced_count = 0
    if range_key == "1D":
        rt = compute_realtime_net_worth(db, ctx, scope)
        realtime_day_change_minor = int(rt.get("day_change_minor") or 0)
        live_priced_count = int(rt.get("live_priced_count") or 0)

    guarded_today_assets = 0
    guarded_today_liab = 0
    for acc in accounts:
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
        val = attribute_minor(guarded_bal_by_acc.get(acc.id, acc.current_balance_minor), split_bps)
        if acc.is_liability:
            guarded_today_liab += abs(val)
        else:
            guarded_today_assets += val
    guarded_today_nw = guarded_today_assets - guarded_today_liab

    live_holdings: list[tuple[Holding, Security, int]] = []
    live_holdings_today_mv = 0
    if acc_ids:
        rows = db.execute(
            select(Holding, Security)
            .join(Security, Holding.security_id == Security.id)
            .where(and_(Holding.account_id.in_(acc_ids), Security.symbol != "CASH/FUND"))
        ).all()
        for h, sec in rows:
            acc = acc_map.get(h.account_id)
            if acc is None or acc.is_liability:
                continue
            if _is_misplaced_my529_holding(acc, sec.symbol, sec.name):
                continue
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            mv_attr = attribute_minor(int(h.market_value_minor or 0), split_bps)
            if mv_attr <= 0:
                continue
            live_holdings.append((h, sec, split_bps))
            live_holdings_today_mv += mv_attr

    base_assets = guarded_today_assets - live_holdings_today_mv
    symbols = sorted({sec.symbol for _h, sec, _bps in live_holdings})

    bars_by_sym: dict[str, list[tuple[str, Decimal]]] = {}
    if symbols:
        if intraday_fetcher is None:
            from app.services.market_data import default_intraday_fetcher

            fetcher = default_intraday_fetcher
        else:
            fetcher = intraday_fetcher
        try:
            bars_by_sym = fetcher(symbols, range_key) or {}
        except Exception:
            bars_by_sym = {}

    if bars_by_sym:
        ts_set: set[str] = set()
        price_lookup: dict[str, dict[str, Decimal]] = {}
        first_price: dict[str, Decimal] = {}
        for sym, bars in bars_by_sym.items():
            if not bars:
                continue
            sorted_bars = sorted(bars, key=lambda b: b[0])
            first_price[sym] = Decimal(str(sorted_bars[0][1]))
            sym_map: dict[str, Decimal] = {}
            for ts_str, px in sorted_bars:
                ts_set.add(ts_str)
                sym_map[ts_str] = Decimal(str(px))
            price_lookup[sym] = sym_map

        if ts_set:
            all_ts = sorted(ts_set)
            today_iso = today.isoformat()
            if range_key == "1D":
                if max(ts[:10] for ts in all_ts) != today_iso:
                    all_ts = []
                else:
                    all_ts = [ts for ts in all_ts if ts[:10] == today_iso]

        if ts_set and all_ts:
            last_px: dict[str, Decimal] = {}
            for sym in symbols:
                if sym in first_price:
                    last_px[sym] = first_price[sym]

            points: list[dict] = []
            for ts_str in all_ts:
                for sym, sym_map in price_lookup.items():
                    if ts_str in sym_map:
                        last_px[sym] = sym_map[ts_str]
                live_mv = 0
                for h, sec, split_bps in live_holdings:
                    px = last_px.get(sec.symbol)
                    if px is not None and px > 0:
                        mv = compute_market_value_minor(h.quantity_decimal, px)
                        live_mv += attribute_minor(mv, split_bps)
                    else:
                        live_mv += attribute_minor(int(h.market_value_minor or 0), split_bps)
                assets_m = base_assets + live_mv
                points.append(
                    {
                        "date": ts_str,
                        "assets_minor": assets_m,
                        "liabilities_minor": guarded_today_liab,
                        "net_worth_minor": assets_m - guarded_today_liab,
                        "has_stale_accounts": has_stale,
                    }
                )

            if range_key == "1W" and points:
                last_bar_dt = datetime.fromisoformat(points[-1]["date"][:19])
                if last_bar_dt.date() < today:
                    end_dt = datetime(today.year, today.month, today.day, max(datetime.now().hour, 16), 0, 0)
                    total_secs = max(1, int((end_dt - last_bar_dt).total_seconds()))
                    start_a = int(points[-1]["assets_minor"])
                    start_l = int(points[-1]["liabilities_minor"])
                    daily_by_dt = {date.fromisoformat(p["date"][:10]): p for p in daily_points}
                    cur_dt = last_bar_dt + timedelta(hours=4)
                    while cur_dt <= end_dt:
                        dp = daily_by_dt.get(cur_dt.date())
                        if dp is not None and cur_dt.date() != today:
                            a_m = int(dp["assets_minor"])
                            l_m = int(dp["liabilities_minor"])
                        else:
                            frac = Decimal(min(total_secs, int((cur_dt - last_bar_dt).total_seconds()))) / Decimal(total_secs)
                            a_m = int((Decimal(start_a) + (Decimal(guarded_today_assets) - Decimal(start_a)) * frac).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                            l_m = int((Decimal(start_l) + (Decimal(guarded_today_liab) - Decimal(start_l)) * frac).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                        points.append(
                            {
                                "date": cur_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                                "assets_minor": a_m,
                                "liabilities_minor": l_m,
                                "net_worth_minor": a_m - l_m,
                                "has_stale_accounts": has_stale,
                            }
                        )
                        cur_dt += timedelta(hours=4)
                    if points[-1]["date"][:10] != today_iso:
                        points.append(
                            {
                                "date": end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                                "assets_minor": guarded_today_assets,
                                "liabilities_minor": guarded_today_liab,
                                "net_worth_minor": guarded_today_nw,
                                "has_stale_accounts": has_stale,
                            }
                        )

            if range_key == "1D" and points and realtime_day_change_minor != 0:
                prev_close_assets = guarded_today_assets - realtime_day_change_minor
                prev_close_liab = guarded_today_liab
                prev_close_nw = guarded_today_nw - realtime_day_change_minor
                if points[0]["date"][11:19] >= "09:30:00":
                    points.insert(
                        0,
                        {
                            "date": f"{today.isoformat()}T09:25:00",
                            "assets_minor": prev_close_assets,
                            "liabilities_minor": prev_close_liab,
                            "net_worth_minor": prev_close_nw,
                            "has_stale_accounts": has_stale,
                        },
                    )
                else:
                    points[0]["assets_minor"] = prev_close_assets
                    points[0]["liabilities_minor"] = prev_close_liab
                    points[0]["net_worth_minor"] = prev_close_nw

            # Anchor final point to exact guarded_today_nw for cross-surface parity
            points[-1]["assets_minor"] = guarded_today_assets
            points[-1]["liabilities_minor"] = guarded_today_liab
            points[-1]["net_worth_minor"] = guarded_today_nw
            return points

    # Offline / non-equity fallback grid
    if range_key == "1D":
        if live_priced_count > 0 or realtime_day_change_minor != 0:
            start_assets = guarded_today_assets - realtime_day_change_minor
            start_liab = guarded_today_liab
        else:
            start_assets = int(daily_points[0]["assets_minor"]) if daily_points else guarded_today_assets
            start_liab = int(daily_points[0]["liabilities_minor"]) if daily_points else guarded_today_liab
        # 79 points from 09:30 to 16:00 every 5 minutes
        out_1d: list[dict] = []
        base_dt = datetime(today.year, today.month, today.day, 9, 30, 0)
        for i in range(79):
            dt_pt = base_dt + timedelta(minutes=5 * i)
            if i == 78:
                a_m, l_m = guarded_today_assets, guarded_today_liab
            else:
                frac = Decimal(i) / Decimal(78)
                a_m = int((Decimal(start_assets) + (Decimal(guarded_today_assets) - Decimal(start_assets)) * frac).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                l_m = int((Decimal(start_liab) + (Decimal(guarded_today_liab) - Decimal(start_liab)) * frac).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            out_1d.append(
                {
                    "date": dt_pt.strftime("%Y-%m-%dT%H:%M:%S"),
                    "assets_minor": a_m,
                    "liabilities_minor": l_m,
                    "net_worth_minor": a_m - l_m,
                    "has_stale_accounts": has_stale,
                }
            )
        return out_1d

    # 1W fallback: 85 points every 2 hours over 7 days
    daily_by_dt = {date.fromisoformat(p["date"][:10]): p for p in daily_points}
    sorted_dts = sorted(daily_by_dt.keys())
    out_1w: list[dict] = []
    start_dt = datetime(today.year, today.month, today.day, 0, 0, 0) - timedelta(days=7)
    for i in range(85):
        dt_pt = start_dt + timedelta(hours=2 * i)
        if i == 84:
            a_m, l_m = guarded_today_assets, guarded_today_liab
        else:
            pt_d = dt_pt.date()
            base_p = daily_by_dt.get(pt_d) or (daily_by_dt[sorted_dts[0]] if sorted_dts else None)
            next_p = daily_by_dt.get(pt_d + timedelta(days=1)) or base_p
            if base_p is None:
                a_m, l_m = guarded_today_assets, guarded_today_liab
            else:
                frac = Decimal(dt_pt.hour * 60 + dt_pt.minute) / Decimal(1440)
                a0, a1 = int(base_p["assets_minor"]), int(next_p["assets_minor"])
                l0, l1 = int(base_p["liabilities_minor"]), int(next_p["liabilities_minor"])
                a_m = int((Decimal(a0) + (Decimal(a1) - Decimal(a0)) * frac).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                l_m = int((Decimal(l0) + (Decimal(l1) - Decimal(l0)) * frac).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        out_1w.append(
            {
                "date": dt_pt.strftime("%Y-%m-%dT%H:%M:%S"),
                "assets_minor": a_m,
                "liabilities_minor": l_m,
                "net_worth_minor": a_m - l_m,
                "has_stale_accounts": has_stale,
            }
        )
    return out_1w


_RANGE_MAX_POINTS: dict[str, int] = {
    "1D": 120,
    "1W": 140,
    "1M": 120,
    "3M": 100,
    "6M": 110,
    "YTD": 110,
    "1Y": 120,
    "3Y": 130,
    "5Y": 130,
    "ALL": 130,
}

_HISTORY_CACHE_TTL_SECONDS = 30.0
_HISTORY_CACHE_LOCK = threading.Lock()
_HISTORY_CACHE: dict[tuple[Any, ...], tuple[float, dict]] = {}


def invalidate_net_worth_history_cache(household_id: str | None = None) -> None:
    """Invalidate cached compute_net_worth_history entries for a household (or all households)."""
    with _HISTORY_CACHE_LOCK:
        if household_id is None:
            _HISTORY_CACHE.clear()
        else:
            for k in [key for key in _HISTORY_CACHE if len(key) > 1 and key[1] == household_id]:
                _HISTORY_CACHE.pop(k, None)


def _intelligent_sample_points(points: list[dict], max_points: int) -> list[dict]:
    """Downsample points using Largest-Triangle-Three-Buckets (LTTB) on net_worth_minor, preserving endpoints."""
    n = len(points)
    if n <= max_points or max_points < 3:
        return points

    sampled: list[dict] = [points[0]]
    bucket_size = (n - 2) / (max_points - 2)
    a_idx = 0

    for i in range(max_points - 2):
        range_start = int(i * bucket_size) + 1
        range_end = min(int((i + 1) * bucket_size) + 1, n - 1)
        if range_start >= range_end:
            range_start = min(range_end - 1, n - 2)

        next_start = int((i + 1) * bucket_size) + 1
        next_end = min(int((i + 2) * bucket_size) + 1, n)
        if next_start >= next_end:
            avg_x = float(n - 1)
            avg_y = float(points[-1]["net_worth_minor"])
        else:
            cnt = next_end - next_start
            avg_x = sum(range(next_start, next_end)) / cnt
            avg_y = sum(float(points[k]["net_worth_minor"]) for k in range(next_start, next_end)) / cnt

        a_x = float(a_idx)
        a_y = float(points[a_idx]["net_worth_minor"])
        best_area = -1.0
        best_idx = range_start
        for j in range(range_start, range_end):
            j_y = float(points[j]["net_worth_minor"])
            area = abs((a_x - avg_x) * (j_y - a_y) - (a_x - float(j)) * (avg_y - a_y))
            if area > best_area:
                best_area = area
                best_idx = j

        sampled.append(points[best_idx])
        a_idx = best_idx

    sampled.append(points[-1])
    return sampled


def compute_net_worth_timeseries(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    range_key: str,
    *,
    intraday_fetcher: Any | None = None,
) -> dict:
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    today = date.today()

    custom_snaps = list(
        db.scalars(
            select(HouseholdWealthSnapshot)
            .where(HouseholdWealthSnapshot.household_id == ctx.household_id)
            .order_by(HouseholdWealthSnapshot.snapshot_date.asc())
        )
    )

    if not accounts and not custom_snaps:
        return {"scope": scope, "range": range_key, "points": []}

    acc_ids = [a.id for a in accounts]
    snaps = (
        list(
            db.scalars(
                select(BalanceSnapshot)
                .where(BalanceSnapshot.account_id.in_(acc_ids))
                .order_by(BalanceSnapshot.snapshot_date.asc())
            )
        )
        if acc_ids
        else []
    )
    stmts = (
        list(
            db.scalars(
                select(PortfolioStatement)
                .where(PortfolioStatement.account_id.in_(acc_ids))
                .order_by(PortfolioStatement.period_end.asc())
            )
        )
        if acc_ids
        else []
    )
    inv_tokens = _build_inv_tokens(accounts)
    raw_txs = (
        list(
            db.scalars(
                select(Transaction)
                .where(
                    and_(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_internal_transfer.is_(False),
                        Transaction.is_excluded_from_cashflow.is_(False),
                        Transaction.is_quarantined.is_(False),
                        Transaction.posted_date <= today,
                    )
                )
                .order_by(Transaction.posted_date.asc())
            )
        )
        if acc_ids
        else []
    )
    txs = [tx for tx in raw_txs if not _is_non_nw_transfer_tx(tx, inv_tokens)]

    extra_dates: set[date] = {s.snapshot_date for s in snaps}
    extra_dates.update(st.period_end for st in stmts)
    extra_dates.update(cs.snapshot_date for cs in custom_snaps)
    extra_dates.update(tx.posted_date for tx in txs)

    floor_dt: date | None = None
    if not txs and custom_snaps and not [s for s in snaps if s.snapshot_date < today]:
        floor_dt = min(cs.snapshot_date for cs in custom_snaps)

    start_date, range_days, all_dates = _build_range_dates(range_key, today, extra_dates, floor_date=floor_dt)
    custom_by_date = {cs.snapshot_date: cs for cs in custom_snaps if cs.snapshot_date >= start_date}

    if not accounts:
        points = [
            {
                "date": cs.snapshot_date.isoformat(),
                "assets_minor": cs.assets_minor,
                "liabilities_minor": cs.liabilities_minor,
                "net_worth_minor": cs.net_worth_minor,
                "has_stale_accounts": False,
            }
            for cs in custom_snaps
            if cs.snapshot_date >= start_date
        ]
        return {"scope": scope, "range": range_key, "points": points}

    # Forward-fill / reverse-reconstruct per account using unified sanitized snapshots
    raw_snaps_by_acc: dict[str, list[BalanceSnapshot]] = defaultdict(list)
    for s in snaps:
        raw_snaps_by_acc[s.account_id].append(s)
    raw_stmts_by_acc: dict[str, list[PortfolioStatement]] = defaultdict(list)
    for st in stmts:
        raw_stmts_by_acc[st.account_id].append(st)

    holdings_sums = _holdings_sum_by_account(db, acc_ids)
    guarded_bal_by_acc, _ts_anomalies = _guarded_today_account_balances(db, accounts, holdings_sums)

    snaps_by_acc: dict[str, list[tuple[date, int]]] = {}
    for acc in accounts:
        accepted, _excl = _build_sanitized_account_snapshots(
            acc,
            raw_snaps_by_acc.get(acc.id, []),
            raw_stmts_by_acc.get(acc.id, []),
            today,
            anchor_today_val=guarded_bal_by_acc.get(acc.id, acc.current_balance_minor),
        )
        snaps_by_acc[acc.id] = [(d, v) for d, v, _src in accepted]

    txs_by_acc: dict[str, list[Transaction]] = defaultdict(list)
    for tx in txs:
        txs_by_acc[tx.account_id].append(tx)

    points = []
    for d in all_dates:
        if d in custom_by_date and d != today:
            cs = custom_by_date[d]
            points.append(
                {
                    "date": d.isoformat(),
                    "assets_minor": cs.assets_minor,
                    "liabilities_minor": cs.liabilities_minor,
                    "net_worth_minor": cs.net_worth_minor,
                    "has_stale_accounts": False,
                }
            )
            continue

        assets_minor = 0
        liabilities_minor = 0
        has_stale = False
        for acc in accounts:
            if is_account_stale(acc):
                has_stale = True
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            eff_acc_today = guarded_bal_by_acc.get(acc.id, acc.current_balance_minor)
            if d == today:
                raw_bal = eff_acc_today
            else:
                raw_bal = _reconstruct_account_balance(
                    acc,
                    d,
                    today,
                    snaps_by_acc.get(acc.id, []),
                    txs_by_acc.get(acc.id, []),
                    start_date,
                    range_days,
                    today_balance_override=eff_acc_today,
                )
            val = attribute_minor(raw_bal, split_bps)
            if acc.is_liability:
                liabilities_minor += abs(val)
            else:
                assets_minor += val
        points.append(
            {
                "date": d.isoformat(),
                "assets_minor": assets_minor,
                "liabilities_minor": liabilities_minor,
                "net_worth_minor": assets_minor - liabilities_minor,
                "has_stale_accounts": has_stale,
            }
        )

    if range_key in ("3Y", "5Y", "ALL") and not txs and any(p["assets_minor"] != 0 or p["liabilities_minor"] != 0 for p in points):
        while len(points) > 1 and points[0]["assets_minor"] == 0 and points[0]["liabilities_minor"] == 0:
            points.pop(0)

    if range_key in ("1D", "1W"):
        points = _build_intraday_points(
            db,
            ctx,
            scope,
            range_key,
            today,
            accounts,
            guarded_bal_by_acc,
            points,
            intraday_fetcher=intraday_fetcher,
        )
    else:
        points = _smooth_series_single_day_glitches(points, today.isoformat())
        if range_key == "1M" and 2 <= len(points) < 60:
            densified: list[dict] = []
            for idx, pt in enumerate(points):
                densified.append(pt)
                if idx + 1 < len(points):
                    nxt = points[idx + 1]
                    d_cur = date.fromisoformat(pt["date"][:10])
                    d_nxt = date.fromisoformat(nxt["date"][:10])
                    if (d_nxt - d_cur).days == 1:
                        a_mid = (int(pt["assets_minor"]) + int(nxt["assets_minor"])) // 2
                        l_mid = (int(pt["liabilities_minor"]) + int(nxt["liabilities_minor"])) // 2
                        densified.append(
                            {
                                "date": f"{d_cur.isoformat()}T12:00:00",
                                "assets_minor": a_mid,
                                "liabilities_minor": l_mid,
                                "net_worth_minor": a_mid - l_mid,
                                "has_stale_accounts": bool(pt.get("has_stale_accounts") or nxt.get("has_stale_accounts")),
                            }
                        )
            points = densified

    max_pts = _RANGE_MAX_POINTS.get(range_key)
    if max_pts is not None:
        points = _intelligent_sample_points(points, max_pts)
    return {"scope": scope, "range": range_key, "points": points}

def compute_net_worth_history(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    range_key: str,
    *,
    include_projection: bool = False,
    projection_years: int = 5,
    intraday_fetcher: Any | None = None,
) -> dict:
    """Compute Net Worth history with normalized wealth-start-date interpolation, growth %, CAGR, and optional forward forecast."""
    cache_key: tuple[Any, ...] | None = None
    if intraday_fetcher is None:
        from sqlalchemy import func as sa_func

        acc_stamp = db.execute(
            select(sa_func.count(Account.id), sa_func.coalesce(sa_func.sum(Account.current_balance_minor), 0)).where(
                Account.household_id == ctx.household_id
            )
        ).one()
        snap_stamp = db.execute(
            select(sa_func.count(BalanceSnapshot.id), sa_func.coalesce(sa_func.sum(BalanceSnapshot.balance_minor), 0))
            .join(Account, BalanceSnapshot.account_id == Account.id)
            .where(Account.household_id == ctx.household_id)
        ).one()
        ws_stamp = db.execute(
            select(sa_func.count(HouseholdWealthSnapshot.id), sa_func.coalesce(sa_func.sum(HouseholdWealthSnapshot.net_worth_minor), 0)).where(
                HouseholdWealthSnapshot.household_id == ctx.household_id
            )
        ).one()
        tx_stamp = db.execute(
            select(sa_func.count(Transaction.id)).where(Transaction.household_id == ctx.household_id)
        ).scalar_one()
        ps_stamp = db.execute(
            select(ProjectionSettings.wealth_start_date, ProjectionSettings.starting_net_worth_minor).where(
                ProjectionSettings.household_id == ctx.household_id
            )
        ).first()
        cache_key = (
            id(db.get_bind()),
            ctx.household_id,
            ctx.user_id,
            scope,
            range_key,
            bool(include_projection),
            int(projection_years),
            tuple(acc_stamp),
            tuple(snap_stamp),
            tuple(ws_stamp),
            int(tx_stamp or 0),
            tuple(ps_stamp) if ps_stamp is not None else None,
        )
        now_mono = time.monotonic()
        with _HISTORY_CACHE_LOCK:
            cached = _HISTORY_CACHE.get(cache_key)
            if cached is not None and (now_mono - cached[0]) < _HISTORY_CACHE_TTL_SECONDS:
                return copy.deepcopy(cached[1])
    ps = db.scalar(select(ProjectionSettings).where(ProjectionSettings.household_id == ctx.household_id))
    wealth_start_date: str | None = ps.wealth_start_date if ps else None
    starting_nw_minor: int = int(ps.starting_net_worth_minor or 0) if ps else 0
    wealth_start_dt: date | None = None
    if wealth_start_date:
        try:
            parsed_ws = date.fromisoformat(wealth_start_date)
            if parsed_ws < date.today():
                wealth_start_dt = parsed_ws
        except ValueError:
            wealth_start_dt = None

    today = date.today()
    summary = compute_net_worth_summary(db, ctx, scope)

    if wealth_start_dt is not None and range_key not in ("1D", "1W"):
        accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
        acc_ids = [a.id for a in accounts]
        snaps = (
            list(
                db.scalars(
                    select(BalanceSnapshot)
                    .where(BalanceSnapshot.account_id.in_(acc_ids))
                    .order_by(BalanceSnapshot.snapshot_date.asc())
                )
            )
            if acc_ids
            else []
        )
        stmts = (
            list(
                db.scalars(
                    select(PortfolioStatement)
                    .where(PortfolioStatement.account_id.in_(acc_ids))
                    .order_by(PortfolioStatement.period_end.asc())
                )
            )
            if acc_ids
            else []
        )
        custom_snaps = list(
            db.scalars(
                select(HouseholdWealthSnapshot)
                .where(HouseholdWealthSnapshot.household_id == ctx.household_id)
                .order_by(HouseholdWealthSnapshot.snapshot_date.asc())
            )
        )
        custom_by_date = {cs.snapshot_date: cs for cs in custom_snaps if cs.snapshot_date >= wealth_start_dt}

        raw_snaps_by_acc: dict[str, list[BalanceSnapshot]] = defaultdict(list)
        for s in snaps:
            raw_snaps_by_acc[s.account_id].append(s)
        raw_stmts_by_acc: dict[str, list[PortfolioStatement]] = defaultdict(list)
        for st in stmts:
            raw_stmts_by_acc[st.account_id].append(st)

        hist_holdings_sums = _holdings_sum_by_account(db, acc_ids)
        hist_guarded_bal, _hist_anom = _guarded_today_account_balances(db, accounts, hist_holdings_sums)

        snaps_by_acc: dict[str, list[tuple[date, int]]] = {}
        for acc in accounts:
            accepted, _excl = _build_sanitized_account_snapshots(
                acc,
                raw_snaps_by_acc.get(acc.id, []),
                raw_stmts_by_acc.get(acc.id, []),
                today,
                anchor_today_val=hist_guarded_bal.get(acc.id, acc.current_balance_minor),
            )
            snaps_by_acc[acc.id] = [(d, v) for d, v, _src in accepted]

        inv_tokens = _build_inv_tokens(accounts)
        raw_txs = (
            list(
                db.scalars(
                    select(Transaction)
                    .where(
                        and_(
                            Transaction.account_id.in_(acc_ids),
                            Transaction.status.notin_(("removed", "split_parent")),
                            Transaction.is_internal_transfer.is_(False),
                            Transaction.is_excluded_from_cashflow.is_(False),
                            Transaction.is_quarantined.is_(False),
                            Transaction.posted_date <= today,
                        )
                    )
                    .order_by(Transaction.posted_date.asc())
                )
            )
            if acc_ids
            else []
        )
        txs = [tx for tx in raw_txs if not _is_non_nw_transfer_tx(tx, inv_tokens)]
        txs_by_acc: dict[str, list[Transaction]] = defaultdict(list)
        for tx in txs:
            txs_by_acc[tx.account_id].append(tx)

        range_days = {"1D": 1, "1W": 7, "1M": 30, "3M": 90, "6M": 180, "1Y": 365, "3Y": 1095, "5Y": 1825}.get(range_key)
        if range_key == "YTD":
            range_start = max(wealth_start_dt, date(today.year, 1, 1))
        elif range_days is not None:
            range_start = max(wealth_start_dt, today - timedelta(days=range_days))
        else:
            range_start = wealth_start_dt

        # Build anchor_dates including dense grid for active range + all snapshots/custom/tx dates
        extra_ws_dates: set[date] = {wealth_start_dt, today}
        for s in snaps:
            if s.snapshot_date >= wealth_start_dt:
                extra_ws_dates.add(s.snapshot_date)
        for st in stmts:
            if st.period_end >= wealth_start_dt:
                extra_ws_dates.add(st.period_end)
        for tx in txs:
            if tx.posted_date >= wealth_start_dt:
                extra_ws_dates.add(tx.posted_date)
        extra_ws_dates.update(custom_by_date.keys())

        _, _, dense_range_dates = _build_range_dates(range_key, today, extra_ws_dates, floor_date=wealth_start_dt)
        anchor_dates: set[date] = set(dense_range_dates) | {wealth_start_dt, today}
        if range_key == "1D":
            anchor_dates.add(today - timedelta(days=1))
        cur_y, cur_m = wealth_start_dt.year, wealth_start_dt.month
        step_months = 3 if (today - wealth_start_dt).days > 1095 else 1
        while True:
            cur_m += step_months
            while cur_m > 12:
                cur_m -= 12
                cur_y += 1
            cand = date(cur_y, cur_m, 1)
            if cand >= today:
                break
            anchor_dates.add(cand)

        # Compute each account's share of starting_nw_minor based on today's signed contribution
        today_shares: dict[str, int] = {}
        total_today_signed = 0
        signed_by_acc: dict[str, int] = {}
        for acc in accounts:
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            val = attribute_minor(hist_guarded_bal.get(acc.id, acc.current_balance_minor), split_bps)
            signed_val = -abs(val) if acc.is_liability else val
            signed_by_acc[acc.id] = signed_val
            total_today_signed += signed_val

        for idx, acc in enumerate(accounts):
            if total_today_signed != 0:
                today_shares[acc.id] = int(
                    (Decimal(starting_nw_minor) * Decimal(signed_by_acc[acc.id]) / Decimal(total_today_signed)).quantize(
                        Decimal("1"), rounding=ROUND_HALF_EVEN
                    )
                )
            else:
                today_shares[acc.id] = (starting_nw_minor // len(accounts)) if idx > 0 else (
                    starting_nw_minor - (starting_nw_minor // len(accounts)) * max(0, len(accounts) - 1)
                )

        points: list[dict] = []
        for d in sorted(anchor_dates):
            if d < range_start:
                continue
            if d in custom_by_date and d != today:
                cs = custom_by_date[d]
                points.append(
                    {
                        "date": d.isoformat(),
                        "assets_minor": cs.assets_minor,
                        "liabilities_minor": cs.liabilities_minor,
                        "net_worth_minor": cs.net_worth_minor,
                        "has_stale_accounts": False,
                        "is_interpolated": False,
                        "is_projected": False,
                    }
                )
                continue

            assets_minor = 0
            liabilities_minor = 0
            has_stale = False
            any_interpolated = False
            for acc in accounts:
                if is_account_stale(acc):
                    has_stale = True
                split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
                acc_snaps = snaps_by_acc.get(acc.id, [])
                acc_txs = txs_by_acc.get(acc.id, [])
                exact = [pair for pair in acc_snaps if pair[0] == d]
                eff_acc_today = hist_guarded_bal.get(acc.id, acc.current_balance_minor)
                if d == today:
                    val = attribute_minor(eff_acc_today, split_bps)
                elif exact:
                    val = attribute_minor(exact[-1][1], split_bps)
                elif (
                    acc.account_class not in ("investment", "retirement")
                    and not acc.is_liability
                    and acc_txs
                    and d >= (acc_txs[0].posted_date - timedelta(days=1))
                ):
                    raw_bal = _reconstruct_account_balance(
                        acc, d, today, acc_snaps, acc_txs, range_start, range_days, today_balance_override=eff_acc_today
                    )
                    val = attribute_minor(raw_bal, split_bps)
                elif acc_snaps and d >= acc_snaps[0][0]:
                    raw_bal = _reconstruct_account_balance(
                        acc, d, today, acc_snaps, acc_txs, range_start, range_days, today_balance_override=eff_acc_today
                    )
                    val = attribute_minor(raw_bal, split_bps)
                else:
                    earliest_dt, earliest_raw = acc_snaps[0] if acc_snaps else (today, eff_acc_today)
                    earliest_val = attribute_minor(earliest_raw, split_bps)
                    earliest_signed = -abs(earliest_val) if acc.is_liability else earliest_val
                    start_signed = today_shares.get(acc.id, 0)
                    denom_days = max(1, (earliest_dt - wealth_start_dt).days)
                    t_frac = Decimal(max(0, (d - wealth_start_dt).days)) / Decimal(denom_days)
                    interp_signed = int(
                        (Decimal(start_signed) + (Decimal(earliest_signed) - Decimal(start_signed)) * t_frac).quantize(
                            Decimal("1"), rounding=ROUND_HALF_EVEN
                        )
                    )
                    any_interpolated = True
                    if interp_signed < 0:
                        liabilities_minor += abs(interp_signed)
                    else:
                        assets_minor += interp_signed
                    continue

                if acc.is_liability:
                    liabilities_minor += abs(val)
                else:
                    assets_minor += val

            if not accounts and d == wealth_start_dt:
                if starting_nw_minor < 0:
                    liabilities_minor = abs(starting_nw_minor)
                else:
                    assets_minor = starting_nw_minor
                any_interpolated = True

            points.append(
                {
                    "date": d.isoformat(),
                    "assets_minor": assets_minor,
                    "liabilities_minor": liabilities_minor,
                    "net_worth_minor": assets_minor - liabilities_minor,
                    "has_stale_accounts": has_stale,
                    "is_interpolated": any_interpolated and d != today,
                    "is_projected": False,
                }
            )
    else:
        ts = compute_net_worth_timeseries(db, ctx, scope, range_key, intraday_fetcher=intraday_fetcher)
        points = [
            {**pt, "is_interpolated": False, "is_projected": False}
            for pt in ts["points"]
        ]

    if range_key not in ("1D", "1W"):
        points = _smooth_series_single_day_glitches(points, today.isoformat())
        if wealth_start_dt is not None:
            max_pts = _RANGE_MAX_POINTS.get(range_key)
            if max_pts is not None:
                points = _intelligent_sample_points(points, max_pts)
    current_nw = points[-1]["net_worth_minor"] if points else summary["net_worth_minor"]
    first_nonzero_pt = next((pt for pt in points if pt["net_worth_minor"] != 0), None)
    period_start_nw = (
        first_nonzero_pt["net_worth_minor"]
        if first_nonzero_pt is not None
        else (points[0]["net_worth_minor"] if points else current_nw)
    )
    period_change = current_nw - period_start_nw
    period_change_bps: int | None = None
    if period_start_nw != 0:
        period_change_bps = int(
            (Decimal(period_change) * Decimal("10000") / Decimal(abs(period_start_nw))).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )

    # Normalized growth_pct_bps on every historical point
    growth_base = starting_nw_minor if (wealth_start_dt is not None and starting_nw_minor != 0) else (
        first_nonzero_pt["net_worth_minor"] if first_nonzero_pt is not None else None
    )
    for pt in points:
        if growth_base:
            pt["growth_pct_bps"] = int(
                (Decimal(pt["net_worth_minor"] - growth_base) * Decimal("10000") / Decimal(abs(growth_base))).quantize(
                    Decimal("1"), rounding=ROUND_HALF_EVEN
                )
            )
        else:
            pt["growth_pct_bps"] = None

    cagr_bps: int | None = None
    cagr_start_pt = first_nonzero_pt or (points[0] if points else None)
    if len(points) >= 2 and cagr_start_pt is not None:
        d0 = date.fromisoformat(cagr_start_pt["date"][:10])
        d1 = date.fromisoformat(points[-1]["date"][:10])
        span_days = (d1 - d0).days
        if span_days >= 30 and period_start_nw > 0 and current_nw > 0:
            years = float(Decimal(span_days) / Decimal("365.25"))
            cagr = (float(current_nw) / float(period_start_nw)) ** (1.0 / years) - 1.0
            cagr_bps = int((Decimal(str(cagr)) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

    since_start_cagr_bps: int | None = None
    if wealth_start_dt is not None and starting_nw_minor > 0 and current_nw > 0:
        ws_days = (today - wealth_start_dt).days
        if ws_days >= 30:
            ws_years = float(Decimal(ws_days) / Decimal("365.25"))
            ws_cagr = (float(current_nw) / float(starting_nw_minor)) ** (1.0 / ws_years) - 1.0
            since_start_cagr_bps = int(
                (Decimal(str(ws_cagr)) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )

    projected_points: list[dict] = []
    if include_projection:
        from app.services.projection_service import simulate_forecast

        fc = simulate_forecast(db, ctx, scope, override_horizon_years=projection_years)
        for fpt in fc.get("points", []):
            if int(fpt["year"]) <= today.year:
                continue
            proj_nw = int(fpt["nominal_net_worth_minor"])
            proj_gbps: int | None = None
            if growth_base:
                proj_gbps = int(
                    (Decimal(proj_nw - growth_base) * Decimal("10000") / Decimal(abs(growth_base))).quantize(
                        Decimal("1"), rounding=ROUND_HALF_EVEN
                    )
                )
            projected_points.append(
                {
                    "date": f"{fpt['year']}-12-31",
                    "assets_minor": max(0, proj_nw),
                    "liabilities_minor": max(0, -proj_nw),
                    "net_worth_minor": proj_nw,
                    "has_stale_accounts": False,
                    "is_interpolated": False,
                    "is_projected": True,
                    "growth_pct_bps": proj_gbps,
                }
            )

    year_end_nw: dict[int, int] = {}
    for pt in points:
        yr = int(pt["date"][:4])
        year_end_nw[yr] = int(pt["net_worth_minor"])

    yoy_growth: list[dict] = []
    prev_yr_nw: int | None = None
    for yr in sorted(year_end_nw.keys()):
        end_nw = year_end_nw[yr]
        if prev_yr_nw is None:
            yoy_growth.append(
                {
                    "year": yr,
                    "ending_net_worth_minor": end_nw,
                    "yoy_change_minor": 0,
                    "yoy_change_bps": None,
                }
            )
        else:
            delta = end_nw - prev_yr_nw
            bps = (
                int((Decimal(delta) * Decimal("10000") / Decimal(abs(prev_yr_nw))).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                if prev_yr_nw != 0
                else None
            )
            yoy_growth.append(
                {
                    "year": yr,
                    "ending_net_worth_minor": end_nw,
                    "yoy_change_minor": delta,
                    "yoy_change_bps": bps,
                }
            )
        prev_yr_nw = end_nw

    custom_rows = list(
        db.scalars(
            select(HouseholdWealthSnapshot)
            .where(HouseholdWealthSnapshot.household_id == ctx.household_id)
            .order_by(HouseholdWealthSnapshot.snapshot_date.desc())
        )
    )
    custom_snapshots = [
        {
            "id": row.id,
            "snapshot_date": row.snapshot_date.isoformat(),
            "assets_minor": row.assets_minor,
            "liabilities_minor": row.liabilities_minor,
            "net_worth_minor": row.net_worth_minor,
            "note": row.note,
        }
        for row in custom_rows
    ]

    attr_accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    attr_acc_map = {a.id: a for a in attr_accounts}
    attr_acc_ids = list(attr_acc_map.keys())
    attr_start = date.fromisoformat(points[0]["date"][:10]) if points else (today - timedelta(days=30))
    net_inflows_minor = 0
    plaid_snapshot_days = 0
    if attr_acc_ids:
        attr_inv_ids = {
            a.id
            for a in attr_accounts
            if not a.is_liability and (a.account_class in ("investment", "retirement") or _classify_portfolio_account_type(a) in ("hsa", "education"))
        }
        attr_inv_tokens = _build_inv_tokens(attr_accounts)
        attr_cats = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}
        attr_txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(attr_acc_ids),
                        Transaction.posted_date >= attr_start,
                        Transaction.posted_date <= today,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                        Transaction.is_internal_transfer.is_(False),
                        Transaction.is_excluded_from_cashflow.is_(False),
                    )
                )
            )
        )
        for tx in attr_txs:
            acc = attr_acc_map[tx.account_id]
            if _is_non_nw_transfer_tx(tx, attr_inv_tokens):
                continue
            if acc.id in attr_inv_ids and _is_equity_trade_text(
                f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}"
            ):
                continue
            cat = attr_cats.get(tx.category_id) if tx.category_id else None
            if tx.amount_minor > 0 and _is_own_account_inflow_transfer(tx, acc, attr_accounts, cat):
                continue
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            net_inflows_minor += attribute_minor(tx.amount_minor, split_bps)

        plaid_dates = {
            s.snapshot_date
            for s in db.scalars(
                select(BalanceSnapshot).where(
                    and_(
                        BalanceSnapshot.account_id.in_(attr_acc_ids),
                        BalanceSnapshot.snapshot_date >= attr_start,
                        BalanceSnapshot.snapshot_date <= today,
                        BalanceSnapshot.source.in_(("plaid", "sync", "manual")),
                    )
                )
            )
        }
        plaid_snapshot_days = len(plaid_dates)

    organic_growth_minor = period_change - net_inflows_minor

    result = {
        "scope": scope,
        "range": range_key,
        "current_net_worth_minor": current_nw,
        "period_start_net_worth_minor": period_start_nw,
        "period_change_minor": period_change,
        "period_change_bps": period_change_bps,
        "net_inflows_minor": net_inflows_minor,
        "organic_growth_minor": organic_growth_minor,
        "plaid_snapshot_days": plaid_snapshot_days,
        "cagr_bps": cagr_bps,
        "since_start_cagr_bps": since_start_cagr_bps,
        "wealth_start_date": wealth_start_date,
        "starting_net_worth_minor": starting_nw_minor,
        "yoy_growth": yoy_growth,
        "custom_snapshots": custom_snapshots,
        "points": points,
        "projected_points": projected_points,
    }
    if cache_key is not None:
        with _HISTORY_CACHE_LOCK:
            _HISTORY_CACHE[cache_key] = (time.monotonic(), copy.deepcopy(result))
    return result

def compute_net_worth_date_breakdown(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    target_date: date,
    *,
    target_timestamp: str | None = None,
    intraday_fetcher: Any | None = None,
) -> dict:
    """Explain exact Net Worth on `target_date` (or intraday `target_timestamp`) per account."""
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    today = date.today()
    ts_dt = datetime.fromisoformat(target_timestamp) if target_timestamp else None

    custom_snap = db.scalar(
        select(HouseholdWealthSnapshot).where(
            and_(
                HouseholdWealthSnapshot.household_id == ctx.household_id,
                HouseholdWealthSnapshot.snapshot_date == target_date,
            )
        )
    )
    custom_snap_dto = (
        {
            "id": custom_snap.id,
            "assets_minor": custom_snap.assets_minor,
            "liabilities_minor": custom_snap.liabilities_minor,
            "net_worth_minor": custom_snap.net_worth_minor,
            "note": custom_snap.note,
        }
        if custom_snap is not None
        else None
    )

    ps = db.scalar(select(ProjectionSettings).where(ProjectionSettings.household_id == ctx.household_id))
    wealth_start_dt: date | None = None
    starting_nw_minor = int(ps.starting_net_worth_minor or 0) if ps else 0
    if ps and ps.wealth_start_date:
        try:
            parsed_ws = date.fromisoformat(ps.wealth_start_date)
            if parsed_ws < today:
                wealth_start_dt = parsed_ws
        except ValueError:
            wealth_start_dt = None

    acc_ids = [a.id for a in accounts]
    snaps = (
        list(
            db.scalars(
                select(BalanceSnapshot)
                .where(BalanceSnapshot.account_id.in_(acc_ids))
                .order_by(BalanceSnapshot.snapshot_date.asc())
            )
        )
        if acc_ids
        else []
    )
    stmts = (
        list(
            db.scalars(
                select(PortfolioStatement)
                .where(PortfolioStatement.account_id.in_(acc_ids))
                .order_by(PortfolioStatement.period_end.asc())
            )
        )
        if acc_ids
        else []
    )
    inv_tokens = _build_inv_tokens(accounts)
    raw_txs = (
        list(
            db.scalars(
                select(Transaction)
                .where(
                    and_(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_internal_transfer.is_(False),
                        Transaction.is_excluded_from_cashflow.is_(False),
                        Transaction.is_quarantined.is_(False),
                        Transaction.posted_date <= today,
                    )
                )
                .order_by(Transaction.posted_date.asc())
            )
        )
        if acc_ids
        else []
    )
    txs = [tx for tx in raw_txs if not _is_non_nw_transfer_tx(tx, inv_tokens)]

    snaps_by_acc: dict[str, list[BalanceSnapshot]] = defaultdict(list)
    for s in snaps:
        snaps_by_acc[s.account_id].append(s)
    stmts_by_acc: dict[str, list[PortfolioStatement]] = defaultdict(list)
    for st in stmts:
        stmts_by_acc[st.account_id].append(st)
    txs_by_acc: dict[str, list[Transaction]] = defaultdict(list)
    for tx in txs:
        txs_by_acc[tx.account_id].append(tx)

    bd_holdings_sums = _holdings_sum_by_account(db, acc_ids)
    bd_guarded_bal, _bd_anom = _guarded_today_account_balances(db, accounts, bd_holdings_sums)

    intraday_holdings_by_acc: dict[str, list[tuple[Holding, Security]]] = defaultdict(list)
    intraday_bars_by_sym: dict[str, list[tuple[str, Decimal]]] = {}
    latest_px_le: dict[str, Decimal] = {}
    latest_global_bar_ts: str | None = None
    rt_acc_day_change: dict[str, int] = {}
    rt_acc_pricing_mode: dict[str, str] = {}
    if target_timestamp is not None and target_date == today:
        rt_bd = compute_realtime_net_worth(db, ctx, scope)
        rt_acc_day_change = {
            a["account_id"]: int(a.get("day_change_minor") or 0) for a in rt_bd.get("accounts", [])
        }
        rt_acc_pricing_mode = {
            a["account_id"]: str(a.get("pricing_mode") or "") for a in rt_bd.get("accounts", [])
        }
    if target_timestamp is not None and acc_ids:
        h_rows = db.execute(
            select(Holding, Security)
            .join(Security, Holding.security_id == Security.id)
            .where(and_(Holding.account_id.in_(acc_ids), Security.symbol != "CASH/FUND"))
        ).all()
        bd_acc_map = {a.id: a for a in accounts}
        syms_set: set[str] = set()
        for h, sec in h_rows:
            bd_acc = bd_acc_map.get(h.account_id)
            if bd_acc is not None and _is_misplaced_my529_holding(bd_acc, sec.symbol, sec.name):
                continue
            if int(h.market_value_minor or 0) > 0:
                intraday_holdings_by_acc[h.account_id].append((h, sec))
                syms_set.add(sec.symbol)
        if syms_set:
            if intraday_fetcher is None:
                from app.services.market_data import default_intraday_fetcher

                fetcher = default_intraday_fetcher
            else:
                fetcher = intraday_fetcher
            rk = "1D" if target_date == today else "1W"
            try:
                intraday_bars_by_sym = fetcher(sorted(syms_set), rk) or {}
            except Exception:
                intraday_bars_by_sym = {}
            for sym, bars in intraday_bars_by_sym.items():
                sorted_bars = sorted(bars, key=lambda b: b[0])
                if sorted_bars:
                    last_b_ts = sorted_bars[-1][0]
                    if latest_global_bar_ts is None or last_b_ts > latest_global_bar_ts:
                        latest_global_bar_ts = last_b_ts
                le_bars = [b for b in sorted_bars if b[0] <= target_timestamp]
                if le_bars:
                    latest_px_le[sym] = Decimal(str(le_bars[-1][1]))
            if rk == "1D" and latest_global_bar_ts is not None and latest_global_bar_ts[:10] != today.isoformat():
                latest_px_le.clear()
                latest_global_bar_ts = None

    # Compute today_shares when wealth_start_dt is set
    today_shares: dict[str, int] = {}
    if wealth_start_dt is not None and accounts:
        signed_by_acc: dict[str, int] = {}
        total_today_signed = 0
        for acc in accounts:
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            v = attribute_minor(bd_guarded_bal.get(acc.id, acc.current_balance_minor), split_bps)
            sv = -abs(v) if acc.is_liability else v
            signed_by_acc[acc.id] = sv
            total_today_signed += sv
        for idx, acc in enumerate(accounts):
            if total_today_signed != 0:
                today_shares[acc.id] = int(
                    (Decimal(starting_nw_minor) * Decimal(signed_by_acc[acc.id]) / Decimal(total_today_signed)).quantize(
                        Decimal("1"), rounding=ROUND_HALF_EVEN
                    )
                )
            else:
                today_shares[acc.id] = (starting_nw_minor // len(accounts)) if idx > 0 else (
                    starting_nw_minor - (starting_nw_minor // len(accounts)) * max(0, len(accounts) - 1)
                )

    assets_minor = 0
    liabilities_minor = 0
    today_nw_minor = 0
    account_rows: list[dict] = []
    excluded_anomalies: list[dict] = []

    for acc in accounts:
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
        eff_acc_today = bd_guarded_bal.get(acc.id, acc.current_balance_minor)
        today_val = attribute_minor(eff_acc_today, split_bps)
        today_signed = -abs(today_val) if acc.is_liability else today_val
        today_nw_minor += today_signed

        acc_snaps = snaps_by_acc.get(acc.id, [])
        acc_stmts = stmts_by_acc.get(acc.id, [])
        acc_txs = txs_by_acc.get(acc.id, [])

        accepted_points, acc_excluded = _build_sanitized_account_snapshots(
            acc, acc_snaps, acc_stmts, today, anchor_today_val=eff_acc_today
        )
        for anom in acc_excluded:
            if anom["date"] == target_date.isoformat():
                excluded_anomalies.append({"account_id": acc.id, "account_name": acc.name, **anom})

        accepted_pairs = [(d, v) for d, v, _src in accepted_points]
        exact_accepted = next((pt for pt in reversed(accepted_points) if pt[0] == target_date), None)

        exact_snap = next((s for s in reversed(acc_snaps) if s.snapshot_date == target_date), None)
        exact_stmt = next((st for st in reversed(acc_stmts) if st.period_end == target_date), None)
        snapshot_id = exact_snap.id if exact_snap else None
        statement_id = exact_stmt.id if exact_stmt else None

        if exact_accepted is not None:
            raw_bal = exact_accepted[1]
            src_lbl = exact_accepted[2]
            source = f"statement:{exact_stmt.source_type}" if (src_lbl == "portfolio_statement" and exact_stmt) else f"snapshot:{src_lbl}"
            val = attribute_minor(raw_bal, split_bps)
        elif target_date == today:
            val = today_val
            source = "today_balance"
        elif acc.account_class in ("investment", "retirement") and not accepted_pairs and wealth_start_dt is not None and target_date < today:
            t_frac = Decimal(max(0, (target_date - wealth_start_dt).days)) / Decimal(max(1, (today - wealth_start_dt).days))
            start_s = today_shares.get(acc.id, 0)
            val = int((Decimal(start_s) + (Decimal(today_signed) - Decimal(start_s)) * t_frac).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            source = "interpolated"
        else:
            raw_bal = _reconstruct_account_balance(
                acc, target_date, today, accepted_pairs, acc_txs, target_date, None, today_balance_override=eff_acc_today
            )
            val = attribute_minor(raw_bal, split_bps)
            if acc.account_class in ("investment", "retirement") or (acc.is_liability and any(p[0] < today for p in accepted_pairs)):
                prior = [p for p in accepted_pairs if p[0] < target_date]
                source = "interpolated" if (prior and target_date < today) else "carried_flat"
            elif acc_txs:
                source = "tx_reconstructed"
            else:
                prior_snaps = [p for p in accepted_points if p[0] <= target_date]
                source = f"snapshot:{prior_snaps[-1][2]}" if prior_snaps else "carried_flat"

        if target_timestamp is not None and ts_dt is not None:
            acc_live_holdings = intraday_holdings_by_acc.get(acc.id, [])
            has_live_bars = (
                not acc.is_liability
                and bool(acc_live_holdings)
                and any(sec.symbol in latest_px_le for _h, sec in acc_live_holdings)
            )
            if has_live_bars:
                if target_date == today and latest_global_bar_ts is not None and target_timestamp >= latest_global_bar_ts:
                    val = today_val
                else:
                    acc_live_today_mv = sum(
                        attribute_minor(int(h.market_value_minor or 0), split_bps) for h, _sec in acc_live_holdings
                    )
                    base_acc_assets = today_val - acc_live_today_mv
                    live_acc_mv = 0
                    for h, sec in acc_live_holdings:
                        px = latest_px_le.get(sec.symbol)
                        if px is not None and px > 0:
                            live_acc_mv += attribute_minor(compute_market_value_minor(h.quantity_decimal, px), split_bps)
                        else:
                            live_acc_mv += attribute_minor(int(h.market_value_minor or 0), split_bps)
                    val = base_acc_assets + live_acc_mv
                source = "intraday_quote"
            else:
                if target_date == today:
                    if rt_acc_pricing_mode.get(acc.id) == "live_holdings":
                        start_ref_val = today_val - rt_acc_day_change.get(acc.id, 0)
                    else:
                        yest = today - timedelta(days=1)
                        if accepted_pairs or acc_txs:
                            start_raw = _reconstruct_account_balance(
                                acc, yest, today, accepted_pairs, acc_txs, yest, None, today_balance_override=eff_acc_today
                            )
                            start_ref_val = attribute_minor(start_raw, split_bps)
                        else:
                            start_ref_val = today_val
                    mkt_open = datetime(today.year, today.month, today.day, 9, 30, 0)
                    mins = max(0, min(390, int((ts_dt - mkt_open).total_seconds() // 60)))
                    frac = Decimal(mins) / Decimal(390)
                    val = int(
                        (Decimal(start_ref_val) + (Decimal(today_val) - Decimal(start_ref_val)) * frac).quantize(
                            Decimal("1"), rounding=ROUND_HALF_EVEN
                        )
                    )
                else:
                    next_d = target_date + timedelta(days=1)
                    if next_d == today:
                        next_val = today_val
                    else:
                        next_raw = _reconstruct_account_balance(
                            acc, next_d, today, accepted_pairs, acc_txs, next_d, None, today_balance_override=eff_acc_today
                        )
                        next_val = attribute_minor(next_raw, split_bps)
                    frac = Decimal(ts_dt.hour * 60 + ts_dt.minute) / Decimal(1440)
                    val = int(
                        (Decimal(val) + (Decimal(next_val) - Decimal(val)) * frac).quantize(
                            Decimal("1"), rounding=ROUND_HALF_EVEN
                        )
                    )
                source = "intraday_interpolated"

        if acc.is_liability:
            liabilities_minor += abs(val)
            target_signed = -abs(val)
        else:
            assets_minor += val
            target_signed = val

        account_rows.append(
            {
                "account_id": acc.id,
                "account_name": acc.name,
                "institution_id": acc.institution_id,
                "account_class": acc.account_class,
                "is_liability": bool(acc.is_liability),
                "balance_minor": abs(val) if acc.is_liability else val,
                "today_balance_minor": abs(today_val) if acc.is_liability else today_val,
                "delta_vs_today_minor": target_signed - today_signed,
                "source": source,
                "snapshot_id": snapshot_id,
                "statement_id": statement_id,
            }
        )

    account_rows.sort(key=lambda r: abs(r["delta_vs_today_minor"]), reverse=True)
    if custom_snap_dto is not None and target_date != today and target_timestamp is None:
        assets_minor = custom_snap_dto["assets_minor"]
        liabilities_minor = custom_snap_dto["liabilities_minor"]
    nw_minor = assets_minor - liabilities_minor

    return {
        "date": target_timestamp or target_date.isoformat(),
        "scope": scope,
        "assets_minor": assets_minor,
        "liabilities_minor": liabilities_minor,
        "net_worth_minor": nw_minor,
        "today_net_worth_minor": today_nw_minor,
        "delta_vs_today_minor": nw_minor - today_nw_minor,
        "custom_snapshot": custom_snap_dto,
        "excluded_anomalies": excluded_anomalies,
        "accounts": account_rows,
    }
