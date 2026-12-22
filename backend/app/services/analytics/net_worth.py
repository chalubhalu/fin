"""Net Worth history, timeseries & modular analytics facade (v3.4.0)."""

from __future__ import annotations

import copy
import threading
import time
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    BalanceSnapshot,
    Category,
    HouseholdWealthSnapshot,
    PortfolioStatement,
    ProjectionSettings,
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
    _classify_portfolio_account_type,
    _is_equity_trade_text,
    _is_non_nw_transfer_tx,
    _is_own_account_inflow_transfer,
    attribute_minor,
    is_account_stale,
)

from app.services.analytics.net_worth_breakdown import (
    compute_net_worth_date_breakdown as compute_net_worth_date_breakdown,
)
from app.services.analytics.net_worth_guards import (
    _effective_account_balance_minor as _effective_account_balance_minor,
    _guarded_today_account_balances as _guarded_today_account_balances,
    _holdings_sum_by_account as _holdings_sum_by_account,
    compute_net_worth_summary as compute_net_worth_summary,
    compute_realtime_net_worth as compute_realtime_net_worth,
    resolve_net_worth_anomaly as resolve_net_worth_anomaly,
)
from app.services.analytics.net_worth_intraday import (
    _SNAPSHOT_SOURCE_PRIORITY as _SNAPSHOT_SOURCE_PRIORITY,
    _build_intraday_points as _build_intraday_points,
    _build_range_dates as _build_range_dates,
    _build_sanitized_account_snapshots as _build_sanitized_account_snapshots,
    _intelligent_sample_points as _intelligent_sample_points,
    _reconstruct_account_balance as _reconstruct_account_balance,
    _smooth_series_single_day_glitches as _smooth_series_single_day_glitches,
    _snapshot_priority as _snapshot_priority,
)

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
    if intraday_fetcher is None:
        from app.services.read_cache import cached_call

        return cached_call(
            "net_worth_history",
            ctx,
            scope,
            (id(db.get_bind()), range_key, bool(include_projection), int(projection_years)),
            lambda: _compute_net_worth_history_uncached(
                db,
                ctx,
                scope,
                range_key,
                include_projection=include_projection,
                projection_years=projection_years,
                intraday_fetcher=None,
            ),
        )
    return _compute_net_worth_history_uncached(
        db,
        ctx,
        scope,
        range_key,
        include_projection=include_projection,
        projection_years=projection_years,
        intraday_fetcher=intraday_fetcher,
    )


def _compute_net_worth_history_uncached(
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
    from app.services.finance_invariants import log_invariant_violations, validate_historical_series_invariants

    log_invariant_violations("history", validate_historical_series_invariants(result))
    if cache_key is not None:
        with _HISTORY_CACHE_LOCK:
            _HISTORY_CACHE[cache_key] = (time.monotonic(), copy.deepcopy(result))
    return result
