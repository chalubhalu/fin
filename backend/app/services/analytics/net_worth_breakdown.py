"""Timestamp/date-exact Net Worth account breakdown inspector."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    BalanceSnapshot,
    Holding,
    HouseholdWealthSnapshot,
    PortfolioStatement,
    ProjectionSettings,
    Security,
    Transaction,
)
from app.db.repository import (
    ScopeType,
    ViewerContext,
    get_account_split_bps,
    scoped_accounts_stmt,
)
from app.services.analytics.shared import (
    _build_inv_tokens,
    _is_misplaced_my529_holding,
    _is_non_nw_transfer_tx,
    attribute_minor,
    compute_market_value_minor,
)

from app.services.analytics.net_worth_guards import (
    _guarded_today_account_balances,
    _holdings_sum_by_account,
    compute_realtime_net_worth,
)
from app.services.analytics.net_worth_intraday import (
    _build_sanitized_account_snapshots,
    _reconstruct_account_balance,
)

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
