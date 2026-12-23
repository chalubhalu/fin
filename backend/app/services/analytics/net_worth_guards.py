"""Net Worth current summary, realtime valuation & anomaly guardrails."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal, ROUND_HALF_EVEN

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    BalanceSnapshot,
    Holding,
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
    _is_misplaced_my529_holding,
    attribute_minor,
    currency_exponent,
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
        "as_of": datetime.now(UTC).isoformat(),
        "account_count": len(active_accounts),
        "has_multi_currency": has_multi_currency,
        "currency_breakdowns": currency_breakdowns,
        "crash_anomalies": crash_anomalies,
    }


def compute_realtime_net_worth(db: Session, ctx: ViewerContext, scope: ScopeType) -> dict:
    """Compute Robinhood-style realtime Net Worth with intraday day-change, constant_untracked flags, and crash anomalies."""
    from app.services.read_cache import cached_call

    return cached_call(
        "realtime_net_worth",
        ctx,
        scope,
        id(db.get_bind()),
        lambda: _compute_realtime_net_worth_uncached(db, ctx, scope),
    )


def _compute_realtime_net_worth_uncached(db: Session, ctx: ViewerContext, scope: ScopeType) -> dict:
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

    proxy_symbols_needed = {
        (a.proxy_symbol or "VOO").strip().upper()
        for a in accounts
        if not a.is_liability
    }
    proxy_symbols_needed.discard("CONSTANT")
    proxy_quotes_by_sym: dict[str, SecurityQuote] = {}
    if proxy_symbols_needed:
        for sec, sq in db.execute(
            select(Security, SecurityQuote)
            .join(SecurityQuote, SecurityQuote.security_id == Security.id)
            .where(Security.symbol.in_(proxy_symbols_needed))
        ).all():
            proxy_quotes_by_sym[sec.symbol.upper()] = sq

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
        effective_proxy_symbol: str | None = acc.proxy_symbol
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
                raw_val = guarded_bal_by_acc[acc.id]
                if quoted_holdings:
                    pricing_mode = "live_holdings"
                else:
                    eff_proxy = (acc.proxy_symbol or "VOO").strip().upper()
                    effective_proxy_symbol = eff_proxy
                    if eff_proxy == "CONSTANT":
                        pricing_mode = "constant_untracked"
                        reason = "Holdings unknown — held flat (CONSTANT)"
                    else:
                        pricing_mode = "proxy_benchmark"
                        reason = f"Modeled via {eff_proxy} benchmark proxy (guard active)"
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
                raw_val = guarded_bal_by_acc.get(acc.id, acc.current_balance_minor)
                eff_proxy = (acc.proxy_symbol or "VOO").strip().upper()
                effective_proxy_symbol = eff_proxy
                if eff_proxy == "CONSTANT":
                    pricing_mode = "constant_untracked"
                    reason = "Holdings unknown — held flat (CONSTANT)"
                else:
                    pricing_mode = "proxy_benchmark"
                    reason = f"Modeled via {eff_proxy} benchmark proxy"
                    pq = proxy_quotes_by_sym.get(eff_proxy)
                    if pq is not None and pq.price_decimal and pq.previous_close_decimal:
                        try:
                            cur_p = Decimal(pq.price_decimal)
                            prev_p = Decimal(pq.previous_close_decimal)
                            if cur_p > 0 and prev_p > 0 and raw_val > 0:
                                acc_day_change = int(
                                    (Decimal(raw_val) * (cur_p - prev_p) / prev_p).quantize(
                                        Decimal("1"), rounding=ROUND_HALF_EVEN
                                    )
                                )
                        except Exception:
                            pass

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
            "proxy_symbol": effective_proxy_symbol,
            "raw_value_minor": raw_val,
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
        "as_of": datetime.now(UTC).isoformat(),
    }
