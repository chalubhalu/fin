"""Quantitative Portfolio Analytics: TWRR, XIRR, Benchmarks, Dividend Yield & Household TLH/Wash-Sale Guard (v2.31.0)."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any
from collections.abc import Callable

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import Account, Holding, PortfolioStatement, Security, Transaction
from app.db.repository import ScopeType, ViewerContext, get_account_split_bps, scoped_accounts_stmt
from app.services.analytics.portfolio import compute_portfolio
from app.services.analytics.shared import _classify_portfolio_account_type, attribute_minor
from app.services.egress_monitor import egress_monitor

BenchmarkFetcher = Callable[[list[str], date, date], dict[str, int | None]]

_RETIREMENT_ACCOUNT_TYPES = frozenset({"retirement", "401k", "ira", "roth", "hsa", "education", "529"})
_WASH_BUY_RE = re.compile(r"\b(buy|bought|purchase|reinvest|drip|vest|rsu|acquire)\b", re.IGNORECASE)
_DIV_RE = re.compile(r"\b(dividend|div\b|reinv\s*div)\b", re.IGNORECASE)
_TLH_MIN_LOSS_MINOR = 10_000  # $100.00 minimum unrealized loss
_MARGINAL_TAX_RATE = Decimal("0.24")


def _solve_xirr(cashflows: list[tuple[date, float]]) -> int | None:
    """Compute annualized XIRR in bps via bounded Newton-Raphson; return None if non-convergent."""
    if len(cashflows) < 2:
        return None
    has_neg = any(amt < 0 for _dt, amt in cashflows)
    has_pos = any(amt > 0 for _dt, amt in cashflows)
    if not (has_neg and has_pos):
        return None
    d0 = cashflows[0][0]
    span_days = (cashflows[-1][0] - d0).days
    if span_days <= 1:
        return None

    t_years = [(dt - d0).days / 365.25 for dt, _amt in cashflows]
    amts = [amt for _dt, amt in cashflows]

    rate = 0.08
    for _ in range(50):
        f_val = 0.0
        df_val = 0.0
        base = 1.0 + rate
        if base <= 0.01:
            base = 0.01
        for t, a in zip(t_years, amts, strict=True):
            f_val += a / (base ** t)
            if t != 0.0:
                df_val -= t * a / (base ** (t + 1.0))
        if abs(f_val) < 1e-6:
            return int((Decimal(str(rate)) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if abs(df_val) < 1e-9:
            break
        nxt = rate - f_val / df_val
        rate = max(-0.95, min(5.0, nxt))
    return None


def compute_portfolio_quant_analytics(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    *,
    benchmark_fetcher: BenchmarkFetcher | None = None,
) -> dict[str, Any]:
    """Compute TWRR, XIRR, SPY/VTI benchmarks, projected dividend yield, and household TLH + 30-day wash-sale guard."""
    today = date.today()
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    inv_accounts = [
        a
        for a in accounts
        if not a.is_liability
        and (
            a.account_class in ("investment", "retirement")
            or _classify_portfolio_account_type(a) in ("taxable_brokerage", "retirement", "hsa", "education")
        )
    ]
    inv_ids = [a.id for a in inv_accounts]
    acc_by_id = {a.id: a for a in inv_accounts}

    # 1) TWRR & XIRR from PortfolioStatement periods
    stmts = (
        list(
            db.scalars(
                select(PortfolioStatement)
                .where(PortfolioStatement.account_id.in_(inv_ids))
                .order_by(PortfolioStatement.period_end.asc(), PortfolioStatement.created_at.asc())
            )
        )
        if inv_ids
        else []
    )

    twrr_bps = 0
    xirr_bps: int | None = None
    has_sufficient_history = False
    start_dt: date | None = None
    end_dt: date | None = None

    if stmts:
        # Group by (period_start, period_end) to aggregate across multiple accounts cleanly
        by_period: dict[tuple[date, date], tuple[int, int, int]] = {}
        for s in stmts:
            acc = acc_by_id.get(s.account_id)
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope) if acc else 10_000
            beg = attribute_minor(int(s.beginning_value_minor or 0), split_bps)
            nc = attribute_minor(int(s.net_contributions_minor or 0), split_bps)
            org = attribute_minor(int(s.organic_growth_minor or 0), split_bps)
            key = (s.period_start, s.period_end)
            prev_b, prev_nc, prev_o = by_period.get(key, (0, 0, 0))
            by_period[key] = (prev_b + beg, prev_nc + nc, prev_o + org)

        sorted_periods = sorted(by_period.items(), key=lambda item: (item[0][1], item[0][0]))
        cum = Decimal("1")
        cashflows: list[tuple[date, float]] = []
        first_p = sorted_periods[0]
        last_p = sorted_periods[-1]
        start_dt = min(p[0][0] for p in sorted_periods)
        end_dt = max(p[0][1] for p in sorted_periods)
        has_sufficient_history = start_dt < end_dt

        if first_p[1][0] > 0:
            cashflows.append((first_p[0][0], -float(first_p[1][0]) / 100.0))

        total_ending = 0
        for (p_s, p_e), (beg, nc, org) in sorted_periods:
            denom = Decimal(beg) + (Decimal(nc) * Decimal("0.5"))
            if denom <= 0:
                denom = Decimal(beg)
            if denom > 0:
                r = Decimal(org) / denom
                if r < Decimal("-0.99"):
                    r = Decimal("-0.99")
                cum *= Decimal("1") + r
            if nc != 0:
                mid = p_s + timedelta(days=max(0, (p_e - p_s).days // 2))
                cashflows.append((mid, -float(nc) / 100.0))
            if (p_s, p_e) == last_p[0]:
                total_ending = beg + nc + org

        if total_ending > 0:
            cashflows.append((last_p[0][1], float(total_ending) / 100.0))

        twrr_dec = cum - Decimal("1")
        twrr_bps = int((twrr_dec * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        xirr_bps = _solve_xirr(cashflows)
        if xirr_bps is None and has_sufficient_history:
            xirr_bps = twrr_bps

    # 2) Benchmark comparison (SPY, VTI)
    spy_return_bps: int | None = None
    vti_return_bps: int | None = None
    if has_sufficient_history and start_dt is not None and end_dt is not None:
        if benchmark_fetcher is not None:
            bmap = benchmark_fetcher(["SPY", "VTI"], start_dt, end_dt) or {}
            spy_return_bps = bmap.get("SPY")
            vti_return_bps = bmap.get("VTI")
        elif not egress_monitor.is_strict_offline():
            from app.services.market_data import default_history_fetcher

            hist = default_history_fetcher(["SPY", "VTI"], start_dt, end_dt)
            for sym in ("SPY", "VTI"):
                px_map = hist.get(sym) or {}
                if len(px_map) >= 2:
                    dts = sorted(px_map.keys())
                    p0 = px_map[dts[0]]
                    p1 = px_map[dts[-1]]
                    if p0 > 0:
                        ret_bps = int((((p1 / p0) - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                        if sym == "SPY":
                            spy_return_bps = ret_bps
                        else:
                            vti_return_bps = ret_bps

    # 3) Projected Annual Dividend Income & Yield
    summary, _holdings = compute_portfolio(db, ctx, scope)
    total_portfolio_mv = int(summary.get("total_value_minor") or summary.get("total_market_value_minor") or 0)
    year_ago = today - timedelta(days=365)
    div_minor = 0
    if inv_ids:
        tx_rows = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(inv_ids),
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                        Transaction.posted_date >= year_ago,
                        Transaction.posted_date <= today,
                    )
                )
            )
        )
        for tx in tx_rows:
            tx_text = f"{tx.merchant_raw or ''} {tx.description_raw or ''}"
            if tx.amount_minor > 0 and _DIV_RE.search(tx_text):
                acc = acc_by_id.get(tx.account_id)
                split_bps = get_account_split_bps(db, acc, ctx.user_id, scope) if acc else 10_000
                div_minor += attribute_minor(int(tx.amount_minor), split_bps)

    if div_minor == 0 and total_portfolio_mv > 0:
        # Conservative baseline dividend yield estimate (1.50% across equity/ETF portfolio)
        div_minor = int((Decimal(total_portfolio_mv) * Decimal("0.015")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

    portfolio_yield_bps = (
        int((Decimal(div_minor) * Decimal("10000") / Decimal(total_portfolio_mv)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if total_portfolio_mv > 0
        else 0
    )

    # 4) Household Tax-Loss Harvesting & 30-Day Wash-Sale Guard
    taxable_accounts = [
        a for a in inv_accounts if _classify_portfolio_account_type(a) not in _RETIREMENT_ACCOUNT_TYPES
    ]
    taxable_ids = [a.id for a in taxable_accounts]

    # Fetch ALL household accounts (Mine + Partner, including IRA/401k/Roth/Taxable) for wash-sale check
    all_hh_accounts = {
        a.id: a
        for a in db.scalars(
            select(Account).where(and_(Account.household_id == ctx.household_id, Account.is_active.is_(True)))
        )
    }
    all_hh_ids = list(all_hh_accounts.keys())
    wash_window_start = today - timedelta(days=30)
    wash_window_end = today + timedelta(days=30)
    recent_hh_txs = (
        list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(all_hh_ids),
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                        Transaction.posted_date >= wash_window_start,
                        Transaction.posted_date <= wash_window_end,
                    )
                )
            )
        )
        if all_hh_ids
        else []
    )

    tlh_opportunities: list[dict[str, Any]] = []
    if taxable_ids:
        h_rows = db.execute(
            select(Holding, Security)
            .join(Security, Holding.security_id == Security.id)
            .where(and_(Holding.account_id.in_(taxable_ids), Security.symbol != "CASH/FUND"))
        ).all()
        for h, sec in h_rows:
            if h.cost_basis_minor is None:
                continue
            acc = acc_by_id.get(h.account_id)
            if acc is None:
                continue
            split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
            mv_attr = attribute_minor(int(h.market_value_minor or 0), split_bps)
            cb_attr = attribute_minor(int(h.cost_basis_minor or 0), split_bps)
            loss_minor = cb_attr - mv_attr
            if loss_minor < _TLH_MIN_LOSS_MINOR:
                continue

            sym_re = re.compile(rf"\b{re.escape(sec.symbol)}\b", re.IGNORECASE)
            wash_risk = False
            wash_reason: str | None = None
            for wtx in recent_hh_txs:
                desc = f"{wtx.merchant_raw or ''} {wtx.description_raw or ''}"
                if not sym_re.search(desc):
                    continue
                if _WASH_BUY_RE.search(desc) or wtx.amount_minor < 0:
                    w_acc = all_hh_accounts.get(wtx.account_id)
                    acc_lbl = w_acc.name if w_acc is not None else "Household Account"
                    wash_risk = True
                    wash_reason = f"Purchased/vested in {acc_lbl} on {wtx.posted_date.isoformat()} (within 30-day wash-sale window)"
                    break

            est_savings = int((Decimal(loss_minor) * _MARGINAL_TAX_RATE).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            tlh_opportunities.append(
                {
                    "symbol": sec.symbol,
                    "account_id": acc.id,
                    "account_name": acc.name,
                    "unrealized_loss_minor": loss_minor,
                    "est_tax_savings_minor": est_savings,
                    "wash_sale_risk": wash_risk,
                    "wash_sale_reason": wash_reason,
                }
            )

    tlh_opportunities.sort(key=lambda item: item["unrealized_loss_minor"], reverse=True)

    return {
        "scope": scope,
        "twrr_bps": twrr_bps,
        "xirr_bps": xirr_bps,
        "has_sufficient_history": has_sufficient_history,
        "spy_return_bps": spy_return_bps,
        "vti_return_bps": vti_return_bps,
        "projected_annual_dividend_minor": div_minor,
        "portfolio_yield_bps": portfolio_yield_bps,
        "tlh_opportunities": tlh_opportunities,
    }
