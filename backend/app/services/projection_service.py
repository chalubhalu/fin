"""Exact Decimal Net Worth projection, Cashflow->Forecast pipeline, Fed SCF benchmarks & milestone simulator (v0.12.0)."""

from __future__ import annotations

import copy
import json
import time
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AccountProjectionAssumption,
    CashflowModelRecord,
    Holding,
    HouseholdDependent,
    ProjectionMilestone,
    ProjectionSettings,
    User,
    new_uuid,
)
from app.db.repository import ScopeType, ViewerContext, get_account_split_bps, scoped_accounts_stmt
from app.services.analytics.net_worth_guards import compute_realtime_net_worth
from app.services.cashflow_service import get_cashflow_model
from app.services.portfolio_math import attribute_minor

DEFAULT_RETURN_BPS_BY_CLASS: dict[str, int] = {
    "retirement": 700,
    "investment": 700,
    "529": 700,
    "hsa": 600,
    "crypto": 800,
    "depository": 250,
    "real_asset": 250,
    "credit": 0,
    "loan": 0,
}

# Trailing 10-year annualized total-return index/ETF proxies (2016-2025, integer basis points)
HISTORICAL_10Y_PERIOD_LABEL = "2016–2025 10Y annualized total return"
HISTORICAL_10Y_SOURCE_CITATION = (
    "Trailing 10Y annualized total-return ETF proxies (VTI, VXUS, BND, SGOV, VNQ; crypto capped at 15.0%)"
)
HISTORICAL_10Y_BENCHMARKS: dict[str, dict[str, Any]] = {
    "us_equity": {"label": "US Equities", "proxy_ticker": "VTI", "price_return_10y_bps": 1130, "dividend_yield_bps": 150, "return_10y_bps": 1280},
    "intl_equity": {"label": "International Equities", "proxy_ticker": "VXUS", "price_return_10y_bps": 420, "dividend_yield_bps": 300, "return_10y_bps": 720},
    "fixed_income": {"label": "Fixed Income & Bonds", "proxy_ticker": "BND", "price_return_10y_bps": -160, "dividend_yield_bps": 350, "return_10y_bps": 190},
    "cash": {"label": "Cash & T-Bills", "proxy_ticker": "SGOV", "price_return_10y_bps": 0, "dividend_yield_bps": 220, "return_10y_bps": 220},
    "real_estate": {"label": "Real Estate & Real Assets", "proxy_ticker": "VNQ", "price_return_10y_bps": 140, "dividend_yield_bps": 400, "return_10y_bps": 540},
    "crypto": {"label": "Crypto (Capped)", "proxy_ticker": "BTC", "price_return_10y_bps": 1500, "dividend_yield_bps": 0, "return_10y_bps": 1500},
    "other": {"label": "Other Assets", "proxy_ticker": "AOR", "price_return_10y_bps": 330, "dividend_yield_bps": 220, "return_10y_bps": 550},
}

_US_EQUITY_CLASSES = frozenset({
    "us_equity", "us_equities", "us_etfs", "us_stocks", "equity", "equities", "stock", "stocks", "etf",
    "mutual_fund", "index_fund", "rsu", "espp", "401k", "ira", "roth", "brokerage",
    "target_date", "large_cap", "growth", "equity_etf", "tech",
})


def _normalize_10y_asset_bucket(raw_class: str | None) -> str:
    c = (raw_class or "").strip().lower()
    if c in _US_EQUITY_CLASSES or any(tok in c for tok in ("mutual_fund", "index_fund", "target_date", "large_cap", "equity_etf", "401k", "roth", "espp", "rsu")):
        return "us_equity"
    if c in ("intl_equity", "intl_equities", "international", "international_equity", "developed_intl", "emerging_markets"):
        return "intl_equity"
    if c in ("fixed_income", "bond", "bonds", "treasury", "treasuries", "municipal_bond"):
        return "fixed_income"
    if c in ("cash", "depository", "money_market", "cash_equivalents", "checking", "savings"):
        return "cash"
    if c in ("real_estate", "real_asset", "reit", "property", "housing"):
        return "real_estate"
    if c in ("crypto", "cryptocurrency", "digital_asset"):
        return "crypto"
    return "other"


def _compute_realized_historical_cagr_bps(db: Session, ctx: ViewerContext, scope: ScopeType) -> int | None:
    """Compute user's realized annualized net worth CAGR (bps) in O(1) SQL if >= 90 days of snapshots exist."""
    try:
        from app.db.models import BalanceSnapshot

        accounts = [
            a
            for a in db.scalars(scoped_accounts_stmt(ctx, scope))
            if a.is_active and not a.is_hidden and (a.currency or "USD").upper() == "USD"
        ]
        if not accounts:
            return None
        acc_ids = [a.id for a in accounts]
        row = db.execute(
            select(func.min(BalanceSnapshot.snapshot_date), func.max(BalanceSnapshot.snapshot_date)).where(
                BalanceSnapshot.account_id.in_(acc_ids)
            )
        ).one()
        d0_raw, d1_raw = row[0], row[1]
        if not d0_raw or not d1_raw:
            return None
        d0 = d0_raw if isinstance(d0_raw, date) else date.fromisoformat(str(d0_raw)[:10])
        d1 = d1_raw if isinstance(d1_raw, date) else date.fromisoformat(str(d1_raw)[:10])
        days = (d1 - d0).days
        if days < 90:
            return None

        acc_meta = {a.id: (a.is_liability, get_account_split_bps(db, a, ctx.user_id, scope)) for a in accounts}

        def _nw_on(target_dt: date) -> int:
            snaps = db.execute(
                select(BalanceSnapshot.account_id, BalanceSnapshot.balance_minor).where(
                    BalanceSnapshot.account_id.in_(acc_ids),
                    BalanceSnapshot.snapshot_date == target_dt,
                )
            ).all()
            total = 0
            for aid, bal in snaps:
                is_liab, split_bps = acc_meta.get(aid, (False, 10000))
                attr = attribute_minor(int(bal or 0), split_bps)
                total += -abs(attr) if is_liab else attr
            return total

        v0 = _nw_on(d0)
        v1 = _nw_on(d1)
        if v0 <= 0 or v1 <= 0:
            return None
        years = days / 365.25
        cagr = (v1 / v0) ** (1.0 / years) - 1.0
        return max(-5000, min(5000, int(round(cagr * 10000))))
    except Exception:
        return None


def compute_10y_weighted_return(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
) -> dict[str, Any]:
    """Compute exact Decimal asset-weighted 10-year historical return across holdings & non-investment assets."""
    from app.services.analytics.portfolio import compute_portfolio
    from app.services.market_data import get_holdings_10y_return_stats

    bucket_values: dict[str, int] = {}
    holding_agg: dict[str, dict[str, Any]] = {}
    unheld_agg: dict[str, dict[str, Any]] = {}

    accounts = [
        a
        for a in db.scalars(scoped_accounts_stmt(ctx, scope))
        if a.is_active and not a.is_hidden and not a.is_liability and (a.currency or "USD").upper() == "USD"
    ]
    rt = compute_realtime_net_worth(db, ctx, scope)
    rt_value_by_acc = {row["account_id"]: int(row["value_minor"]) for row in rt.get("accounts", [])}

    _p_sum, holdings = compute_portfolio(db, ctx, scope)
    held_acc_ids: set[str] = set()
    for h in holdings:
        if str(h.get("quote_source") or "").lower() == "account_balance":
            continue
        mv = int(h.get("market_value_minor") or 0)
        if mv <= 0:
            continue
        aid = h.get("account_id")
        if aid:
            held_acc_ids.add(str(aid))
        b_key = _normalize_10y_asset_bucket(h.get("asset_class") or h.get("asset_type"))
        bucket_values[b_key] = bucket_values.get(b_key, 0) + mv

        sym = str(h.get("symbol") or "").strip().upper()
        if sym:
            existing = holding_agg.get(sym)
            if existing is None:
                holding_agg[sym] = {
                    "symbol": sym,
                    "name": str(h.get("name") or sym),
                    "asset_class": b_key,
                    "value_minor": mv,
                }
            else:
                existing["value_minor"] += mv
        else:
            meta = HISTORICAL_10Y_BENCHMARKS.get(b_key, HISTORICAL_10Y_BENCHMARKS["other"])
            ukey = f"PROXY:{b_key}"
            existing_u = unheld_agg.get(ukey)
            if existing_u is None:
                unheld_agg[ukey] = {
                    "symbol": meta["proxy_ticker"],
                    "name": meta["label"],
                    "asset_class": b_key,
                    "value_minor": mv,
                    "proxy_ticker": meta["proxy_ticker"],
                }
            else:
                existing_u["value_minor"] += mv

    for a in accounts:
        if a.id in held_acc_ids:
            continue
        split_bps = get_account_split_bps(db, a, ctx.user_id, scope)
        val_minor = max(0, rt_value_by_acc.get(a.id, attribute_minor(a.current_balance_minor or 0, split_bps)))
        if val_minor <= 0:
            continue
        cls = (a.account_class or "").lower()
        if cls == "depository":
            b_key = "cash"
        elif cls == "real_asset":
            b_key = "real_estate"
        elif cls == "crypto":
            b_key = "crypto"
        elif cls in ("investment", "retirement", "529", "hsa"):
            proxy = (a.proxy_symbol or "VOO").strip().upper()
            if proxy == "CONSTANT":
                b_key = "cash"
            elif proxy in ("VXUS", "VEA", "VWO", "IXUS", "EFA"):
                b_key = "intl_equity"
            elif proxy in ("BND", "AGG", "TLT", "SHY", "SGOV", "BSV", "VBTLX"):
                b_key = "fixed_income"
            elif proxy in ("VNQ", "SCHH", "IYR"):
                b_key = "real_estate"
            else:
                b_key = "us_equity"
        else:
            b_key = "other"
        bucket_values[b_key] = bucket_values.get(b_key, 0) + val_minor
        meta = HISTORICAL_10Y_BENCHMARKS.get(b_key, HISTORICAL_10Y_BENCHMARKS["other"])
        proxy_t = meta["proxy_ticker"]
        if cls in ("investment", "retirement", "529", "hsa") and (a.proxy_symbol or "").strip():
            cand_p = (a.proxy_symbol or "").strip().upper()
            if cand_p != "CONSTANT":
                proxy_t = cand_p
        ukey = f"UNHELD:{b_key}:{proxy_t}"
        existing_u = unheld_agg.get(ukey)
        if existing_u is None:
            unheld_agg[ukey] = {
                "symbol": "CASH" if b_key == "cash" else proxy_t,
                "name": meta["label"],
                "asset_class": b_key,
                "value_minor": val_minor,
                "proxy_ticker": proxy_t,
            }
        else:
            existing_u["value_minor"] += val_minor

    hist_cagr_bps = _compute_realized_historical_cagr_bps(db, ctx, scope)
    spy_stats = get_holdings_10y_return_stats(["SPY"], allow_live_fetch=False).get("SPY") or {}
    spy_10y_return_bps = int(spy_stats.get("return_10y_bps") or 1330)
    spy_dividend_yield_bps = int(spy_stats.get("dividend_yield_bps") or 140)
    total_assets_minor = sum(bucket_values.values())
    if total_assets_minor <= 0:
        eq_meta = HISTORICAL_10Y_BENCHMARKS["us_equity"]
        bd_meta = HISTORICAL_10Y_BENCHMARKS["fixed_income"]
        eq_contrib = int((Decimal(6000) * Decimal(eq_meta["return_10y_bps"]) / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        bd_contrib = int((Decimal(4000) * Decimal(bd_meta["return_10y_bps"]) / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        w_price = int(((Decimal(6000) * Decimal(eq_meta["price_return_10y_bps"]) + Decimal(4000) * Decimal(bd_meta["price_return_10y_bps"])) / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        w_div = int(((Decimal(6000) * Decimal(eq_meta["dividend_yield_bps"]) + Decimal(4000) * Decimal(bd_meta["dividend_yield_bps"])) / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        return {
            "basis": "default_60_40",
            "period_label": HISTORICAL_10Y_PERIOD_LABEL,
            "source_citation": HISTORICAL_10Y_SOURCE_CITATION,
            "weighted_return_10y_bps": eq_contrib + bd_contrib,
            "benchmark_return_10y_bps": eq_contrib + bd_contrib,
            "spy_10y_return_bps": spy_10y_return_bps,
            "spy_dividend_yield_bps": spy_dividend_yield_bps,
            "weighted_price_return_bps": w_price,
            "weighted_dividend_yield_bps": w_div,
            "historical_cagr_bps": hist_cagr_bps,
            "total_assets_minor": 0,
            "buckets": [
                {
                    "asset_class": "us_equity",
                    "label": eq_meta["label"],
                    "proxy_ticker": eq_meta["proxy_ticker"],
                    "value_minor": 0,
                    "weight_bps": 6000,
                    "price_return_10y_bps": eq_meta["price_return_10y_bps"],
                    "dividend_yield_bps": eq_meta["dividend_yield_bps"],
                    "return_10y_bps": eq_meta["return_10y_bps"],
                    "contribution_bps": eq_contrib,
                },
                {
                    "asset_class": "fixed_income",
                    "label": bd_meta["label"],
                    "proxy_ticker": bd_meta["proxy_ticker"],
                    "value_minor": 0,
                    "weight_bps": 4000,
                    "price_return_10y_bps": bd_meta["price_return_10y_bps"],
                    "dividend_yield_bps": bd_meta["dividend_yield_bps"],
                    "return_10y_bps": bd_meta["return_10y_bps"],
                    "contribution_bps": bd_contrib,
                },
            ],
            "holdings_breakdown": [],
        }

    ordered_items = sorted(bucket_values.items(), key=lambda kv: kv[1], reverse=True)
    buckets: list[dict[str, Any]] = []
    weight_sum = 0
    for b_key, val_minor in ordered_items:
        meta = HISTORICAL_10Y_BENCHMARKS.get(b_key, HISTORICAL_10Y_BENCHMARKS["other"])
        w_bps = int(
            (Decimal(val_minor) * Decimal(10000) / Decimal(total_assets_minor)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )
        weight_sum += w_bps
        buckets.append(
            {
                "asset_class": b_key,
                "label": meta["label"],
                "proxy_ticker": meta["proxy_ticker"],
                "value_minor": val_minor,
                "weight_bps": w_bps,
                "price_return_10y_bps": int(meta["price_return_10y_bps"]),
                "dividend_yield_bps": int(meta["dividend_yield_bps"]),
                "return_10y_bps": int(meta["return_10y_bps"]),
                "contribution_bps": 0,
            }
        )

    # Adjust largest bucket by exact rounding residual so weights sum strictly to 10000 bps
    if buckets and weight_sum != 10000:
        buckets[0]["weight_bps"] += 10000 - weight_sum

    bench_num = Decimal(0)
    bench_price_num = Decimal(0)
    bench_div_num = Decimal(0)
    for b in buckets:
        b["contribution_bps"] = int(
            (Decimal(b["weight_bps"]) * Decimal(b["return_10y_bps"]) / Decimal(10000)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )
        bench_num += Decimal(b["weight_bps"]) * Decimal(b["return_10y_bps"])
        bench_price_num += Decimal(b["weight_bps"]) * Decimal(b["price_return_10y_bps"])
        bench_div_num += Decimal(b["weight_bps"]) * Decimal(b["dividend_yield_bps"])

    benchmark_return_10y_bps = int((bench_num / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    benchmark_price_return_bps = int((bench_price_num / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    benchmark_div_yield_bps = int((bench_div_num / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

    # Build actual holdings-based 10Y breakdown (top 8 positions + optional "Other Holdings" rollup)
    market_symbols = list(holding_agg.keys())
    stats_map = get_holdings_10y_return_stats(market_symbols) if market_symbols else {}
    has_actual_holding_data = False
    raw_rows: list[dict[str, Any]] = []

    for sym, info in holding_agg.items():
        b_key = info["asset_class"]
        meta = HISTORICAL_10Y_BENCHMARKS.get(b_key, HISTORICAL_10Y_BENCHMARKS["other"])
        st = stats_map.get(sym)
        if st is not None:
            has_actual_holding_data = True
            raw_rows.append(
                {
                    "symbol": sym,
                    "name": info["name"],
                    "asset_class": b_key,
                    "value_minor": info["value_minor"],
                    "return_10y_bps": int(st["return_10y_bps"]),
                    "raw_return_10y_bps": int(st["raw_return_10y_bps"]),
                    "dividend_yield_bps": int(st["dividend_yield_bps"]),
                    "source": str(st["source"]),
                    "proxy_ticker": sym,
                    "capped": bool(st["capped"]),
                }
            )
        else:
            raw_rows.append(
                {
                    "symbol": sym,
                    "name": info["name"],
                    "asset_class": b_key,
                    "value_minor": info["value_minor"],
                    "return_10y_bps": int(meta["return_10y_bps"]),
                    "raw_return_10y_bps": int(meta["return_10y_bps"]),
                    "dividend_yield_bps": int(meta["dividend_yield_bps"]),
                    "source": "proxy_fallback",
                    "proxy_ticker": meta["proxy_ticker"],
                    "capped": b_key == "crypto",
                }
            )

    for u in unheld_agg.values():
        b_key = u["asset_class"]
        meta = HISTORICAL_10Y_BENCHMARKS.get(b_key, HISTORICAL_10Y_BENCHMARKS["other"])
        raw_rows.append(
            {
                "symbol": u["symbol"],
                "name": u["name"],
                "asset_class": b_key,
                "value_minor": u["value_minor"],
                "return_10y_bps": int(meta["return_10y_bps"]),
                "raw_return_10y_bps": int(meta["return_10y_bps"]),
                "dividend_yield_bps": int(meta["dividend_yield_bps"]),
                "source": "proxy_fallback",
                "proxy_ticker": u["proxy_ticker"],
                "capped": b_key == "crypto",
            }
        )

    raw_rows.sort(key=lambda r: r["value_minor"], reverse=True)
    if len(raw_rows) > 8:
        top_rows = raw_rows[:8]
        rest_rows = raw_rows[8:]
        rest_val = sum(r["value_minor"] for r in rest_rows)
        if rest_val > 0:
            rest_ret = int(
                (
                    sum(Decimal(r["value_minor"]) * Decimal(r["return_10y_bps"]) for r in rest_rows)
                    / Decimal(rest_val)
                ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )
            rest_raw_ret = int(
                (
                    sum(Decimal(r["value_minor"]) * Decimal(r["raw_return_10y_bps"]) for r in rest_rows)
                    / Decimal(rest_val)
                ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )
            rest_div = int(
                (
                    sum(Decimal(r["value_minor"]) * Decimal(r["dividend_yield_bps"]) for r in rest_rows)
                    / Decimal(rest_val)
                ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )
            top_rows.append(
                {
                    "symbol": "OTHER",
                    "name": "Other Holdings",
                    "asset_class": "other",
                    "value_minor": rest_val,
                    "return_10y_bps": rest_ret,
                    "raw_return_10y_bps": rest_raw_ret,
                    "dividend_yield_bps": rest_div,
                    "source": "proxy_fallback",
                    "proxy_ticker": "MIX",
                    "capped": any(r["capped"] for r in rest_rows),
                }
            )
        final_rows = top_rows
    else:
        final_rows = raw_rows

    holdings_breakdown: list[dict[str, Any]] = []
    h_weight_sum = 0
    for r in final_rows:
        w_bps = int(
            (Decimal(r["value_minor"]) * Decimal(10000) / Decimal(total_assets_minor)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )
        h_weight_sum += w_bps
        holdings_breakdown.append(
            {
                "symbol": r["symbol"],
                "name": r["name"],
                "asset_class": r["asset_class"],
                "value_minor": r["value_minor"],
                "weight_bps": w_bps,
                "return_10y_bps": r["return_10y_bps"],
                "raw_return_10y_bps": r["raw_return_10y_bps"],
                "dividend_yield_bps": r["dividend_yield_bps"],
                "contribution_bps": 0,
                "source": r["source"],
                "proxy_ticker": r["proxy_ticker"],
                "capped": r["capped"],
            }
        )

    if holdings_breakdown and h_weight_sum != 10000:
        holdings_breakdown[0]["weight_bps"] += 10000 - h_weight_sum

    h_ret_num = Decimal(0)
    h_div_num = Decimal(0)
    for row in holdings_breakdown:
        row["contribution_bps"] = int(
            (Decimal(row["weight_bps"]) * Decimal(row["return_10y_bps"]) / Decimal(10000)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )
        h_ret_num += Decimal(row["weight_bps"]) * Decimal(row["return_10y_bps"])
        h_div_num += Decimal(row["weight_bps"]) * Decimal(row["dividend_yield_bps"])

    if has_actual_holding_data and holdings_breakdown:
        weighted_return_10y_bps = int((h_ret_num / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        weighted_dividend_yield_bps = int((h_div_num / Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        weighted_price_return_bps = weighted_return_10y_bps - weighted_dividend_yield_bps
        basis = "10y_actual_holdings"
        source_citation = (
            "Actual portfolio holdings weighted trailing 10Y total return (single holdings capped at 25.0%; unmapped assets use ETF proxy)"
        )
    else:
        weighted_return_10y_bps = benchmark_return_10y_bps
        weighted_dividend_yield_bps = benchmark_div_yield_bps
        weighted_price_return_bps = benchmark_price_return_bps
        basis = "10y_weighted_asset_mix"
        source_citation = HISTORICAL_10Y_SOURCE_CITATION

    return {
        "basis": basis,
        "period_label": HISTORICAL_10Y_PERIOD_LABEL,
        "source_citation": source_citation,
        "weighted_return_10y_bps": weighted_return_10y_bps,
        "benchmark_return_10y_bps": benchmark_return_10y_bps,
        "spy_10y_return_bps": spy_10y_return_bps,
        "spy_dividend_yield_bps": spy_dividend_yield_bps,
        "weighted_price_return_bps": weighted_price_return_bps,
        "weighted_dividend_yield_bps": weighted_dividend_yield_bps,
        "historical_cagr_bps": hist_cagr_bps,
        "total_assets_minor": total_assets_minor,
        "buckets": buckets,
        "holdings_breakdown": holdings_breakdown,
    }


compute_historical_10y_portfolio_return = compute_10y_weighted_return

# Federal Reserve Survey of Consumer Finances (SCF) US Household Net Worth Percentiles (in minor cents)
_FED_SCF_BRACKETS: list[tuple[str, int, int, int, int, int, int, int, int, int, int]] = [
    # (label, min_age, max_age, p50, p75, p90, p95, p99, p99_5, p99_9, p99_99)
    ("<35", 0, 34, 3_900_000, 13_500_000, 38_000_000, 72_000_000, 240_000_000, 420_000_000, 1_100_000_000, 4_500_000_000),
    ("35-44", 35, 44, 13_560_000, 43_800_000, 122_000_000, 215_000_000, 680_000_000, 1_250_000_000, 3_200_000_000, 12_000_000_000),
    ("45-54", 45, 54, 24_720_000, 75_000_000, 198_000_000, 360_000_000, 1_150_000_000, 2_100_000_000, 5_800_000_000, 22_000_000_000),
    ("55-64", 55, 64, 36_450_000, 108_000_000, 285_000_000, 520_000_000, 1_650_000_000, 3_000_000_000, 8_200_000_000, 32_000_000_000),
    ("65-74", 65, 74, 40_990_000, 115_000_000, 310_000_000, 560_000_000, 1_800_000_000, 3_200_000_000, 9_000_000_000, 35_000_000_000),
    ("75+", 75, 200, 33_560_000, 92_000_000, 245_000_000, 450_000_000, 1_400_000_000, 2_500_000_000, 7_000_000_000, 28_000_000_000),
]


def _top_pct_label(nw_minor: int, curr_pct: int, p99: int, p99_5: int, p99_9: int, p99_99: int) -> str:
    if nw_minor >= p99_99:
        return "Top 0.01%"
    if nw_minor >= p99_9:
        return "Top 0.1%"
    if nw_minor >= p99_5:
        return "Top 0.5%"
    if nw_minor >= p99:
        return "Top 1%"
    if curr_pct >= 50:
        return f"Top {max(1, 100 - curr_pct)}%"
    return f"{curr_pct}th percentile"


def _hnw_tier_and_next(nw_minor: int) -> tuple[str, str | None, int | None, int]:
    if nw_minor >= 3_000_000_000:
        return ("UHNW ($30M+)", None, None, 0)
    if nw_minor >= 500_000_000:
        return ("VHNW ($5M+)", "UHNW ($30M+)", 3_000_000_000, 3_000_000_000 - nw_minor)
    if nw_minor >= 100_000_000:
        return ("HNW ($1M+)", "VHNW ($5M+)", 500_000_000, 500_000_000 - nw_minor)
    return ("Mass Affluent", "HNW ($1M+)", 100_000_000, max(0, 100_000_000 - nw_minor))


def _interpolate_percentile(nw_minor: int, p50: int, p75: int, p90: int, p95: int, p99: int) -> int:
    if nw_minor <= 0:
        return 1
    anchors = [(0, 0), (p50, 50), (p75, 75), (p90, 90), (p95, 95), (p99, 99)]
    if nw_minor >= p99:
        return 99
    for i in range(len(anchors) - 1):
        lo_val, lo_pct = anchors[i]
        hi_val, hi_pct = anchors[i + 1]
        if nw_minor <= hi_val and hi_val > lo_val:
            frac = Decimal(nw_minor - lo_val) / Decimal(hi_val - lo_val)
            pct = Decimal(lo_pct) + frac * Decimal(hi_pct - lo_pct)
            return max(1, min(99, int(pct.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))))
    return 99


def compute_us_benchmark(members: list[User], current_nw_minor: int, projected_nw_minor: int) -> dict[str, Any]:
    current_year = date.today().year
    ages = [max(18, current_year - u.birth_year) for u in members if u.birth_year is not None]
    avg_age = int((Decimal(sum(ages)) / Decimal(len(ages))).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)) if ages else 38

    chosen = _FED_SCF_BRACKETS[1]  # default 35-44
    for row in _FED_SCF_BRACKETS:
        if row[1] <= avg_age <= row[2]:
            chosen = row
            break

    bracket, _min_a, _max_a, p50, p75, p90, p95, p99, p99_5, p99_9, p99_99 = chosen
    curr_pct = _interpolate_percentile(current_nw_minor, p50, p75, p90, p95, p99)
    proj_pct = _interpolate_percentile(projected_nw_minor, p50, p75, p90, p95, p99)
    top_label = _top_pct_label(current_nw_minor, curr_pct, p99, p99_5, p99_9, p99_99)
    hnw_tier, next_tier_label, next_tier_threshold, gap_to_next = _hnw_tier_and_next(current_nw_minor)
    summary_label = f"{top_label} for ages {bracket}"

    return {
        "age_bracket": bracket,
        "p50_minor": p50,
        "p75_minor": p75,
        "p90_minor": p90,
        "p95_minor": p95,
        "p99_minor": p99,
        "p99_5_minor": p99_5,
        "p99_9_minor": p99_9,
        "p99_99_minor": p99_99,
        "current_percentile": curr_pct,
        "projected_percentile": proj_pct,
        "top_pct_label": top_label,
        "hnw_tier": hnw_tier,
        "next_tier_label": next_tier_label,
        "next_tier_threshold_minor": next_tier_threshold,
        "gap_to_next_tier_minor": gap_to_next,
        "summary_label": summary_label,
        "source": "Federal Reserve SCF",
    }


def get_or_create_projection_settings(
    db: Session,
    household_id: str,
    *,
    default_unified_return_bps: int | None = None,
) -> ProjectionSettings:
    ps = db.scalar(select(ProjectionSettings).where(ProjectionSettings.household_id == household_id))
    if ps is None:
        seeded_ret = (
            max(300, min(1400, int(default_unified_return_bps)))
            if default_unified_return_bps is not None
            else 700
        )
        stmt = (
            sqlite_insert(ProjectionSettings)
            .values(
                id=new_uuid(),
                household_id=household_id,
                inflation_bps=250,
                horizon_years=30,
                use_cashflow_savings=True,
                cashflow_scenario="typical",
                use_unified_return=True,
                unified_return_bps=seeded_ret,
            )
            .on_conflict_do_nothing(index_elements=["household_id"])
        )
        db.execute(stmt)
        db.commit()
        ps = db.scalar(select(ProjectionSettings).where(ProjectionSettings.household_id == household_id))
        assert ps is not None
    return ps


def get_assumptions_payload(db: Session, ctx: ViewerContext, scope: ScopeType = "household") -> dict[str, Any]:
    hist_10y = compute_10y_weighted_return(db, ctx, scope)
    ps = get_or_create_projection_settings(
        db,
        ctx.household_id,
        default_unified_return_bps=hist_10y["weighted_return_10y_bps"],
    )
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    rt = compute_realtime_net_worth(db, ctx, scope)
    rt_value_by_acc = {row["account_id"]: int(row["value_minor"]) for row in rt.get("accounts", [])}
    saved = {
        row.account_id: row
        for row in db.scalars(
            select(AccountProjectionAssumption).where(AccountProjectionAssumption.household_id == ctx.household_id)
        )
    }

    acct_assumptions = []
    for a in accounts:
        row = saved.get(a.id)
        split_bps = get_account_split_bps(db, a, ctx.user_id, scope)
        bal_minor = rt_value_by_acc.get(a.id, attribute_minor(a.current_balance_minor or 0, split_bps))
        acct_assumptions.append(
            {
                "account_id": a.id,
                "account_name": a.name,
                "account_class": a.account_class,
                "current_balance_minor": bal_minor,
                "expected_annual_return_bps": (
                    row.expected_annual_return_bps if row else DEFAULT_RETURN_BPS_BY_CLASS.get(a.account_class, 500)
                ),
                "monthly_contribution_minor": row.monthly_contribution_minor if row else 0,
            }
        )

    bounded_10y = max(300, min(1400, int(hist_10y["weighted_return_10y_bps"])))
    using_10y_mix_default = bool(ps.use_unified_return and ps.unified_return_bps == 700)
    effective_unified_return_bps = bounded_10y if using_10y_mix_default else ps.unified_return_bps

    return {
        "use_cashflow_savings": bool(ps.use_cashflow_savings),
        "cashflow_scenario": ps.cashflow_scenario or "typical",
        "use_unified_return": bool(ps.use_unified_return),
        "unified_return_bps": ps.unified_return_bps,
        "effective_unified_return_bps": effective_unified_return_bps,
        "using_10y_mix_default": using_10y_mix_default,
        "reinvest_dividends": bool(ps.reinvest_dividends),
        "inflation_bps": ps.inflation_bps,
        "horizon_years": ps.horizon_years,
        "account_assumptions": acct_assumptions,
        "historical_10y_model": hist_10y,
    }


def upsert_assumptions(
    db: Session,
    ctx: ViewerContext,
    *,
    inflation_bps: int,
    horizon_years: int,
    account_assumptions: list[dict[str, Any]],
    use_cashflow_savings: bool = True,
    cashflow_scenario: str = "typical",
    use_unified_return: bool = True,
    unified_return_bps: int = 700,
    reinvest_dividends: bool | None = None,
) -> dict[str, Any]:
    ps = get_or_create_projection_settings(db, ctx.household_id)
    ps.inflation_bps = inflation_bps
    ps.horizon_years = horizon_years
    ps.use_cashflow_savings = use_cashflow_savings
    ps.cashflow_scenario = cashflow_scenario
    ps.use_unified_return = use_unified_return
    ps.unified_return_bps = unified_return_bps
    if reinvest_dividends is not None:
        ps.reinvest_dividends = bool(reinvest_dividends)

    visible_ids = {a.id for a in db.scalars(scoped_accounts_stmt(ctx, "household"))}
    for item in account_assumptions:
        acc_id = str(item["account_id"])
        if acc_id not in visible_ids:
            continue
        row = db.scalar(
            select(AccountProjectionAssumption).where(AccountProjectionAssumption.account_id == acc_id)
        )
        if row is None:
            db.add(
                AccountProjectionAssumption(
                    household_id=ctx.household_id,
                    account_id=acc_id,
                    expected_annual_return_bps=int(item["expected_annual_return_bps"]),
                    monthly_contribution_minor=int(item["monthly_contribution_minor"]),
                )
            )
        else:
            row.expected_annual_return_bps = int(item["expected_annual_return_bps"])
            row.monthly_contribution_minor = int(item["monthly_contribution_minor"])

    db.commit()
    return get_assumptions_payload(db, ctx)


_PROJECTION_CACHE_TTL_SECONDS = 15.0
_PROJECTION_CACHE_MAX = 64
_FORECAST_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_MONTE_CARLO_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}


def _projection_state_stamp(
    db: Session,
    household_id: str,
    *,
    include_holdings: bool = False,
) -> tuple[Any, ...]:
    acc_row = db.execute(
        select(func.count(Account.id), func.coalesce(func.sum(Account.current_balance_minor), 0)).where(
            Account.household_id == household_id
        )
    ).one()
    ps_row = db.execute(
        select(
            ProjectionSettings.inflation_bps,
            ProjectionSettings.horizon_years,
            ProjectionSettings.use_cashflow_savings,
            ProjectionSettings.cashflow_scenario,
            ProjectionSettings.use_unified_return,
            ProjectionSettings.unified_return_bps,
            ProjectionSettings.reinvest_dividends,
            ProjectionSettings.wealth_start_date,
            ProjectionSettings.starting_net_worth_minor,
        ).where(ProjectionSettings.household_id == household_id)
    ).first()
    ps_stamp = tuple(ps_row) if ps_row is not None else None
    apa_row = db.execute(
        select(
            func.count(AccountProjectionAssumption.id),
            func.coalesce(func.sum(AccountProjectionAssumption.expected_annual_return_bps), 0),
        ).where(AccountProjectionAssumption.household_id == household_id)
    ).one()
    ms_sig = tuple(
        db.execute(
            select(
                ProjectionMilestone.id,
                ProjectionMilestone.category,
                ProjectionMilestone.target_year,
                ProjectionMilestone.target_amount_minor,
                ProjectionMilestone.impact_minor,
                ProjectionMilestone.linked_person_name,
            )
            .where(ProjectionMilestone.household_id == household_id)
            .order_by(ProjectionMilestone.id.asc())
        ).all()
    )
    cf_upd = db.scalar(
        select(func.max(CashflowModelRecord.updated_at)).where(CashflowModelRecord.household_id == household_id)
    )
    base: tuple[Any, ...] = (
        int(acc_row[0] or 0),
        int(acc_row[1] or 0),
        ps_stamp,
        int(apa_row[0] or 0),
        int(apa_row[1] or 0),
        ms_sig,
        cf_upd,
    )
    if include_holdings:
        h_row = db.execute(
            select(
                func.count(Holding.id),
                func.coalesce(func.sum(Holding.market_value_minor), 0),
                func.max(Holding.security_id),
                func.min(Holding.security_id),
            )
            .join(Account, Holding.account_id == Account.id)
            .where(Account.household_id == household_id)
        ).one()
        return (*base, int(h_row[0] or 0), int(h_row[1] or 0), h_row[2], h_row[3])
    return base


def _compute_year_milestone_cashflow_state(
    year: int,
    milestones: list[ProjectionMilestone],
    members: list[User],
) -> tuple[Decimal, bool, bool]:
    """Return (w2_income_factor, is_fully_retired, is_sabbatical_year) for `year`."""
    member_names = {(u.display_name or "").strip().lower() for u in members if (u.display_name or "").strip()}
    member_count = max(1, len(members))
    household_retired = False
    household_sabbatical = False
    retired_members: set[str] = set()
    sabbatical_members: set[str] = set()

    for m in milestones:
        cat = (m.category or "").strip().lower()
        person = (m.linked_person_name or "").strip().lower()
        matches_member = bool(person and len(members) > 1 and person in member_names)
        if cat == "retirement" and year > m.target_year:
            if matches_member:
                retired_members.add(person)
            elif not person or len(members) <= 1:
                household_retired = True
        elif cat == "sabbatical" and year == m.target_year:
            if matches_member:
                sabbatical_members.add(person)
            elif not person or len(members) <= 1:
                household_sabbatical = True

    is_sabbatical_year = household_sabbatical or bool(sabbatical_members)
    if household_retired:
        return (Decimal("0"), True, is_sabbatical_year)
    if len(members) > 1 and len(retired_members) >= len(members):
        return (Decimal("0"), True, is_sabbatical_year)
    if household_sabbatical:
        return (Decimal("0"), False, True)
    inactive = retired_members | sabbatical_members
    if inactive:
        factor = Decimal(max(0, member_count - len(inactive))) / Decimal(member_count)
        return (factor, False, is_sabbatical_year)
    return (Decimal("1"), False, False)


def _milestone_modeling_effect(m: ProjectionMilestone, members: list[User]) -> str | None:
    """Human-readable description of how a milestone modifies W-2 income & savings in the forecast."""
    cat = (m.category or "").strip().lower()
    person = (m.linked_person_name or "").strip()
    is_partner = bool(person and len(members) > 1)
    if cat == "retirement":
        return (
            f"{person}'s W-2 income stops after {m.target_year}"
            if is_partner
            else f"W-2 income & contributions stop after {m.target_year}"
        )
    if cat == "sabbatical":
        return (
            f"{person}'s W-2 savings paused in {m.target_year}"
            if is_partner
            else f"W-2 savings paused in {m.target_year}"
        )
    return None


def _cache_put(cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]], key: tuple[Any, ...], val: dict[str, Any]) -> None:
    if len(cache) >= _PROJECTION_CACHE_MAX:
        oldest_key = min(cache, key=lambda k: cache[k][0])
        cache.pop(oldest_key, None)
    cache[key] = (time.monotonic(), copy.deepcopy(val))


def simulate_forecast(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    *,
    override_inflation_bps: int | None = None,
    override_horizon_years: int | None = None,
    override_accounts: list[dict[str, Any]] | None = None,
    override_use_cashflow_savings: bool | None = None,
    override_cashflow_scenario: str | None = None,
    override_use_unified_return: bool | None = None,
    override_unified_return_bps: int | None = None,
    override_monthly_savings_minor: int | None = None,
    reinvest_dividends: bool | None = None,
    benchmark_mode: str = "portfolio",
) -> dict[str, Any]:
    eff_benchmark_mode = "spy" if benchmark_mode == "spy" else "portfolio"
    has_overrides = eff_benchmark_mode != "portfolio" or any(
        x is not None
        for x in (
            override_inflation_bps,
            override_horizon_years,
            override_accounts,
            override_use_cashflow_savings,
            override_cashflow_scenario,
            override_use_unified_return,
            override_unified_return_bps,
            override_monthly_savings_minor,
            reinvest_dividends,
        )
    )
    if not has_overrides:
        from app.services.read_cache import cached_call

        return cached_call(
            "forecast",
            ctx,
            scope,
            (id(db.get_bind()), reinvest_dividends, eff_benchmark_mode),
            lambda: _simulate_forecast_uncached(
                db, ctx, scope, reinvest_dividends=reinvest_dividends, benchmark_mode=eff_benchmark_mode
            ),
        )
    return _simulate_forecast_uncached(
        db,
        ctx,
        scope,
        override_inflation_bps=override_inflation_bps,
        override_horizon_years=override_horizon_years,
        override_accounts=override_accounts,
        override_use_cashflow_savings=override_use_cashflow_savings,
        override_cashflow_scenario=override_cashflow_scenario,
        override_use_unified_return=override_use_unified_return,
        override_unified_return_bps=override_unified_return_bps,
        override_monthly_savings_minor=override_monthly_savings_minor,
        reinvest_dividends=reinvest_dividends,
        benchmark_mode=eff_benchmark_mode,
    )


def _simulate_forecast_uncached(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    *,
    override_inflation_bps: int | None = None,
    override_horizon_years: int | None = None,
    override_accounts: list[dict[str, Any]] | None = None,
    override_use_cashflow_savings: bool | None = None,
    override_cashflow_scenario: str | None = None,
    override_use_unified_return: bool | None = None,
    override_unified_return_bps: int | None = None,
    override_monthly_savings_minor: int | None = None,
    reinvest_dividends: bool | None = None,
    benchmark_mode: str = "portfolio",
) -> dict[str, Any]:
    eff_benchmark_mode = "spy" if benchmark_mode == "spy" else "portfolio"
    override_acc_key = json.dumps(override_accounts, sort_keys=True) if override_accounts is not None else None
    key_prefix = (
        id(db.get_bind()),
        ctx.household_id,
        ctx.user_id,
        scope,
        override_inflation_bps,
        override_horizon_years,
        override_acc_key,
        override_use_cashflow_savings,
        override_cashflow_scenario,
        override_use_unified_return,
        override_unified_return_bps,
        override_monthly_savings_minor,
        reinvest_dividends,
        eff_benchmark_mode,
    )
    stamp = _projection_state_stamp(db, ctx.household_id, include_holdings=True)
    cache_key = (*key_prefix, *stamp)
    now_ts = time.monotonic()
    cached = _FORECAST_CACHE.get(cache_key)
    if cached is not None and (now_ts - cached[0]) < _PROJECTION_CACHE_TTL_SECONDS:
        return copy.deepcopy(cached[1])

    hist_10y = compute_10y_weighted_return(db, ctx, scope)
    ps = get_or_create_projection_settings(
        db,
        ctx.household_id,
        default_unified_return_bps=hist_10y["weighted_return_10y_bps"],
    )
    inflation_bps = override_inflation_bps if override_inflation_bps is not None else ps.inflation_bps
    horizon_years = override_horizon_years if override_horizon_years is not None else ps.horizon_years
    reinvest_dividends = bool(ps.reinvest_dividends) if reinvest_dividends is None else bool(reinvest_dividends)
    use_cashflow_savings = (
        override_use_cashflow_savings
        if override_use_cashflow_savings is not None
        else (False if override_accounts is not None else bool(ps.use_cashflow_savings))
    )
    cashflow_scenario = override_cashflow_scenario or ps.cashflow_scenario or "typical"
    use_unified_return = (
        override_use_unified_return
        if override_use_unified_return is not None
        else (False if override_accounts is not None else bool(ps.use_unified_return))
    )
    unified_return_bps = override_unified_return_bps if override_unified_return_bps is not None else ps.unified_return_bps

    cf_model = get_cashflow_model(db, ctx, scope=scope, _include_reconciliation=False)
    cf_summary = cf_model["summary"]
    cf_low = int(cf_summary["projected_monthly_savings_low_minor"])
    cf_typical = int(cf_summary["projected_monthly_savings_typical_minor"])
    cf_high = int(cf_summary["projected_monthly_savings_high_minor"])
    if cf_low == cf_typical == cf_high and cf_typical > 0:
        cf_low = int((Decimal(cf_typical) * Decimal("0.85")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        cf_high = int((Decimal(cf_typical) * Decimal("1.15")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    ev_key = (
        "monthly_everyday_high_minor"
        if cashflow_scenario == "low"
        else ("monthly_everyday_low_minor" if cashflow_scenario == "high" else "monthly_everyday_typical_minor")
    )
    monthly_expenses_minor = (
        int(cf_summary.get("monthly_fixed_minor", 0))
        + int(cf_summary.get(ev_key, 0))
        + int(cf_summary.get("monthly_sporadic_minor", 0))
    )

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    saved = {
        row.account_id: row
        for row in db.scalars(
            select(AccountProjectionAssumption).where(AccountProjectionAssumption.household_id == ctx.household_id)
        )
    }
    overrides_map = {str(o["account_id"]): o for o in (override_accounts or [])}

    if eff_benchmark_mode == "spy":
        use_unified_return = True
        using_10y_mix_default = False
        effective_unified_return_bps = (
            int(override_unified_return_bps)
            if override_unified_return_bps is not None
            else int(hist_10y.get("spy_10y_return_bps") or 1330)
        )
        unified_return_bps = effective_unified_return_bps
        div_yield_bps = max(0, int(hist_10y.get("spy_dividend_yield_bps") or 140))
    else:
        bounded_10y = max(300, min(1400, int(hist_10y["weighted_return_10y_bps"])))
        using_10y_mix_default = bool(
            override_unified_return_bps is None
            and use_unified_return
            and ps.unified_return_bps == 700
        )
        effective_unified_return_bps = (
            int(override_unified_return_bps)
            if override_unified_return_bps is not None
            else (bounded_10y if using_10y_mix_default else ps.unified_return_bps)
        )
        unified_return_bps = effective_unified_return_bps
        div_yield_bps = max(0, int(hist_10y.get("weighted_dividend_yield_bps") or 0))

    alloc_by_account: dict[str, int] = {}
    post_tax_linked_sum = 0
    if use_cashflow_savings and override_monthly_savings_minor is None:
        for al in cf_model.get("investment_allocations", []):
            tgt = al.get("target_account_id")
            amt = int(al.get("monthly_amount_minor", 0))
            if tgt and amt > 0:
                alloc_by_account[tgt] = alloc_by_account.get(tgt, 0) + amt
                if al.get("source") == "post_tax_surplus":
                    post_tax_linked_sum += amt

    account_states: list[dict[str, Any]] = []
    starting_nw = 0
    per_account_contrib_sum = 0
    rt = compute_realtime_net_worth(db, ctx, scope)
    rt_value_by_acc = {row["account_id"]: int(row["value_minor"]) for row in rt.get("accounts", [])}

    for a in accounts:
        if (a.currency or "USD").upper() != "USD":
            continue
        split_bps = get_account_split_bps(db, a, ctx.user_id, scope)
        bal_minor = rt_value_by_acc.get(a.id, attribute_minor(a.current_balance_minor or 0, split_bps))
        signed_bal = -abs(bal_minor) if a.is_liability else bal_minor
        starting_nw += signed_bal

        ov = overrides_map.get(a.id)
        s_row = saved.get(a.id)
        if use_unified_return and not a.is_liability:
            ret_bps = unified_return_bps
        else:
            ret_bps = (
                int(ov["expected_annual_return_bps"])
                if ov and "expected_annual_return_bps" in ov
                else (s_row.expected_annual_return_bps if s_row else DEFAULT_RETURN_BPS_BY_CLASS.get(a.account_class, 500))
            )

        contrib_minor = (
            int(ov["monthly_contribution_minor"])
            if ov and "monthly_contribution_minor" in ov
            else (s_row.monthly_contribution_minor if s_row else 0)
        )
        per_account_contrib_sum += contrib_minor

        linked_inflow = alloc_by_account.get(a.id, 0) if (use_cashflow_savings and override_monthly_savings_minor is None) else 0
        eff_ret_bps = (
            ret_bps
            if (a.is_liability or reinvest_dividends)
            else max(0, ret_bps - div_yield_bps)
        )
        price_only_ret_bps = ret_bps if a.is_liability else max(0, ret_bps - div_yield_bps)
        account_states.append(
            {
                "balance": Decimal(signed_bal),
                "price_only_balance": Decimal(signed_bal),
                "monthly_rate": Decimal(eff_ret_bps) / Decimal("10000") / Decimal("12"),
                "price_only_monthly_rate": Decimal(price_only_ret_bps) / Decimal("10000") / Decimal("12"),
                "monthly_contrib": Decimal(linked_inflow) if (use_cashflow_savings or override_monthly_savings_minor is not None) else Decimal(contrib_minor),
                "is_liability": a.is_liability,
            }
        )

    if override_monthly_savings_minor is not None:
        effective_monthly_savings_minor = int(override_monthly_savings_minor)
    elif use_cashflow_savings:
        if cashflow_scenario == "low":
            effective_monthly_savings_minor = cf_low
        elif cashflow_scenario == "high":
            effective_monthly_savings_minor = cf_high
        else:
            effective_monthly_savings_minor = cf_typical
    else:
        effective_monthly_savings_minor = per_account_contrib_sum

    # Savings pool compounds at effective_unified_return_bps (or price-only when DRIP is off)
    savings_pool = Decimal("0")
    price_only_pool = Decimal("0")
    unallocated_pool_contrib = max(0, effective_monthly_savings_minor - post_tax_linked_sum)
    savings_pool_monthly_contrib = (
        Decimal(unallocated_pool_contrib)
        if (use_cashflow_savings or override_monthly_savings_minor is not None)
        else Decimal("0")
    )
    pool_eff_bps = effective_unified_return_bps if reinvest_dividends else max(0, effective_unified_return_bps - div_yield_bps)
    pool_price_only_bps = max(0, effective_unified_return_bps - div_yield_bps)
    savings_pool_monthly_rate = Decimal(pool_eff_bps) / Decimal("10000") / Decimal("12")
    price_only_pool_monthly_rate = Decimal(pool_price_only_bps) / Decimal("10000") / Decimal("12")

    milestones = list(
        db.scalars(
            select(ProjectionMilestone)
            .where(ProjectionMilestone.household_id == ctx.household_id)
            .order_by(ProjectionMilestone.target_year.asc())
        )
    )
    members = list(
        db.scalars(
            select(User).where(and_(User.household_id == ctx.household_id, User.disabled_at.is_(None))).order_by(User.created_at.asc())
        )
    )
    dependents = list(
        db.scalars(
            select(HouseholdDependent)
            .where(HouseholdDependent.household_id == ctx.household_id)
            .order_by(HouseholdDependent.birth_year.asc())
        )
    )

    base_year = date.today().year
    inflation_rate = Decimal(inflation_bps) / Decimal("10000")
    milestone_cash_offset = Decimal("0")
    points: list[dict[str, Any]] = []

    for offset in range(horizon_years + 1):
        year = base_year + offset
        w2_factor, is_fully_retired, _is_sabbatical_year = _compute_year_milestone_cashflow_state(
            year, milestones, members
        )
        annual_contribution_minor = 0
        if offset > 0:
            for st in account_states:
                eff_contrib = st["monthly_contrib"] if st["is_liability"] else (st["monthly_contrib"] * w2_factor)
                for _m in range(12):
                    st["balance"] = st["balance"] * (Decimal("1") + st["monthly_rate"]) + eff_contrib
                    if st["is_liability"] and st["balance"] > 0:
                        st["balance"] = Decimal("0")
                    if reinvest_dividends:
                        st["price_only_balance"] = (
                            st["price_only_balance"] * (Decimal("1") + st["price_only_monthly_rate"]) + eff_contrib
                        )
                        if st["is_liability"] and st["price_only_balance"] > 0:
                            st["price_only_balance"] = Decimal("0")

            pool_contrib = savings_pool_monthly_contrib * w2_factor
            monthly_drawdown = (
                Decimal(monthly_expenses_minor) * ((Decimal("1") + inflation_rate) ** offset)
                if (is_fully_retired and use_cashflow_savings and monthly_expenses_minor > 0)
                else Decimal("0")
            )
            net_pool_monthly = pool_contrib - monthly_drawdown
            if savings_pool != 0 or net_pool_monthly != 0 or price_only_pool != 0:
                for _m in range(12):
                    savings_pool = savings_pool * (Decimal("1") + savings_pool_monthly_rate) + net_pool_monthly
                    if reinvest_dividends:
                        price_only_pool = (
                            price_only_pool * (Decimal("1") + price_only_pool_monthly_rate) + net_pool_monthly
                        )

            non_liab_monthly = sum(
                (st["monthly_contrib"] * w2_factor for st in account_states if not st["is_liability"]),
                Decimal("0"),
            )
            annual_contribution_minor = int(
                ((non_liab_monthly + pool_contrib - monthly_drawdown) * Decimal("12")).quantize(
                    Decimal("1"), rounding=ROUND_HALF_EVEN
                )
            )

        year_milestones = [m for m in milestones if m.target_year == year]
        for m in year_milestones:
            milestone_cash_offset += Decimal(m.impact_minor)

        nominal_dec = sum((st["balance"] for st in account_states), Decimal("0")) + savings_pool + milestone_cash_offset
        nominal_minor = int(nominal_dec.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

        discount = (Decimal("1") + inflation_rate) ** offset
        real_minor = int((nominal_dec / discount).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

        m_hits = []
        for m in year_milestones:
            funded = nominal_minor >= m.target_amount_minor
            gap_minor = max(0, m.target_amount_minor - nominal_minor)
            m_hits.append(
                {
                    "id": m.id,
                    "title": m.title,
                    "category": m.category,
                    "target_amount_minor": m.target_amount_minor,
                    "impact_minor": m.impact_minor,
                    "linked_person_name": m.linked_person_name,
                    "funded": funded,
                    "gap_minor": gap_minor,
                }
            )

        points.append(
            {
                "year": year,
                "partner_ages": [
                    {"name": u.display_name, "age": max(0, year - u.birth_year)}
                    for u in members
                    if u.birth_year is not None
                ],
                "dependent_ages": [
                    {"name": d.name, "age": max(0, year - d.birth_year)}
                    for d in dependents
                ],
                "nominal_net_worth_minor": nominal_minor,
                "real_net_worth_minor": real_minor,
                "w2_income_active": bool(w2_factor > 0),
                "w2_income_factor_bps": int(
                    (w2_factor * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
                ),
                "annual_contribution_minor": int(annual_contribution_minor),
                "milestones_hit": m_hits,
            }
        )

    ending_nominal = points[-1]["nominal_net_worth_minor"] if points else starting_nw
    ending_real = points[-1]["real_net_worth_minor"] if points else starting_nw
    if reinvest_dividends:
        price_only_ending_dec = (
            sum((st["price_only_balance"] for st in account_states), Decimal("0"))
            + price_only_pool
            + milestone_cash_offset
        )
        price_only_ending = int(price_only_ending_dec.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        projected_reinvested_dividends_minor = max(0, ending_nominal - price_only_ending)
    else:
        projected_reinvested_dividends_minor = 0
    annual_dividend_income_minor = int(
        (Decimal(max(0, starting_nw)) * Decimal(div_yield_bps) / Decimal("10000")).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
    )

    # Enriched milestone pacing summary
    point_by_year = {pt["year"]: pt["nominal_net_worth_minor"] for pt in points}
    milestones_summary: list[dict[str, Any]] = []
    milestone_effects: list[dict[str, Any]] = []
    for m in milestones:
        target = m.target_amount_minor
        if target > 0:
            progress_bps = min(
                10000,
                max(0, int((Decimal(starting_nw) / Decimal(target) * Decimal(10000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))),
            )
        else:
            progress_bps = 10000

        years_remaining = max(0, m.target_year - base_year)
        projected_hit_year = next((pt["year"] for pt in points if pt["nominal_net_worth_minor"] >= target), None)
        years_ahead_or_behind = (m.target_year - projected_hit_year) if projected_hit_year is not None else None
        nominal_at_target = point_by_year.get(m.target_year, ending_nominal)
        funded = nominal_at_target >= target
        gap_minor = max(0, target - nominal_at_target)
        extra_monthly = (
            int((Decimal(gap_minor) / Decimal(years_remaining * 12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if (gap_minor > 0 and years_remaining > 0)
            else 0
        )
        effect = _milestone_modeling_effect(m, members)
        if effect is not None:
            milestone_effects.append(
                {
                    "milestone_id": m.id,
                    "title": m.title,
                    "category": m.category,
                    "target_year": m.target_year,
                    "effect": effect,
                    "linked_person_name": m.linked_person_name,
                }
            )

        milestones_summary.append(
            {
                "id": m.id,
                "title": m.title,
                "category": m.category,
                "target_year": m.target_year,
                "target_amount_minor": target,
                "impact_minor": m.impact_minor,
                "linked_person_name": m.linked_person_name,
                "progress_bps": progress_bps,
                "years_remaining": years_remaining,
                "projected_hit_year": projected_hit_year,
                "years_ahead_or_behind": years_ahead_or_behind,
                "extra_monthly_needed_minor": extra_monthly,
                "funded": funded,
                "gap_minor": gap_minor,
                "modeling_effect": effect,
            }
        )

    us_benchmark = compute_us_benchmark(members, starting_nw, ending_nominal)

    missing: list[str] = []
    if not accounts:
        missing.append("accounts")

    result = {
        "status": "needs_setup" if missing else "ready",
        "missing": missing,
        "scope": scope,
        "benchmark_mode": eff_benchmark_mode,
        "base_year": base_year,
        "horizon_years": horizon_years,
        "inflation_bps": inflation_bps,
        "starting_net_worth_minor": starting_nw,
        "ending_nominal_net_worth_minor": ending_nominal,
        "ending_real_net_worth_minor": ending_real,
        "effective_unified_return_bps": effective_unified_return_bps,
        "using_10y_mix_default": using_10y_mix_default,
        "reinvest_dividends": reinvest_dividends,
        "projected_reinvested_dividends_minor": projected_reinvested_dividends_minor,
        "annual_dividend_income_minor": annual_dividend_income_minor,
        "assumptions_summary": {
            "use_cashflow_savings": use_cashflow_savings,
            "cashflow_scenario": cashflow_scenario,
            "effective_monthly_savings_minor": effective_monthly_savings_minor,
            "cashflow_monthly_savings_low_minor": cf_low,
            "cashflow_monthly_savings_typical_minor": cf_typical,
            "cashflow_monthly_savings_high_minor": cf_high,
            "use_unified_return": use_unified_return,
            "unified_return_bps": unified_return_bps,
            "effective_compounding_return_bps": pool_eff_bps,
            "inflation_bps": inflation_bps,
            "horizon_years": horizon_years,
        },
        "us_benchmark": us_benchmark,
        "historical_10y_model": hist_10y,
        "milestones_summary": milestones_summary,
        "milestone_effects": milestone_effects,
        "points": points,
    }
    from app.services.finance_invariants import (
        log_invariant_violations,
        validate_forecast_invariants,
        validate_future_projection_coherence,
    )

    log_invariant_violations("forecast", validate_forecast_invariants(result, milestones, members))
    log_invariant_violations("forecast", validate_future_projection_coherence(result))
    post_stamp = _projection_state_stamp(db, ctx.household_id, include_holdings=True)
    _cache_put(_FORECAST_CACHE, (*key_prefix, *post_stamp), result)
    return result


def compute_monte_carlo_forecast(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    *,
    years: int = 20,
    simulations: int = 500,
    seed: int = 42,
    return_bps: int | None = None,
    inflation_bps: int | None = None,
    reinvest_dividends: bool | None = None,
    cashflow_scenario: str | None = None,
    monthly_savings_override_minor: int | None = None,
    benchmark_mode: str = "portfolio",
) -> dict[str, Any]:
    """Deterministic log-normal Monte Carlo Net Worth simulation calibrated from household portfolio & savings."""
    from app.services.read_cache import cached_call

    eff_benchmark_mode = "spy" if benchmark_mode == "spy" else "portfolio"
    horizon = max(1, min(60, int(years)))
    n_sims = max(50, min(2000, int(simulations)))
    cache_extra = (
        id(db.get_bind()),
        horizon,
        n_sims,
        seed,
        return_bps,
        inflation_bps,
        reinvest_dividends,
        cashflow_scenario,
        monthly_savings_override_minor,
        eff_benchmark_mode,
    )
    return cached_call(
        "monte_carlo",
        ctx,
        scope,
        cache_extra,
        lambda: _compute_monte_carlo_forecast_uncached(
            db,
            ctx,
            scope,
            years=horizon,
            simulations=n_sims,
            seed=seed,
            return_bps=return_bps,
            inflation_bps=inflation_bps,
            reinvest_dividends=reinvest_dividends,
            cashflow_scenario=cashflow_scenario,
            monthly_savings_override_minor=monthly_savings_override_minor,
            benchmark_mode=eff_benchmark_mode,
        ),
    )


def _fmt_mc_usd(minor: int) -> str:
    dollars = abs(int(round(minor / 100)))
    if dollars >= 1_000_000:
        return f"${dollars / 1_000_000:.2f}M"
    if dollars >= 1_000:
        return f"${dollars:,}"
    return f"${dollars}"


def _compute_monte_carlo_forecast_uncached(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    *,
    years: int = 20,
    simulations: int = 500,
    seed: int = 42,
    return_bps: int | None = None,
    inflation_bps: int | None = None,
    reinvest_dividends: bool | None = None,
    cashflow_scenario: str | None = None,
    monthly_savings_override_minor: int | None = None,
    benchmark_mode: str = "portfolio",
) -> dict[str, Any]:
    """Milestone-aware, real-dollar, DRIP-aware log-normal Monte Carlo Net Worth simulation."""
    import math
    import random

    eff_benchmark_mode = "spy" if benchmark_mode == "spy" else "portfolio"
    horizon = max(1, min(60, int(years)))
    n_sims = max(50, min(2000, int(simulations)))
    stamp = _projection_state_stamp(db, ctx.household_id, include_holdings=True)
    mc_prefix = (
        id(db.get_bind()),
        ctx.household_id,
        ctx.user_id,
        scope,
        horizon,
        n_sims,
        seed,
        return_bps,
        inflation_bps,
        reinvest_dividends,
        cashflow_scenario,
        monthly_savings_override_minor,
        eff_benchmark_mode,
    )
    mc_key = (*mc_prefix, *stamp)
    now_ts = time.monotonic()
    cached_mc = _MONTE_CARLO_CACHE.get(mc_key)
    if cached_mc is not None and (now_ts - cached_mc[0]) < _PROJECTION_CACHE_TTL_SECONDS:
        return copy.deepcopy(cached_mc[1])

    sim = simulate_forecast(
        db,
        ctx,
        scope,
        override_horizon_years=horizon,
        override_unified_return_bps=return_bps,
        override_inflation_bps=inflation_bps,
        override_cashflow_scenario=cashflow_scenario,
        override_monthly_savings_minor=monthly_savings_override_minor,
        reinvest_dividends=reinvest_dividends,
        benchmark_mode=eff_benchmark_mode,
    )
    starting_nw = max(0, int(sim["starting_net_worth_minor"]))
    assump_sum = sim.get("assumptions_summary") or {}
    eff_reinvest = bool(sim.get("reinvest_dividends", True))
    eff_inflation_bps = int(sim.get("inflation_bps") or 0)
    eff_compounding_bps = int(
        assump_sum.get("effective_compounding_return_bps")
        if assump_sum.get("effective_compounding_return_bps") is not None
        else (sim.get("effective_unified_return_bps") or 700)
    )
    mu = max(0.0, min(0.20, eff_compounding_bps / 10000.0))
    inflation_rate = max(0.0, eff_inflation_bps / 10000.0)

    # Calibrate volatility from household portfolio equity share if available
    from app.services.analytics.portfolio import compute_portfolio

    p_summary, p_holdings = compute_portfolio(db, ctx, scope)
    allocs = p_summary.get("allocation_by_asset_type") or []
    total_mv = max(1, int(p_summary.get("total_value_minor") or p_summary.get("total_market_value_minor") or 0))
    equity_mv = sum(
        int(a.get("value_minor") or a.get("market_value_minor") or 0)
        for a in allocs
        if (a.get("key") or a.get("asset_type")) in ("us_etfs", "us_stocks", "us_equity", "intl_equity", "crypto")
    )
    if eff_benchmark_mode == "spy":
        sigma = 0.155
        volatility_bps = 1550
    else:
        eq_ratio = equity_mv / total_mv if total_mv > 1 else 0.70
        sigma = max(0.06, min(0.20, 0.05 + 0.12 * eq_ratio))
        volatility_bps = int(round(sigma * 10000))

    base_year = int(sim["base_year"])
    sim_points = sim.get("points") or []
    annual_contribs: list[int] = [0] * (horizon + 1)
    annual_impacts: list[int] = [0] * (horizon + 1)
    for yr_idx in range(1, horizon + 1):
        if yr_idx < len(sim_points):
            pt = sim_points[yr_idx]
            annual_contribs[yr_idx] = int(pt.get("annual_contribution_minor") or 0)
            annual_impacts[yr_idx] = sum(
                int(mh.get("impact_minor") or 0) for mh in (pt.get("milestones_hit") or [])
            )

    # Determine primary target milestone (or fallback baseline)
    milestones = sim.get("milestones_summary") or []
    funded_targets = [m for m in milestones if int(m.get("target_amount_minor") or 0) > 0]
    if funded_targets:
        primary_ms = max(
            funded_targets,
            key=lambda m: (
                int(m.get("target_amount_minor") or 0),
                1 if str(m.get("category") or "").lower() == "retirement" else 0,
            ),
        )
        target_nw = int(primary_ms["target_amount_minor"])
        raw_target_year = int(primary_ms["target_year"])
        target_year = max(base_year + 1, min(base_year + horizon, raw_target_year))
        target_label = f"{primary_ms['title']} ({raw_target_year})"
    else:
        target_nw = max(starting_nw * 2, 250_000_000)
        target_year = base_year + horizon
        target_label = "2× Starting Net Worth" if starting_nw * 2 >= 250_000_000 else "$2.5M Baseline"
    target_idx = max(1, min(horizon, target_year - base_year))
    basis = "real" if eff_inflation_bps > 0 else "nominal"
    discount_factors = [(1.0 + inflation_rate) ** yr_idx for yr_idx in range(horizon + 1)]

    rng = random.Random(seed)
    yearly_paths: list[list[int]] = [[] for _ in range(horizon + 1)]
    successes = 0
    for _ in range(n_sims):
        nw = float(starting_nw)
        yearly_paths[0].append(starting_nw)
        depleted_in_drawdown = False
        val_at_target = 0
        for yr_idx in range(1, horizon + 1):
            z = rng.gauss(0.0, 1.0)
            r = math.exp((mu - 0.5 * sigma * sigma) + sigma * z) - 1.0
            yr_contrib = annual_contribs[yr_idx]
            yr_impact = annual_impacts[yr_idx]
            nw = nw * (1.0 + r) + yr_contrib + yr_impact
            if nw <= 0.0:
                nw = 0.0
                if yr_contrib < 0:
                    depleted_in_drawdown = True
            display_nw = int(round(nw / discount_factors[yr_idx]))
            yearly_paths[yr_idx].append(display_nw)
            if yr_idx == target_idx:
                val_at_target = display_nw
        if val_at_target >= target_nw and not depleted_in_drawdown:
            successes += 1

    def _pct(sorted_vals: list[int], q: float) -> int:
        idx = min(len(sorted_vals) - 1, max(0, int(round(q * (len(sorted_vals) - 1)))))
        return sorted_vals[idx]

    bands: list[dict[str, int]] = []
    for yr_idx in range(horizon + 1):
        vals = sorted(yearly_paths[yr_idx])
        p10 = _pct(vals, 0.10)
        p25 = max(p10, _pct(vals, 0.25))
        p50 = max(p25, _pct(vals, 0.50))
        p75 = max(p50, _pct(vals, 0.75))
        p90 = max(p75, _pct(vals, 0.90))
        bands.append(
            {
                "year": base_year + yr_idx,
                "p10_minor": p10,
                "p25_minor": p25,
                "p50_minor": p50,
                "p75_minor": p75,
                "p90_minor": p90,
            }
        )

    prob_bps = int(round(successes * 10000 / n_sims))
    basis_lbl = "today's (real) dollars" if basis == "real" else "nominal dollars"
    success_criterion = (
        f"Reaches {_fmt_mc_usd(target_nw)} in {basis_lbl} by {target_year} ({target_label}) "
        f"without depleting to $0 during post-retirement drawdown."
    )

    p90_spread_minor = max(0, bands[-1]["p90_minor"] - bands[-1]["p50_minor"])
    p90_strategies = _build_mc_p90_strategies(
        db,
        ctx,
        scope,
        sim=sim,
        p_summary=p_summary,
        p_holdings=p_holdings,
        eff_reinvest=eff_reinvest,
        horizon=horizon,
        p90_spread_minor=p90_spread_minor,
    )

    result = {
        "scope": scope,
        "benchmark_mode": eff_benchmark_mode,
        "years": horizon,
        "simulations": n_sims,
        "starting_net_worth_minor": starting_nw,
        "target_net_worth_minor": target_nw,
        "target_label": target_label,
        "target_year": target_year,
        "success_criterion": success_criterion,
        "basis": basis,
        "effective_return_bps": eff_compounding_bps,
        "inflation_bps": eff_inflation_bps,
        "volatility_bps": volatility_bps,
        "reinvest_dividends": eff_reinvest,
        "probability_of_success_bps": prob_bps,
        "final_p10_minor": bands[-1]["p10_minor"],
        "final_p50_minor": bands[-1]["p50_minor"],
        "final_p90_minor": bands[-1]["p90_minor"],
        "p90_spread_minor": p90_spread_minor,
        "p90_strategies": p90_strategies,
        "bands": bands,
    }
    from app.services.finance_invariants import log_invariant_violations, validate_monte_carlo_invariants

    log_invariant_violations("monte_carlo", validate_monte_carlo_invariants(result))
    post_mc_stamp = _projection_state_stamp(db, ctx.household_id, include_holdings=True)
    _cache_put(_MONTE_CARLO_CACHE, (*mc_prefix, *post_mc_stamp), result)
    return result


def _build_mc_p90_strategies(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    *,
    sim: dict[str, Any],
    p_summary: dict[str, Any],
    p_holdings: list[dict[str, Any]],
    eff_reinvest: bool,
    horizon: int,
    p90_spread_minor: int,
) -> list[dict[str, str]]:
    """Build 3-4 household-grounded strategies to optimize long-horizon compounding toward P90."""
    strategies: list[dict[str, str]] = []
    hist_10y = sim.get("historical_10y_model") or {}
    div_yield_bps = max(0, int(hist_10y.get("weighted_dividend_yield_bps") or 0))
    reinvested_div_minor = max(0, int(sim.get("projected_reinvested_dividends_minor") or 0))
    assump = sim.get("assumptions_summary") or {}
    eff_monthly_sav = max(0, int(assump.get("effective_monthly_savings_minor") or 0))

    # 1. DRIP Compounding
    if not eff_reinvest:
        yield_pct = f"{div_yield_bps / 100:.2f}%" if div_yield_bps > 0 else "1.5%+"
        strategies.append(
            {
                "id": "enable-drip",
                "title": "Enable Dividend Reinvestment (DRIP)",
                "category": "compounding",
                "impact_label": f"+{yield_pct}/yr compounding",
                "rationale": f"DRIP is currently OFF, creating a {yield_pct}/yr compounding drag over {horizon} years. Turning DRIP on captures automatic dividend reinvestment toward P90.",
                "advisor_prompt": f"How much additional {horizon}-year net worth upside do I capture by enabling DRIP across my taxable and retirement accounts?",
            }
        )
    else:
        div_lbl = _fmt_mc_usd(reinvested_div_minor) if reinvested_div_minor > 0 else f"+{div_yield_bps / 100:.2f}%/yr"
        strategies.append(
            {
                "id": "sustain-drip",
                "title": "Sustain Automatic Dividend Reinvestment",
                "category": "compounding",
                "impact_label": f"{div_lbl} DRIP tailwind",
                "rationale": f"Reinvesting dividends adds {div_lbl} in compounded growth over {horizon} years; keep DRIP enabled in tax-advantaged accounts and route taxable dividends to underweight assets.",
                "advisor_prompt": "How can I optimize dividend reinvestment and asset location across my taxable vs. tax-advantaged accounts?",
            }
        )

    # 2. Cash drag / equity tilt (aligned with advisor_service emergency-fund runway >= 6.0 mo)
    allocs = p_summary.get("allocation_by_asset_type") or []
    total_mv = max(0, int(p_summary.get("total_value_minor") or p_summary.get("total_market_value_minor") or 0))
    cash_mv = sum(
        int(a.get("value_minor") or a.get("market_value_minor") or 0)
        for a in allocs
        if (a.get("key") or a.get("asset_type")) in ("cash", "money_market")
    )
    eq_mv = sum(
        int(a.get("value_minor") or a.get("market_value_minor") or 0)
        for a in allocs
        if (a.get("key") or a.get("asset_type")) in ("us_etfs", "us_stocks", "us_equity", "intl_equity", "crypto")
    )
    cash_pct = (cash_mv * 100.0 / total_mv) if total_mv > 0 else 0.0
    eq_pct = (eq_mv * 100.0 / total_mv) if total_mv > 0 else 70.0

    runway_months = 6.0
    try:
        from app.services.cashflow_service import get_cashflow_model

        scoped_accs = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
        dep_cash = sum(
            max(0, attribute_minor(a.current_balance_minor, get_account_split_bps(db, a, ctx.user_id, scope)))
            for a in scoped_accs
            if not a.is_liability and (a.account_class or "").lower() == "depository"
        )
        cf_mod = get_cashflow_model(db, ctx, scope=scope)
        cf_s = cf_mod.get("summary") or {}
        monthly_out = (
            int(cf_s.get("monthly_fixed_minor") or 0)
            + int(cf_s.get("monthly_everyday_typical_minor") or 0)
            + int(cf_s.get("monthly_sporadic_minor") or 0)
        )
        baseline_out = monthly_out if monthly_out > 0 else 500_000
        runway_months = float(Decimal(dep_cash) / Decimal(baseline_out)) if dep_cash > 0 else 0.0
    except Exception:
        runway_months = 6.0

    if total_mv > 0 and runway_months >= 6.0 and cash_pct > 10.0:
        strategies.append(
            {
                "id": "reduce-cash-drag",
                "title": "Deploy Excess Cash & Tilt Toward Broad Equities",
                "category": "allocation",
                "impact_label": f"{cash_pct:.0f}% cash / {eq_pct:.0f}% equity",
                "rationale": f"With {runway_months:.1f} months of liquid runway and {cash_pct:.1f}% cash ({eq_pct:.1f}% equity), deploying excess cash above a 6-month reserve into low-cost index ETFs shifts the distribution rightward.",
                "advisor_prompt": "Analyze my current cash vs. equity allocation and suggest a disciplined plan to reduce cash drag.",
            }
        )

    # 3. Tax-advantaged capacity (unified canonical helper) or Asset Location & TLH
    room: dict[str, Any] = {
        "ee_401k_remaining_minor": 0,
        "mega_backdoor_remaining_minor": 0,
        "hsa_remaining_minor": 0,
        "total_actionable_remaining_minor": 0,
        "all_eligible_maxed": False,
    }
    try:
        from app.services.tax_service import compute_actionable_tax_advantaged_room, compute_tax_estimate

        tx = compute_tax_estimate(db, ctx, tax_year=date.today().year, scope=scope)
        room = compute_actionable_tax_advantaged_room(tx)
    except Exception:
        pass

    remaining_tax_adv = int(room.get("total_actionable_remaining_minor") or 0)
    if remaining_tax_adv >= 50_000:
        buckets: list[str] = []
        if int(room.get("ee_401k_remaining_minor") or 0) > 0:
            buckets.append("401(k)")
        if int(room.get("mega_backdoor_remaining_minor") or 0) > 0:
            buckets.append("Mega Backdoor")
        if int(room.get("hsa_remaining_minor") or 0) > 0:
            buckets.append("HSA")
        bucket_str = " / ".join(buckets) if buckets else "tax-advantaged"
        strategies.append(
            {
                "id": "max-tax-advantaged",
                "title": "Fill Remaining Tax-Advantaged Capacity",
                "category": "tax_efficiency",
                "impact_label": f"{_fmt_mc_usd(remaining_tax_adv)} room left",
                "rationale": f"You still have {_fmt_mc_usd(remaining_tax_adv)} in unused {bucket_str} capacity this year. Sheltering growth from annual tax drag directly lifts P90 outcomes.",
                "advisor_prompt": f"Show me my remaining {bucket_str} contribution room and how to max it out this year.",
            }
        )
    else:
        strategies.append(
            {
                "id": "asset-location-tlh",
                "title": "Optimize Asset Location & Tax-Loss Harvesting",
                "category": "tax_efficiency",
                "impact_label": "+30-60 bps after-tax",
                "rationale": "With core tax-advantaged buckets utilized, placing high-yield/bond holdings in tax-deferred accounts and harvesting taxable losses compounds after-tax returns.",
                "advisor_prompt": "Review my taxable vs. retirement accounts for asset location improvements and tax-loss harvesting opportunities.",
            }
        )

    # 4. Single-position concentration (> 15%)
    if total_mv > 0 and p_holdings:
        top_h = max(p_holdings, key=lambda h: int(h.get("market_value_minor") or 0))
        top_mv = int(top_h.get("market_value_minor") or 0)
        top_pct = top_mv * 100.0 / total_mv
        if top_pct > 15.0:
            sym = str(top_h.get("symbol") or "Top Position")
            strategies.append(
                {
                    "id": "diversify-concentration",
                    "title": f"Diversify {sym} Concentration ({top_pct:.1f}%)",
                    "category": "risk",
                    "impact_label": f"{top_pct:.0f}% single position",
                    "rationale": f"{sym} represents {top_pct:.1f}% of your portfolio. Single-stock concentration widens P10 downside without improving risk-adjusted P90 compounding.",
                    "advisor_prompt": f"Build a tax-aware diversification plan to trim my {sym} concentration ({top_pct:.1f}% of portfolio).",
                }
            )

    # 5. Savings-rate accelerator (+10% monthly savings)
    if len(strategies) < 4:
        delta_mo = max(25_000, int(round(eff_monthly_sav * 0.10))) if eff_monthly_sav > 0 else 50_000
        delta_horizon = delta_mo * 12 * horizon
        strategies.append(
            {
                "id": "savings-rate-accelerator",
                "title": "Boost Monthly Savings Rate by 10%",
                "category": "savings_rate",
                "impact_label": f"+{_fmt_mc_usd(delta_mo)}/mo",
                "rationale": f"Adding {_fmt_mc_usd(delta_mo)}/mo injects {_fmt_mc_usd(delta_horizon)} of principal over {horizon} years before compounding, steadily closing the {_fmt_mc_usd(p90_spread_minor)} P50-to-P90 spread.",
                "advisor_prompt": f"Where in my cashflow can I unlock an extra {_fmt_mc_usd(delta_mo)}/mo to accelerate my {horizon}-year compounding?",
            }
        )

    return strategies[:4]


simulate_monte_carlo = compute_monte_carlo_forecast
