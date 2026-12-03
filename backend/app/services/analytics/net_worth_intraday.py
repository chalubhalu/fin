"""Net Worth snapshot sanitization, balance reconstruction, LTTB sampling & intraday series."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    BalanceSnapshot,
    Holding,
    PortfolioStatement,
    Security,
    Transaction,
)
from app.db.repository import (
    ScopeType,
    ViewerContext,
    get_account_split_bps,
)
from app.services.analytics.shared import (
    _is_misplaced_my529_holding,
    attribute_minor,
    compute_market_value_minor,
    is_account_stale,
)

from app.services.analytics.net_worth_guards import compute_realtime_net_worth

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
