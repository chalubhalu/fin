"""First-Principles Finance System Audit Engine (v2.24.0)."""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.db.repository import ScopeType, ViewerContext, scoped_accounts_stmt
from app.errors import ApiError
from app.services.budget_service import get_flex_budget
from app.services.cashflow_service import get_cashflow_model, get_recurring_streams
from app.services.planning_service import _irs_401k_limits_for_age, get_annual_goals
from app.services.portfolio_math import (
    _classify_portfolio_account_type,
    _holdings_sum_by_account,
    compute_cashflow_summary,
    compute_net_worth_date_breakdown,
    compute_net_worth_history,
    compute_net_worth_summary,
    compute_net_worth_timeseries,
    compute_portfolio,
    compute_realtime_net_worth,
)


def _check_dto(
    *,
    check_id: str,
    pillar: str,
    title: str,
    status: str,
    detail: str,
    expected_minor: int | None = None,
    actual_minor: int | None = None,
    remediation: str = "",
) -> dict[str, Any]:
    return {
        "id": check_id,
        "pillar": pillar,
        "title": title,
        "status": status,
        "detail": detail,
        "expected_minor": expected_minor,
        "actual_minor": actual_minor,
        "remediation": remediation,
    }


def run_first_principles_audit(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    month: str | None = None,
) -> dict[str, Any]:
    """Run all 27 deterministic first-principles financial & runtime safety checks across Net Worth, Portfolio, Cashflow, Tax, Forecast, Goals, Vault, Ledger, Advisor, and Process Isolation."""
    if scope not in ("household", "mine", "partner"):
        raise ApiError("VALIDATION_ERROR", "Invalid scope, expected household, mine, or partner.", status_code=422)

    today = date.today()
    target_month = month or today.strftime("%Y-%m")
    if not re.match(r"^\d{4}-\d{2}$", target_month):
        raise ApiError("VALIDATION_ERROR", "Invalid month format, expected YYYY-MM.", status_code=422)

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_ids = [a.id for a in accounts]
    holdings_sums = _holdings_sum_by_account(db, acc_ids)

    nw_summary = compute_net_worth_summary(db, ctx, scope)
    nw_realtime = compute_realtime_net_worth(db, ctx, scope)
    nw_history = compute_net_worth_history(db, ctx, scope, "3M")
    nw_timeseries = compute_net_worth_timeseries(db, ctx, scope, "3M")
    nw_breakdown = compute_net_worth_date_breakdown(db, ctx, scope, today)

    checks: list[dict[str, Any]] = []

    # 1. nw_cross_surface_parity
    sum_nw = int(nw_summary["net_worth_minor"])
    rt_nw = int(nw_realtime["net_worth_minor"])
    bd_nw = int(nw_breakdown["net_worth_minor"])
    hist_pts = nw_history.get("points") or []
    ts_pts = nw_timeseries.get("points") or []
    hist_nw = int(hist_pts[-1]["net_worth_minor"]) if hist_pts else sum_nw
    ts_nw = int(ts_pts[-1]["net_worth_minor"]) if ts_pts else sum_nw

    surfaces = {
        "summary": sum_nw,
        "realtime": rt_nw,
        "history": hist_nw,
        "timeseries": ts_nw,
        "breakdown": bd_nw,
    }
    mismatches = {k: v for k, v in surfaces.items() if v != sum_nw}
    checks.append(
        _check_dto(
            check_id="nw_cross_surface_parity",
            pillar="net_worth",
            title="Net Worth Cross-Surface Parity",
            status="pass" if not mismatches else "fail",
            detail=(
                f"All 5 Net Worth surfaces agree on {sum_nw} minor units."
                if not mismatches
                else f"Surface mismatch vs summary ({sum_nw}): {mismatches}"
            ),
            expected_minor=sum_nw,
            actual_minor=next(iter(mismatches.values())) if mismatches else sum_nw,
            remediation="Verify _guarded_today_account_balances parity across summary, realtime, history, timeseries, and breakdown."
            if mismatches
            else "",
        )
    )

    # 2. nw_accounting_identity
    identity_targets: list[tuple[str, int, int, int]] = [
        ("summary", int(nw_summary["assets_minor"]), int(nw_summary["liabilities_minor"]), sum_nw),
        ("realtime", int(nw_realtime["assets_minor"]), int(nw_realtime["liabilities_minor"]), rt_nw),
        ("breakdown", int(nw_breakdown["assets_minor"]), int(nw_breakdown["liabilities_minor"]), bd_nw),
    ]
    if hist_pts:
        hp = hist_pts[-1]
        identity_targets.append(("history", int(hp["assets_minor"]), int(hp["liabilities_minor"]), int(hp["net_worth_minor"])))
    if ts_pts:
        tp = ts_pts[-1]
        identity_targets.append(("timeseries", int(tp["assets_minor"]), int(tp["liabilities_minor"]), int(tp["net_worth_minor"])))

    id_breaks = [(lbl, a - liab, nw) for lbl, a, liab, nw in identity_targets if (a - liab) != nw]
    checks.append(
        _check_dto(
            check_id="nw_accounting_identity",
            pillar="net_worth",
            title="Assets - Liabilities == Net Worth Identity",
            status="pass" if not id_breaks else "fail",
            detail=(
                "Assets - Liabilities == Net Worth holds exactly on all surfaces."
                if not id_breaks
                else f"Accounting identity violated on: {id_breaks}"
            ),
            expected_minor=id_breaks[0][1] if id_breaks else sum_nw,
            actual_minor=id_breaks[0][2] if id_breaks else sum_nw,
            remediation="Check liability sign conventions in Net Worth aggregation." if id_breaks else "",
        )
    )

    # 3. nw_cliff_stability
    crash_anoms = list(nw_summary.get("crash_anomalies") or []) + [
        a for a in (nw_realtime.get("crash_anomalies") or []) if a not in (nw_summary.get("crash_anomalies") or [])
    ]
    checks.append(
        _check_dto(
            check_id="nw_cliff_stability",
            pillar="net_worth",
            title="Net Worth Cliff & Sync Stability",
            status="pass" if not crash_anoms else "warn",
            detail=(
                "Zero unexplained >=15% (>$10k) asset drops or >=50% liability spikes detected."
                if not crash_anoms
                else f"{len(crash_anoms)} account(s) held by crash guardrail: {[a.get('account_name') for a in crash_anoms]}"
            ),
            expected_minor=0,
            actual_minor=len(crash_anoms),
            remediation="Review flagged accounts in Accounts -> Sync Anomaly Checklist or upload latest statement."
            if crash_anoms
            else "",
        )
    )

    # 4. nw_no_zeroed_investment_accounts
    inv_accs = [
        a
        for a in accounts
        if (a.account_class or "").lower() in ("investment", "retirement")
        or _classify_portfolio_account_type(a) in ("hsa", "education")
    ]
    zeroed_inv = [a for a in inv_accs if holdings_sums.get(a.id, 0) > 0 and int(a.current_balance_minor or 0) == 0]
    checks.append(
        _check_dto(
            check_id="nw_no_zeroed_investment_accounts",
            pillar="net_worth",
            title="No Zeroed Investment Accounts with Holdings",
            status="pass" if not zeroed_inv else "fail",
            detail=(
                "All investment/retirement/529/HSA accounts with holdings have non-zero balances."
                if not zeroed_inv
                else f"{len(zeroed_inv)} account(s) have holdings > $0 but balance == $0: {[a.name for a in zeroed_inv]}"
            ),
            expected_minor=sum(holdings_sums.get(a.id, 0) for a in zeroed_inv),
            actual_minor=0,
            remediation="Re-sync or refresh quotes / upload statement for zeroed investment account(s)."
            if zeroed_inv
            else "",
        )
    )

    # 5. portfolio_allocation_conservation
    port_summary, _port_holdings = compute_portfolio(db, ctx, scope)
    port_total = int(port_summary["total_value_minor"])
    asset_bps = sum(int(b["pct_bps"]) for b in port_summary.get("allocation_by_asset_type") or [])
    acct_bps = sum(int(b["pct_bps"]) for b in port_summary.get("allocation_by_account_type") or [])
    alloc_ok = port_total == 0 or (abs(asset_bps - 10000) <= 5 and abs(acct_bps - 10000) <= 5)
    checks.append(
        _check_dto(
            check_id="portfolio_allocation_conservation",
            pillar="portfolio",
            title="Portfolio Allocation 100% Conservation",
            status="pass" if alloc_ok else "fail",
            detail=(
                f"Asset allocation ({asset_bps} bps) and account-type allocation ({acct_bps} bps) sum to 100.0%."
                if port_total > 0 and alloc_ok
                else ("Portfolio total is $0; allocation conservation trivially satisfied." if port_total == 0 else f"Allocation bps drift: asset={asset_bps}, account={acct_bps}")
            ),
            expected_minor=10000 if port_total > 0 else 0,
            actual_minor=asset_bps if port_total > 0 else 0,
            remediation="Check _to_normalized_allocation rounding in portfolio_math.py." if not alloc_ok else "",
        )
    )

    # 6. portfolio_account_coverage
    rt_accounts = nw_realtime.get("accounts") or []
    rt_live_ids = {row["account_id"] for row in rt_accounts if row.get("pricing_mode") == "live_holdings"}
    rt_const_ids = {row["account_id"] for row in rt_accounts if row.get("pricing_mode") == "constant_untracked"}
    port_acc_ids = {row["account_id"] for row in (port_summary.get("account_summaries") or [])}
    classified_ids = rt_live_ids | rt_const_ids | port_acc_ids
    dropped_inv = [a for a in inv_accs if a.id not in classified_ids]
    checks.append(
        _check_dto(
            check_id="portfolio_account_coverage",
            pillar="portfolio",
            title="Portfolio Account Coverage (Zero Dropped Accounts)",
            status="pass" if not dropped_inv else "fail",
            detail=(
                f"All {len(inv_accs)} active investment/retirement/529/HSA account(s) explicitly classified."
                if not dropped_inv
                else f"Silently dropped investment account(s): {[a.name for a in dropped_inv]}"
            ),
            expected_minor=len(inv_accs),
            actual_minor=len(inv_accs) - len(dropped_inv),
            remediation="Ensure all investment/529/HSA accounts are classified as live_holdings or constant_untracked."
            if dropped_inv
            else "",
        )
    )

    # 7. portfolio_holdings_vs_balance_coherence
    over_holdings = [
        a
        for a in inv_accs
        if holdings_sums.get(a.id, 0) > 100_000
        and int(a.current_balance_minor or 0) > 0
        and holdings_sums[a.id] * 100 > int(a.current_balance_minor) * 115
    ]
    unquoted_const = [a for a in inv_accs if holdings_sums.get(a.id, 0) == 0 and int(a.current_balance_minor or 0) > 0]
    if over_holdings:
        coh_status = "fail"
        coh_detail = f"Holdings exceed 1.15x balance on {[a.name for a in over_holdings]}."
        coh_rem = "Remove stale/duplicate holdings or refresh account balance from latest statement."
    elif unquoted_const:
        coh_status = "warn"
        coh_detail = f"{len(unquoted_const)} constant-value account(s) without granular holdings: {[a.name for a in unquoted_const]}."
        coh_rem = "Upload latest PDF/CSV/XLSX statement for granular holdings tracking."
    else:
        coh_status = "pass"
        coh_detail = "All investment account holdings align coherently with account balances."
        coh_rem = ""
    checks.append(
        _check_dto(
            check_id="portfolio_holdings_vs_balance_coherence",
            pillar="portfolio",
            title="Holdings vs Account Balance Coherence",
            status=coh_status,
            detail=coh_detail,
            expected_minor=sum(int(a.current_balance_minor or 0) for a in over_holdings) if over_holdings else None,
            actual_minor=sum(holdings_sums.get(a.id, 0) for a in over_holdings) if over_holdings else None,
            remediation=coh_rem,
        )
    )

    # 7b. portfolio_no_misplaced_529_holdings
    from sqlalchemy import select as sa_select
    from app.db.models import Holding, Security
    from app.services.portfolio_math import _is_misplaced_my529_holding

    misplaced_529: list[str] = []
    if acc_ids:
        acc_by_id = {a.id: a for a in accounts}
        for h_row, sec_row in db.execute(
            sa_select(Holding, Security).join(Security, Holding.security_id == Security.id).where(Holding.account_id.in_(acc_ids))
        ).all():
            acc_obj = acc_by_id.get(h_row.account_id)
            if acc_obj is not None and _is_misplaced_my529_holding(acc_obj, sec_row.symbol, sec_row.name):
                misplaced_529.append(f"{acc_obj.name}:{sec_row.symbol}")
    checks.append(
        _check_dto(
            check_id="portfolio_no_misplaced_529_holdings",
            pillar="portfolio",
            title="No Misplaced 529 Holdings on Non-Education Accounts",
            status="pass" if not misplaced_529 else "fail",
            detail=(
                "Zero MY529-* holdings appear on non-education accounts."
                if not misplaced_529
                else f"Misplaced 529 holdings found: {misplaced_529}"
            ),
            expected_minor=0,
            actual_minor=len(misplaced_529),
            remediation="Re-link my529 statement to the 529 education account to purge stale holdings."
            if misplaced_529
            else "",
        )
    )

    # 8. cashflow_sankey_conservation
    cf = compute_cashflow_summary(db, ctx, scope, month=target_month)
    sankey_links = cf.get("sankey_links") or []
    sankey_nodes = {n["id"]: n for n in (cf.get("sankey_nodes") or [])}
    if "hub-cash-pool" in sankey_nodes:
        hub_id = "hub-cash-pool"
    else:
        hub_id = "hub-income"
    hub_in = sum(int(lnk["amount_minor"]) for lnk in sankey_links if lnk["target"] == hub_id)
    hub_out = sum(int(lnk["amount_minor"]) for lnk in sankey_links if lnk["source"] == hub_id)
    sankey_ok = (not sankey_links) or (hub_in == hub_out)
    checks.append(
        _check_dto(
            check_id="cashflow_sankey_conservation",
            pillar="cashflow",
            title="Cashflow Sankey Hub Conservation",
            status="pass" if sankey_ok else "fail",
            detail=(
                f"Sankey hub '{hub_id}' inflows ({hub_in}) == outflows ({hub_out})."
                if sankey_ok
                else f"Sankey hub '{hub_id}' conservation broken: inflows={hub_in} != outflows={hub_out}."
            ),
            expected_minor=hub_in,
            actual_minor=hub_out,
            remediation="Inspect cashflow Sankey hub link balancing in portfolio_math.py." if not sankey_ok else "",
        )
    )

    # 9. cashflow_cross_surface_expense_parity
    flex = get_flex_budget(db, ctx, scope, target_month, period="monthly")
    cf_exp = int(cf["expense_minor"])
    flex_exp = int(flex["total_spent_minor"])
    exp_ok = cf_exp == flex_exp
    checks.append(
        _check_dto(
            check_id="cashflow_cross_surface_expense_parity",
            pillar="cashflow",
            title="Cashflow vs Flex Budget Expense Parity",
            status="pass" if exp_ok else "fail",
            detail=(
                f"Cashflow Sankey expenses ({cf_exp}) == Flex Budget expenses ({flex_exp}) for {target_month}."
                if exp_ok
                else f"Expense mismatch for {target_month}: Cashflow={cf_exp}, FlexBudget={flex_exp}."
            ),
            expected_minor=cf_exp,
            actual_minor=flex_exp,
            remediation="Ensure Cashflow and Flex Budget apply identical transfer/exclusion filters." if not exp_ok else "",
        )
    )

    # 10. cashflow_model_identity
    model = get_cashflow_model(db, ctx, scope)
    msum = model["summary"]
    m_inc = int(msum["monthly_income_minor"])
    m_exp = (
        int(msum["monthly_fixed_minor"])
        + int(msum["monthly_everyday_typical_minor"])
        + int(msum["monthly_sporadic_minor"])
    )
    m_unalloc = int(msum["monthly_unallocated_cash_minor"])
    total_pretax_ded = sum(int(i["pretax_deductions_monthly_minor"]) for i in model.get("income_streams") or [])
    allocs = model.get("investment_allocations") or []
    payroll_pretax = sum(int(a["monthly_amount_minor"]) for a in allocs if a.get("source") == "payroll_pretax")
    unsub_pretax = max(0, payroll_pretax - total_pretax_ded)
    non_pretax_emp = sum(
        int(a["monthly_amount_minor"]) for a in allocs if a.get("source") not in ("employer_match", "payroll_pretax")
    )
    surplus_invested = non_pretax_emp + unsub_pretax
    model_rhs = m_exp + surplus_invested + m_unalloc
    model_ok = m_inc == model_rhs
    checks.append(
        _check_dto(
            check_id="cashflow_model_identity",
            pillar="cashflow",
            title="Cashflow Model Conservation Identity",
            status="pass" if model_ok else "fail",
            detail=(
                f"Net Take-Home ({m_inc}) == Expenses ({m_exp}) + Employee Invested ({surplus_invested}) + Unallocated ({m_unalloc})."
                if model_ok
                else f"Cashflow model identity mismatch: take_home={m_inc} != rhs={model_rhs}."
            ),
            expected_minor=m_inc,
            actual_minor=model_rhs,
            remediation="Verify _compute_response math in cashflow_service.py." if not model_ok else "",
        )
    )

    # 11. cashflow_529_not_expense
    streams = get_recurring_streams(db, ctx, scope=scope)
    outflows = streams.get("outflows") or []

    def _is_529_outflow_dto(o: dict[str, Any]) -> bool:
        text = (
            f"{o.get('merchant_name') or ''} {o.get('merchant') or ''} "
            f"{o.get('name') or ''} {o.get('description') or ''}"
        ).lower()
        if any(t in text for t in ("tuition", "preschool", "daycare", "school", "childcare")):
            return False
        return any(tok in text for tok in ("my529", "utah ed", "utah educ", "uesp")) or bool(
            re.search(r"\b529\b", text)
        )

    leaked_529 = [o for o in outflows if _is_529_outflow_dto(o)]
    checks.append(
        _check_dto(
            check_id="cashflow_529_not_expense",
            pillar="cashflow",
            title="529 Contributions Excluded from Recurring Expenses",
            status="pass" if not leaked_529 else "fail",
            detail=(
                "Zero my529 / 529 contributions appear in Recurring Expenses."
                if not leaked_529
                else f"529 transfer(s) leaked into Recurring Expenses: {[o.get('merchant_name') or o.get('merchant') or o.get('name') for o in leaked_529]}"
            ),
            expected_minor=0,
            actual_minor=len(leaked_529),
            remediation="Mark 529 funding outflows as internal transfers / Investment Contribution."
            if leaked_529
            else "",
        )
    )

    # 12. goals_irs_per_participant_bounds
    goals_res = get_annual_goals(db, ctx, today.year, scope=scope)
    violations: list[str] = []
    for g in goals_res.get("goals") or []:
        if g.get("key") not in ("401k_pretax", "mega_backdoor"):
            continue
        for mb in g.get("member_breakdown") or []:
            age = int(mb.get("age") or 35)
            lim_402g, lim_415c, _lim_ira = _irs_401k_limits_for_age(age)
            cap = lim_402g if g.get("key") == "401k_pretax" else lim_415c
            if int(mb.get("limit_minor") or 0) > cap:
                violations.append(f"{mb.get('display_name')}:{g.get('key')}={mb.get('limit_minor')}>{cap}")
    checks.append(
        _check_dto(
            check_id="goals_irs_per_participant_bounds",
            pillar="goals",
            title="Per-Participant IRS 402(g)/415(c) Statutory Bounds",
            status="pass" if not violations else "fail",
            detail=(
                "All participants' 401(k) & Mega Backdoor targets are within age-adjusted IRS statutory caps."
                if not violations
                else f"IRS cap violations: {violations}"
            ),
            expected_minor=0,
            actual_minor=len(violations),
            remediation="Enforce per-participant _irs_401k_limits_for_age bounds in planning_service.py."
            if violations
            else "",
        )
    )

    # 13. tax_accounting_identities
    from sqlalchemy import and_ as sa_and
    from app.db.models import PaystubSnapshot, ProjectionMilestone, User
    from app.services.finance_invariants import (
        validate_cashflow_summary_invariants,
        validate_filed_tax_return_invariants,
        validate_forecast_invariants,
        validate_monte_carlo_invariants,
        validate_paystub_sanity,
        validate_tax_estimate_invariants,
    )
    from app.services.projection_service import compute_monte_carlo_forecast, simulate_forecast
    from app.services.tax_service import compute_tax_estimate, list_filed_tax_returns

    tx_est = compute_tax_estimate(db, ctx, tax_year=today.year, scope=scope)
    tax_viols = validate_tax_estimate_invariants(tx_est)
    checks.append(
        _check_dto(
            check_id="tax_accounting_identities",
            pillar="tax",
            title="Tax Accounting Identities & IRS Limit Consistency",
            status="pass" if not tax_viols else "fail",
            detail=(
                f"All tax accounting identities and IRS contribution limit checks passed for {today.year}."
                if not tax_viols
                else f"Tax invariant violations: {[v['code'] for v in tax_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(tax_viols),
            remediation="Inspect tax_service.py liability/withholding/utilization calculations." if tax_viols else "",
        )
    )

    # 14. tax_paystub_sanity
    stubs = list(
        db.scalars(
            sa_select(PaystubSnapshot).where(PaystubSnapshot.household_id == ctx.household_id)
        )
    )
    stub_viols: list[dict[str, Any]] = []
    for st in stubs:
        stub_viols.extend(
            validate_paystub_sanity(
                ytd_gross_minor=st.ytd_gross_minor,
                ytd_fed_withheld_minor=st.ytd_fed_withheld_minor,
                ytd_ca_withheld_minor=st.ytd_ca_withheld_minor,
                ytd_pretax_401k_minor=st.ytd_pretax_401k_minor,
                ytd_pretax_hsa_minor=st.ytd_pretax_hsa_minor,
                pay_periods_per_year=st.pay_periods_per_year,
                periods_elapsed=st.periods_elapsed,
            )
        )
    checks.append(
        _check_dto(
            check_id="tax_paystub_sanity",
            pillar="tax",
            title="Paystub YTD Accounting Sanity",
            status="pass" if not stub_viols else "fail",
            detail=(
                f"All {len(stubs)} paystub snapshot(s) passed YTD sanity bounds."
                if not stub_viols
                else f"Paystub sanity violations: {[v['code'] for v in stub_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(stub_viols),
            remediation="Re-upload or edit the affected paystub snapshot (check for hours-as-gross parse errors)."
            if stub_viols
            else "",
        )
    )

    # 15. cashflow_accounting_and_scaling
    cf_3m = compute_cashflow_summary(db, ctx, scope, month=target_month, months=3)
    cf_viols = validate_cashflow_summary_invariants(cf) + validate_cashflow_summary_invariants(cf_3m)
    scaling_err = ""
    if cf.get("income_source") == "plan" and cf_3m.get("income_source") == "plan":
        if int(cf_3m.get("income_minor") or 0) != int(cf.get("income_minor") or 0) * 3:
            scaling_err = f"Plan 3m income ({cf_3m.get('income_minor')}) != 3x 1m ({cf.get('income_minor')})."
    elif cf.get("income_source") == "ytd_paystubs" and cf_3m.get("income_source") == "ytd_paystubs":
        n1 = {n.get("label"): int(n.get("amount_minor") or 0) for n in (cf.get("sankey_nodes") or [])}
        n3 = {n.get("label"): int(n.get("amount_minor") or 0) for n in (cf_3m.get("sankey_nodes") or [])}
        for bkt in ("Salary & Payroll", "RSU / Equity Vesting", "Payroll Retirement & HSA"):
            if bkt in n1 and n3.get(bkt) != n1[bkt] * 3:
                scaling_err = f"W-2 bucket '{bkt}' 3m ({n3.get(bkt)}) != 3x 1m ({n1[bkt]})."
                break
    cf_scale_ok = (not cf_viols) and (not scaling_err)
    checks.append(
        _check_dto(
            check_id="cashflow_accounting_and_scaling",
            pillar="cashflow",
            title="Cashflow Accounting Identity & Multi-Month Scaling",
            status="pass" if cf_scale_ok else "fail",
            detail=(
                "1m and 3m cashflow summaries satisfy accounting identities and duration scaling."
                if cf_scale_ok
                else f"Cashflow invariant/scaling failure: {[v['code'] for v in cf_viols]} {scaling_err}".strip()
            ),
            expected_minor=0,
            actual_minor=len(cf_viols) + (1 if scaling_err else 0),
            remediation="Inspect cashflow_sankey.py and cashflow_plan.py scaling logic." if not cf_scale_ok else "",
        )
    )

    # 16. cashflow_coverage_integrity
    cov = cf.get("data_coverage") or {}
    earliest_cov = cov.get("earliest_valid_month")
    cov_warn = bool(earliest_cov and target_month < str(earliest_cov))
    checks.append(
        _check_dto(
            check_id="cashflow_coverage_integrity",
            pillar="cashflow",
            title="Cashflow Expense Coverage Bounds Integrity",
            status="warn" if cov_warn else "pass",
            detail=(
                f"Selected month {target_month} precedes earliest covered expense month {earliest_cov}."
                if cov_warn
                else (
                    f"Selected month {target_month} is within expense coverage (starts {earliest_cov})."
                    if earliest_cov
                    else "No expense history bounds constraint active."
                )
            ),
            expected_minor=0,
            actual_minor=1 if cov_warn else 0,
            remediation="Select a month on or after earliest_valid_month or import older bank history."
            if cov_warn
            else "",
        )
    )

    # 17. forecast_scenario_and_drip_monotonicity
    fc_low = simulate_forecast(db, ctx, scope, override_cashflow_scenario="low", override_use_cashflow_savings=True)
    fc_typ = simulate_forecast(db, ctx, scope, override_cashflow_scenario="typical", override_use_cashflow_savings=True)
    fc_high = simulate_forecast(db, ctx, scope, override_cashflow_scenario="high", override_use_cashflow_savings=True)
    fc_drip_off = simulate_forecast(db, ctx, scope, reinvest_dividends=False)
    fc_drip_on = simulate_forecast(db, ctx, scope, reinvest_dividends=True)

    end_low = int(fc_low["ending_nominal_net_worth_minor"])
    end_typ = int(fc_typ["ending_nominal_net_worth_minor"])
    end_high = int(fc_high["ending_nominal_net_worth_minor"])
    eff_sav = int((fc_typ.get("assumptions_summary") or {}).get("effective_monthly_savings_minor") or 0)
    scen_ok = (end_low < end_typ < end_high) if eff_sav > 0 else (end_low <= end_typ <= end_high)

    end_off = int(fc_drip_off["ending_nominal_net_worth_minor"])
    end_on = int(fc_drip_on["ending_nominal_net_worth_minor"])
    start_nw_fc = int(fc_drip_on.get("starting_net_worth_minor") or 0)
    div_y_bps = int((fc_drip_on.get("historical_10y_model") or {}).get("weighted_dividend_yield_bps") or 0)
    drip_ok = (end_off < end_on) if (start_nw_fc > 0 and div_y_bps > 0) else (end_off <= end_on)
    mono_ok = scen_ok and drip_ok
    checks.append(
        _check_dto(
            check_id="forecast_scenario_and_drip_monotonicity",
            pillar="forecast",
            title="Forecast Scenario Spread & DRIP Monotonicity",
            status="pass" if mono_ok else "fail",
            detail=(
                f"Scenarios monotonic (Low={end_low} <= Typ={end_typ} <= High={end_high}) and DRIP monotonic (Off={end_off} <= On={end_on})."
                if mono_ok
                else f"Monotonicity violation: Low={end_low}, Typ={end_typ}, High={end_high}, DRIP_Off={end_off}, DRIP_On={end_on}."
            ),
            expected_minor=end_on,
            actual_minor=end_off,
            remediation="Inspect scenario spread and DRIP compounding logic in projection_service.py." if not mono_ok else "",
        )
    )

    # 18. forecast_milestone_w2_shutoff
    ms_rows = list(
        db.scalars(
            sa_select(ProjectionMilestone)
            .where(ProjectionMilestone.household_id == ctx.household_id)
            .order_by(ProjectionMilestone.target_year.asc())
        )
    )
    member_rows = list(
        db.scalars(
            sa_select(User).where(sa_and(User.household_id == ctx.household_id, User.disabled_at.is_(None)))
        )
    )
    fc_viols = validate_forecast_invariants(fc_drip_on, ms_rows, member_rows)
    checks.append(
        _check_dto(
            check_id="forecast_milestone_w2_shutoff",
            pillar="forecast",
            title="Forecast Milestone W-2 Shutoff & Inflation Invariants",
            status="pass" if not fc_viols else "fail",
            detail=(
                "Forecast satisfies DRIP rate, milestone W-2 shutoff/pause, and real <= nominal invariants."
                if not fc_viols
                else f"Forecast invariant violations: {[v['code'] for v in fc_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(fc_viols),
            remediation="Inspect _compute_year_milestone_cashflow_state and inflation discounting in projection_service.py."
            if fc_viols
            else "",
        )
    )

    # 19 (20th total). forecast_monte_carlo_invariants
    mc_res = compute_monte_carlo_forecast(db, ctx, scope, years=20)
    mc_viols = validate_monte_carlo_invariants(mc_res)
    checks.append(
        _check_dto(
            check_id="forecast_monte_carlo_invariants",
            pillar="forecast",
            title="Monte Carlo Percentile Ordering & Target Bounds",
            status="pass" if not mc_viols else "fail",
            detail=(
                f"Monte Carlo ({mc_res.get('basis', 'real')} basis) satisfies P10<=P50<=P90, probability bounds, and positive target."
                if not mc_viols
                else f"Monte Carlo invariant violations: {[v['code'] for v in mc_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(mc_viols),
            remediation="Inspect _compute_monte_carlo_forecast_uncached in projection_service.py." if mc_viols else "",
        )
    )

    # 21. filed_tax_returns_invariants
    filed_returns_all = list_filed_tax_returns(db, ctx, scope=scope)
    fr_viols: list[dict[str, Any]] = []
    for fr_item in filed_returns_all:
        fr_viols.extend(
            validate_filed_tax_return_invariants(
                fr_item.get("actuals") or {},
                tax_year=int(fr_item.get("tax_year") or 0) or None,
            )
        )
    checks.append(
        _check_dto(
            check_id="filed_tax_returns_invariants",
            pillar="tax",
            title="Filed Tax Returns RSI Invariants",
            status="pass" if not fr_viols else "fail",
            detail=(
                f"All {len(filed_returns_all)} filed tax return(s) passed RSI wage/AGI, hierarchy, effective-rate, refund/owed, and safe-harbor invariants."
                if not fr_viols
                else f"Filed tax return invariant violations: {[v['code'] for v in fr_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(fr_viols),
            remediation="Re-parse filed tax return packets via tax_packet_parser.py (v3+ deduplicates multi-copy packets)."
            if fr_viols
            else "",
        )
    )

    # 22. historical_nw_and_growth_invariants
    from app.db.models import PortfolioStatement, TaxProfile
    from app.services.advisor_chat_service import build_financial_context_snapshot
    from app.services.analytics.portfolio import compute_portfolio_performance
    from app.services.finance_invariants import (
        collect_runtime_rsi_warnings,
        validate_future_projection_coherence,
        validate_historical_series_invariants,
        validate_ledger_and_credit_invariants,
        validate_vault_document_invariants,
    )
    from app.db.repository import get_account_split_bps
    from app.services.portfolio_math import attribute_minor

    port_perf = compute_portfolio_performance(db, ctx, scope)
    acc_map_for_gi = {a.id: a for a in accounts}
    gi_stmts = (
        list(
            db.scalars(
                sa_select(PortfolioStatement)
                .where(PortfolioStatement.account_id.in_(acc_ids))
                .order_by(PortfolioStatement.period_end.desc())
            )
        )
        if acc_ids
        else []
    )
    gi_beg = gi_contrib = gi_growth = gi_end = 0
    gi_dtos: list[dict[str, Any]] = []
    for st in gi_stmts:
        acc_obj = acc_map_for_gi[st.account_id]
        sbps = get_account_split_bps(db, acc_obj, ctx.user_id, scope)
        b_m = attribute_minor(st.beginning_value_minor, sbps)
        e_m = attribute_minor(st.ending_value_minor, sbps)
        c_m = attribute_minor(st.net_contributions_minor, sbps)
        g_m = e_m - b_m - c_m
        gi_beg += b_m
        gi_contrib += c_m
        gi_growth += g_m
        gi_end += e_m
        gi_dtos.append(
            {
                "id": st.id,
                "beginning_value_minor": st.beginning_value_minor,
                "net_contributions_minor": st.net_contributions_minor,
                "organic_growth_minor": st.organic_growth_minor,
                "ending_value_minor": st.ending_value_minor,
            }
        )
    growth_inflows_dto = {
        "total_beginning_value_minor": gi_beg,
        "total_net_contributions_minor": gi_contrib,
        "total_organic_growth_minor": gi_growth,
        "total_ending_value_minor": gi_end,
        "statements": gi_dtos,
    }
    hist_viols = validate_historical_series_invariants(
        nw_history,
        growth_inflows=growth_inflows_dto,
        performance=port_perf,
    )
    checks.append(
        _check_dto(
            check_id="historical_nw_and_growth_invariants",
            pillar="net_worth",
            title="Historical Net Worth & Portfolio Growth Invariants",
            status="pass" if not hist_viols else "fail",
            detail=(
                f"Historical NW series ({len(hist_pts)} pts), portfolio growth-inflows ({len(gi_stmts)} stmts), and performance bounds passed."
                if not hist_viols
                else f"Historical series invariant violations: {[v['code'] for v in hist_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(hist_viols),
            remediation="Inspect net_worth.py history series and portfolio growth-inflows/performance bounds."
            if hist_viols
            else "",
        )
    )

    # 23. vault_document_integrity_invariants
    vault_viols = validate_vault_document_invariants(db, ctx, scope=scope)
    vault_errors = [v for v in vault_viols if v.get("severity") != "warn"]
    vault_warns = [v for v in vault_viols if v.get("severity") == "warn"]
    vault_status = "fail" if vault_errors else ("warn" if vault_warns else "pass")
    checks.append(
        _check_dto(
            check_id="vault_document_integrity_invariants",
            pillar="vault",
            title="Vault Document Extraction, Chunking & Routing Integrity",
            status=vault_status,
            detail=(
                "All visible Vault documents are extracted, chunked, properly linked, and free of duplicate SHA-256 uploads."
                if not vault_viols
                else f"Vault integrity findings: {[v['code'] for v in vault_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(vault_viols),
            remediation="Re-analyze unindexed vault documents, fix orphan account links, or deduplicate identical uploads."
            if vault_viols
            else "",
        )
    )

    # 24. ledger_transactions_and_credit_invariants
    lc_viols = validate_ledger_and_credit_invariants(db, ctx, scope=scope)
    checks.append(
        _check_dto(
            check_id="ledger_transactions_and_credit_invariants",
            pillar="ledger",
            title="Ledger Split Conservation, Dates & Credit/Liability Bounds",
            status="pass" if not lc_viols else "fail",
            detail=(
                "All split transactions conserve parent amounts, posted dates are valid, and credit/liability bounds hold."
                if not lc_viols
                else f"Ledger/credit invariant violations: {[v['code'] for v in lc_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(lc_viols),
            remediation="Repair split transaction sums, future posted dates, or out-of-range credit scores / liability APRs."
            if lc_viols
            else "",
        )
    )

    # 25. future_projection_coherence_invariants
    fc_horizon = int(fc_drip_on.get("horizon_years") or 20)
    mc_coherence = mc_res if int(mc_res.get("years") or 0) == fc_horizon else compute_monte_carlo_forecast(
        db, ctx, scope, years=fc_horizon
    )
    tax_prof_cur = db.scalar(
        sa_select(TaxProfile).where(
            sa_and(TaxProfile.household_id == ctx.household_id, TaxProfile.tax_year == today.year)
        )
    )
    prior_fr = next(
        (fr for fr in filed_returns_all if int(fr.get("tax_year") or 0) == today.year - 1),
        None,
    )
    fut_viols = validate_future_projection_coherence(
        fc_drip_on,
        mc=mc_coherence,
        annual_goals=goals_res,
        tax_profile=tax_prof_cur,
        prior_filed_return=prior_fr,
    )
    checks.append(
        _check_dto(
            check_id="future_projection_coherence_invariants",
            pillar="forecast",
            title="Future Forecast, Monte Carlo, Goals & Safe-Harbor Coherence",
            status="pass" if not fut_viols else "fail",
            detail=(
                "Forecast years, real/nominal discounting, Monte Carlo band alignment, milestones, annual goals, and multi-year safe harbor are coherent."
                if not fut_viols
                else f"Future projection coherence violations: {[v['code'] for v in fut_viols]}"
            ),
            expected_minor=0,
            actual_minor=len(fut_viols),
            remediation="Verify forecast/MC alignment, milestone hit years, annual goal remaining_minor, and prior-year tax safe harbor."
            if fut_viols
            else "",
        )
    )

    # 26. advisor_grounding_and_cross_year_invariants
    runtime_warns = collect_runtime_rsi_warnings(
        db,
        ctx,
        scope=scope,
        tax_est=tx_est,
        filed_hist=filed_returns_all,
        forecast=fc_drip_on,
        mc=mc_coherence,
    )
    ctx_text, _ctx_tags, _ctx_sources, _ctx_metrics = build_financial_context_snapshot(
        db,
        ctx,
        scope=scope,
        context_preset="all",
        query="financial health overview",
    )
    has_rsi_slice = "RSI Guardrails" in ctx_text
    adv_errors = [w for w in runtime_warns if w.get("severity") != "warn"]
    adv_warns = [w for w in runtime_warns if w.get("severity") == "warn"]
    if not has_rsi_slice or adv_errors:
        adv_status = "fail"
    elif adv_warns:
        adv_status = "warn"
    else:
        adv_status = "pass"
    checks.append(
        _check_dto(
            check_id="advisor_grounding_and_cross_year_invariants",
            pillar="advisor",
            title="Advisor Grounding & Runtime RSI Warning Gate",
            status=adv_status,
            detail=(
                "Advisor context includes RSI Guardrails slice with zero active invariant violations."
                if adv_status == "pass"
                else (
                    "Advisor context is missing the RSI Guardrails slice."
                    if not has_rsi_slice
                    else f"Advisor RSI guardrail flagged {len(runtime_warns)} active warning(s): {[w['code'] for w in runtime_warns[:6]]}"
                )
            ),
            expected_minor=0,
            actual_minor=len(runtime_warns) + (0 if has_rsi_slice else 1),
            remediation="Resolve active RSI invariant warnings before relying on affected Advisor metrics."
            if adv_status != "pass"
            else "",
        )
    )

    # 27. process_isolation_and_watchdog_invariants
    from app.routers.health import read_watchdog_telemetry

    wd = read_watchdog_telemetry()
    in_proc_pdfium = bool(wd.get("in_process_pdfium_loaded"))
    wd_supervised = bool(wd.get("supervised"))
    wd_restarts_1h = int(wd.get("restarts_last_hour") or 0)
    wd_hb_age = wd.get("heartbeat_age_seconds")
    if in_proc_pdfium:
        wd_status = "fail"
        wd_detail = "IN_PROCESS_PDFIUM_LOADED: pypdfium2 is loaded inside the parent server process."
        wd_rem = "Ensure all PDFium calls run exclusively inside spawn-isolated pdf_render_worker.py."
    elif wd_supervised and wd_restarts_1h > 3:
        wd_status = "warn"
        wd_detail = f"WATCHDOG_CRASH_LOOP: Watchdog recorded {wd_restarts_1h} restart(s) in the last hour."
        wd_rem = "Inspect recent_events in /api/v1/system/watchdog and server logs for recurring crash root cause."
    elif wd_supervised and wd_hb_age is not None and float(wd_hb_age) > 90.0:
        wd_status = "warn"
        wd_detail = f"WATCHDOG_STALE_HEARTBEAT: Watchdog heartbeat is {wd_hb_age}s old (> 90s)."
        wd_rem = "Verify scripts/fin_watchdog.py supervisor is running cleanly."
    else:
        wd_status = "pass"
        sup_lbl = "supervised" if wd_supervised else "unsupervised"
        wd_detail = f"Zero in-process PDFium loaded; server runtime healthy ({sup_lbl})."
        wd_rem = ""
    checks.append(
        _check_dto(
            check_id="process_isolation_and_watchdog_invariants",
            pillar="system",
            title="Process Isolation & Self-Healing Watchdog Invariants",
            status=wd_status,
            detail=wd_detail,
            expected_minor=0,
            actual_minor=1 if in_proc_pdfium else (wd_restarts_1h if wd_status == "warn" else 0),
            remediation=wd_rem,
        )
    )

    passed_count = sum(1 for c in checks if c["status"] == "pass")
    warn_count = sum(1 for c in checks if c["status"] == "warn")
    fail_count = sum(1 for c in checks if c["status"] == "fail")

    if fail_count > 0:
        overall_status = "fail"
    elif warn_count > 0:
        overall_status = "warn"
    else:
        overall_status = "pass"

    total_checks = len(checks)
    score_pct = float(
        (Decimal(passed_count) * Decimal("100") / Decimal(max(1, total_checks))).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_EVEN
        )
    )

    result = {
        "scope": scope,
        "month": target_month,
        "overall_status": overall_status,
        "score_pct": score_pct,
        "total_checks": total_checks,
        "passed_count": passed_count,
        "warn_count": warn_count,
        "fail_count": fail_count,
        "checks": checks,
        "run_at": datetime.now(UTC).isoformat(),
    }
    try:
        write_last_account_qa_summary(result)
    except Exception:
        pass
    return result


run_finance_audit = run_first_principles_audit


def _account_qa_state_path() -> Path:
    env_path = os.environ.get("FIN_ACCOUNT_QA_STATE_PATH", "").strip()
    if env_path:
        return Path(env_path).expanduser()
    return Path.home() / ".local" / "share" / "fin" / "last_account_qa.json"


def write_last_account_qa_summary(audit_result: dict[str, Any]) -> dict[str, Any]:
    """Atomically persist strictly zero-PII Account QA summary to FIN_ACCOUNT_QA_STATE_PATH."""
    from app.config import Settings

    non_pass = [
        {
            "check_id": str(c.get("id") or ""),
            "pillar": str(c.get("pillar") or ""),
            "status": str(c.get("status") or ""),
        }
        for c in (audit_result.get("checks") or [])
        if str(c.get("status") or "") != "pass"
    ]
    summary: dict[str, Any] = {
        "version": Settings().app_version,
        "ran_at": str(audit_result.get("run_at") or datetime.now(UTC).isoformat()),
        "overall_status": str(audit_result.get("overall_status") or "pass"),
        "total_checks": int(audit_result.get("total_checks") or 0),
        "passed_count": int(audit_result.get("passed_count") or 0),
        "warn_count": int(audit_result.get("warn_count") or 0),
        "fail_count": int(audit_result.get("fail_count") or 0),
        "non_pass_checks": non_pass,
    }
    path = _account_qa_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)
    return summary


def read_last_account_qa_summary() -> dict[str, Any] | None:
    """Read strictly zero-PII Account QA summary if present."""
    path = _account_qa_state_path()
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None
        return {
            "version": str(raw.get("version") or ""),
            "ran_at": str(raw.get("ran_at") or ""),
            "overall_status": str(raw.get("overall_status") or ""),
            "total_checks": int(raw.get("total_checks") or 0),
            "passed_count": int(raw.get("passed_count") or 0),
            "warn_count": int(raw.get("warn_count") or 0),
            "fail_count": int(raw.get("fail_count") or 0),
            "non_pass_checks": [
                {
                    "check_id": str(c.get("check_id") or ""),
                    "pillar": str(c.get("pillar") or ""),
                    "status": str(c.get("status") or ""),
                }
                for c in (raw.get("non_pass_checks") or [])
                if isinstance(c, dict)
            ],
        }
    except Exception:
        return None
