"""Portfolio valuation, asset-class/account-type allocation, and performance metrics (v2.25.0)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Holding,
    Security,
)
from app.db.repository import (
    ScopeType,
    ViewerContext,
    get_account_split_bps,
    scoped_accounts_stmt,
)
from app.services.analytics.shared import (
    _classify_portfolio_account_type,
    _classify_portfolio_asset_type,
    _is_misplaced_my529_holding,
    attribute_minor,
    is_account_stale,
)

def compute_portfolio(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    account_id: str | None = None,
) -> tuple[dict, list[dict]]:
    from app.services.read_cache import cached_call

    return cached_call(
        "portfolio",
        ctx,
        scope,
        (id(db.get_bind()), account_id),
        lambda: _compute_portfolio_uncached(db, ctx, scope, account_id=account_id),
    )


def _compute_portfolio_uncached(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    account_id: str | None = None,
) -> tuple[dict, list[dict]]:
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    if account_id:
        accounts = [a for a in accounts if a.id == account_id]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())

    holding_dtos: list[dict] = []
    by_asset_class: dict[str, int] = defaultdict(int)
    by_account_class: dict[str, int] = defaultdict(int)
    total_value_minor = 0
    total_cost_basis_minor = 0
    has_stale_quotes = False
    latest_quote_as_of: str | None = None
    accounts_with_holdings: set[str] = set()

    if acc_ids:
        rows = db.execute(
            select(Holding, Security)
            .join(Security, Holding.security_id == Security.id)
            .where(Holding.account_id.in_(acc_ids))
            .order_by(Holding.market_value_minor.desc())
        ).all()

        for holding, sec in rows:
            acc = acc_map[holding.account_id]
            if _is_misplaced_my529_holding(acc, sec.symbol, sec.name):
                continue
            accounts_with_holdings.add(acc.id)
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            mv = attribute_minor(holding.market_value_minor, split_bps)
            cb = attribute_minor(holding.cost_basis_minor, split_bps) if holding.cost_basis_minor is not None else None
            ug = (mv - cb) if cb is not None else None
            ug_bps: int | None = None
            if ug is not None and cb is not None and cb > 0:
                ug_bps = int(
                    (Decimal(ug) * Decimal("10000") / Decimal(cb)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
                )

            total_value_minor += mv
            if cb is not None:
                total_cost_basis_minor += cb

            q_as_of = holding.quote_as_of or holding.as_of
            if latest_quote_as_of is None or (q_as_of and q_as_of > latest_quote_as_of):
                latest_quote_as_of = q_as_of
            if holding.price_is_stale:
                has_stale_quotes = True

            by_asset_class[sec.asset_class] += mv
            by_account_class[acc.account_class] += mv

            holding_dtos.append(
                {
                    "id": holding.id,
                    "account_id": acc.id,
                    "account_name": acc.name,
                    "account_class": acc.account_class,
                    "symbol": sec.symbol,
                    "name": sec.name,
                    "asset_class": sec.asset_class or "other",
                    "quantity_decimal": holding.quantity_decimal or "0",
                    "unit_price_decimal": holding.unit_price_decimal or "0",
                    "market_value_minor": mv,
                    "cost_basis_minor": cb,
                    "cost_basis_method": holding.cost_basis_method or "manual",
                    "unrealized_gain_minor": ug,
                    "unrealized_gain_bps": ug_bps,
                    "as_of": holding.as_of,
                    "quote_as_of": q_as_of,
                    "price_is_stale": bool(holding.price_is_stale),
                    "quote_source": holding.quote_source or "manual",
                }
            )

    # Balance-level fallback for active investment/retirement/HSA/529 accounts with 0 Holding rows
    for acc in accounts:
        if (
            acc.id not in accounts_with_holdings
            and (acc.account_class in ("investment", "retirement") or _classify_portfolio_account_type(acc) in ("hsa", "education"))
            and acc.current_balance_minor > 0
        ):
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            mv = attribute_minor(acc.current_balance_minor, split_bps)
            if mv <= 0:
                continue
            total_value_minor += mv
            by_asset_class["other"] += mv
            by_account_class[acc.account_class] += mv
            as_of_val = acc.last_synced_at or date.today().isoformat()
            unit_price_dec = str((Decimal(mv) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))
            holding_dtos.append(
                {
                    "id": f"bal-{acc.id}",
                    "account_id": acc.id,
                    "account_name": acc.name,
                    "account_class": acc.account_class,
                    "symbol": "CASH/FUND",
                    "name": f"{acc.name} (Synced Balance)",
                    "asset_class": "other",
                    "quantity_decimal": "1",
                    "unit_price_decimal": unit_price_dec,
                    "market_value_minor": mv,
                    "cost_basis_minor": None,
                    "cost_basis_method": "manual",
                    "unrealized_gain_minor": None,
                    "unrealized_gain_bps": None,
                    "as_of": as_of_val,
                    "quote_as_of": as_of_val,
                    "price_is_stale": is_account_stale(acc),
                    "quote_source": "account_balance",
                }
            )

    def _to_buckets(mapping: dict[str, int]) -> list[dict]:
        if total_value_minor <= 0:
            return []
        buckets = []
        for k, v in sorted(mapping.items(), key=lambda kv: kv[1], reverse=True):
            pct_bps = int((Decimal(v) * Decimal("10000") / Decimal(total_value_minor)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            buckets.append({"key": k, "value_minor": v, "percentage_bps": pct_bps})
        return buckets

    def _to_normalized_allocation(
        mapping: dict[str, int],
        meta: dict[str, tuple[str, str]],
        order: list[str],
    ) -> list[dict]:
        active = [(k, mapping[k]) for k in order if mapping.get(k, 0) > 0]
        for k, v in sorted(mapping.items()):
            if k not in order and v > 0:
                active.append((k, v))
        total = sum(v for _, v in active)
        if total <= 0:
            return []
        # Largest-remainder rounding so sum(pct_bps) == 10000
        floors: list[int] = []
        remainders: list[tuple[int, int, int]] = []
        for idx, (_k, v) in enumerate(active):
            numer = v * 10000
            fl = numer // total
            rem = numer % total
            floors.append(fl)
            remainders.append((rem, v, -idx))
        deficit = 10000 - sum(floors)
        for _, _, neg_idx in sorted(remainders, reverse=True)[:deficit]:
            floors[-neg_idx] += 1
        out = []
        for idx, (k, v) in enumerate(active):
            label, color = meta.get(k, (k.replace("_", " ").title(), "#64748B"))
            out.append(
                {
                    "key": k,
                    "label": label,
                    "value_minor": v,
                    "pct_bps": floors[idx],
                    "color": color,
                }
            )
        return out

    asset_type_map: dict[str, int] = defaultdict(int)
    for h in holding_dtos:
        atype = _classify_portfolio_asset_type(
            h["symbol"],
            h["name"],
            h["asset_class"],
            h.get("quote_source"),
        )
        asset_type_map[atype] += h["market_value_minor"]

    account_type_map: dict[str, int] = defaultdict(int)
    for h in holding_dtos:
        acc = acc_map[h["account_id"]]
        account_type_map[_classify_portfolio_account_type(acc)] += h["market_value_minor"]

    asset_meta = {
        "us_etfs": ("US ETFs & Funds", "#2563EB"),
        "us_stocks": ("US Stocks", "#4F46E5"),
        "intl_equity": ("Intl Stocks & ETFs", "#0EA5E9"),
        "us_bonds": ("US Bonds & Treasuries", "#10B981"),
        "cash": ("Cash & Money Market", "#F59E0B"),
        "crypto": ("Crypto", "#F97316"),
        "other": ("Other", "#8B5CF6"),
    }
    account_meta = {
        "taxable_brokerage": ("Taxable Brokerage", "#10B981"),
        "retirement": ("Retirement", "#2563EB"),
        "hsa": ("HSA", "#06B6D4"),
        "education": ("529 / Education", "#8B5CF6"),
        "bank_accounts": ("Bank Accounts", "#F59E0B"),
    }

    has_complete_cost_basis = bool(holding_dtos) and all(h["cost_basis_minor"] is not None for h in holding_dtos)
    total_ug = (total_value_minor - total_cost_basis_minor) if has_complete_cost_basis else None
    total_ug_bps: int | None = None
    if total_ug is not None and total_cost_basis_minor > 0:
        total_ug_bps = int(
            (Decimal(total_ug) * Decimal("10000") / Decimal(total_cost_basis_minor)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )

    holdings_by_acc: dict[str, list[dict]] = defaultdict(list)
    for h in holding_dtos:
        holdings_by_acc[h["account_id"]].append(h)

    account_summaries: list[dict] = []
    for acc_id, acc_holdings in holdings_by_acc.items():
        acc = acc_map[acc_id]
        acc_mv = sum(h["market_value_minor"] for h in acc_holdings)
        acc_weight_bps = (
            int((Decimal(acc_mv) * Decimal("10000") / Decimal(total_value_minor)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if total_value_minor > 0
            else 0
        )
        acc_complete_cb = all(h["cost_basis_minor"] is not None for h in acc_holdings)
        acc_cb = sum(int(h["cost_basis_minor"]) for h in acc_holdings) if acc_complete_cb else None
        acc_ug = (acc_mv - acc_cb) if acc_cb is not None else None
        acc_ug_bps: int | None = None
        if acc_ug is not None and acc_cb is not None and acc_cb > 0:
            acc_ug_bps = int(
                (Decimal(acc_ug) * Decimal("10000") / Decimal(acc_cb)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )
        account_summaries.append(
            {
                "account_id": acc_id,
                "account_name": acc.name,
                "account_type": _classify_portfolio_account_type(acc),
                "market_value_minor": acc_mv,
                "weight_bps": acc_weight_bps,
                "holdings_count": len(acc_holdings),
                "has_complete_cost_basis": acc_complete_cb,
                "cost_basis_minor": acc_cb,
                "unrealized_gain_minor": acc_ug,
                "unrealized_gain_bps": acc_ug_bps,
            }
        )
    account_summaries.sort(key=lambda item: item["market_value_minor"], reverse=True)

    summary = {
        "scope": scope,
        "total_value_minor": total_value_minor,
        "total_cost_basis_minor": total_cost_basis_minor if has_complete_cost_basis else None,
        "unrealized_gain_minor": total_ug,
        "unrealized_gain_bps": total_ug_bps,
        "has_complete_cost_basis": has_complete_cost_basis,
        "account_summaries": account_summaries,
        "quote_as_of": latest_quote_as_of,
        "has_stale_quotes": has_stale_quotes,
        "by_asset_class": _to_buckets(by_asset_class),
        "by_account_class": _to_buckets(by_account_class),
        "allocation_by_asset_type": _to_normalized_allocation(
            asset_type_map, asset_meta, ["us_etfs", "us_stocks", "intl_equity", "us_bonds", "cash", "crypto", "other"]
        ),
        "allocation_by_account_type": _to_normalized_allocation(
            account_type_map, account_meta, ["taxable_brokerage", "retirement", "hsa", "education", "bank_accounts"]
        ),
    }
    return summary, holding_dtos

def compute_portfolio_performance(db: Session, ctx: ViewerContext, scope: ScopeType) -> dict:
    """Compute portfolio performance summary with symbol-deduplicated top gainers & losers for /api/v1/portfolio/performance."""
    summary, holdings = compute_portfolio(db, ctx, scope)
    with_ug = [h for h in holdings if h["unrealized_gain_minor"] is not None]
    # Deduplicate by normalized ticker symbol (aggregating market value & cost basis across accounts)
    agg_by_sym: dict[str, dict] = {}
    for h in with_ug:
        sym = str(h.get("symbol") or "").strip().upper()
        if not sym:
            continue
        mv = int(h.get("market_value_minor") or 0)
        cb = int(h.get("cost_basis_minor") or 0)
        if sym not in agg_by_sym:
            agg = dict(h)
            agg["symbol"] = sym
            agg["market_value_minor"] = mv
            agg["cost_basis_minor"] = cb
            agg_by_sym[sym] = agg
        else:
            agg = agg_by_sym[sym]
            agg["market_value_minor"] += mv
            agg["cost_basis_minor"] += cb
            if h.get("account_name") and h["account_name"] not in str(agg.get("account_name") or ""):
                agg["account_name"] = f"{agg.get('account_name')}, {h['account_name']}"
    deduped: list[dict] = []
    for agg in agg_by_sym.values():
        mv = int(agg["market_value_minor"])
        cb = int(agg["cost_basis_minor"])
        ug = mv - cb
        agg["unrealized_gain_minor"] = ug
        agg["unrealized_gain_bps"] = (
            int((Decimal(ug) * Decimal("10000") / Decimal(cb)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if cb > 0
            else None
        )
        deduped.append(agg)

    gainers = sorted([h for h in deduped if (h["unrealized_gain_minor"] or 0) > 0], key=lambda h: h["unrealized_gain_minor"] or 0, reverse=True)[:5]
    losers = sorted([h for h in deduped if (h["unrealized_gain_minor"] or 0) < 0], key=lambda h: h["unrealized_gain_minor"] or 0)[:5]
    result = {
        "scope": scope,
        "total_market_value_minor": summary["total_value_minor"],
        "total_cost_basis_minor": summary["total_cost_basis_minor"],
        "unrealized_gain_minor": summary["unrealized_gain_minor"],
        "unrealized_gain_bps": summary["unrealized_gain_bps"],
        "has_stale_quotes": summary["has_stale_quotes"],
        "quote_as_of": summary["quote_as_of"],
        "by_asset_class": summary["by_asset_class"],
        "by_account_class": summary["by_account_class"],
        "top_gainers": gainers,
        "top_losers": losers,
    }
    from app.services.finance_invariants import log_invariant_violations, validate_historical_series_invariants

    log_invariant_violations("portfolio", validate_historical_series_invariants(performance=result))
    return result
