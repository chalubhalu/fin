"""RSI First-Principles Financial Invariants & Defense-in-Depth Validators (v3.17.0)."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def _violation(
    code: str,
    pillar: str,
    message: str,
    *,
    expected: Any,
    actual: Any,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "code": code,
        "pillar": pillar,
        "severity": severity,
        "message": message,
        "expected": expected,
        "actual": actual,
    }


def log_invariant_violations(pillar: str, violations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Log each runtime invariant violation without crashing user views and return violations."""
    for v in violations:
        logger.warning(
            "Finance invariant violation [%s/%s]: %s (expected=%r, actual=%r)",
            pillar,
            v.get("code"),
            v.get("message"),
            v.get("expected"),
            v.get("actual"),
        )
    return violations


def validate_paystub_sanity(
    *,
    ytd_gross_minor: int,
    ytd_fed_withheld_minor: int,
    ytd_ca_withheld_minor: int,
    ytd_pretax_401k_minor: int,
    ytd_pretax_hsa_minor: int,
    pay_periods_per_year: int,
    periods_elapsed: int,
) -> list[dict[str, Any]]:
    """Validate basic accounting sanity on a PaystubSnapshot to catch parser traps (e.g. hours-as-gross)."""
    violations: list[dict[str, Any]] = []
    gross = int(ytd_gross_minor or 0)
    fed = int(ytd_fed_withheld_minor or 0)
    state = int(ytd_ca_withheld_minor or 0)
    k401 = int(ytd_pretax_401k_minor or 0)
    hsa = int(ytd_pretax_hsa_minor or 0)
    ppy = max(1, int(pay_periods_per_year or 1))
    elapsed = int(periods_elapsed or 0)

    if gross > 0:
        if gross < fed + state:
            violations.append(
                _violation(
                    "PAYSTUB_WITHHOLDING_EXCEEDS_GROSS",
                    "tax",
                    "YTD federal + state withholding exceeds YTD gross pay.",
                    expected=f"gross >= {fed + state}",
                    actual=gross,
                )
            )
        if gross < k401 + hsa:
            violations.append(
                _violation(
                    "PAYSTUB_PRETAX_EXCEEDS_GROSS",
                    "tax",
                    "YTD pre-tax 401(k) + HSA exceeds YTD gross pay.",
                    expected=f"gross >= {k401 + hsa}",
                    actual=gross,
                )
            )

    if gross < 50_000 and (fed + state) > 50_000:
        violations.append(
            _violation(
                "PAYSTUB_SUSPICIOUS_LOW_GROSS",
                "tax",
                "YTD gross pay is suspiciously low (< $500) relative to tax withholding (> $500) — possible hours-as-gross parse error.",
                expected="gross >= 50000 when withholding > 50000",
                actual=gross,
            )
        )

    if elapsed > ppy * 2:
        violations.append(
            _violation(
                "PAYSTUB_PERIODS_OUT_OF_RANGE",
                "tax",
                "Paystub periods_elapsed exceeds 2x pay_periods_per_year.",
                expected=f"<= {ppy * 2}",
                actual=elapsed,
            )
        )

    return violations


def validate_tax_estimate_invariants(est: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate accounting identities, income hierarchy, breakdown sums, and IRS limit consistency on a tax estimate."""
    violations: list[dict[str, Any]] = []
    gross = int(est.get("annualized_gross_minor") or 0)
    agi = int(est.get("agi_minor") or 0)
    fed_taxable = int(est.get("fed_taxable_income_minor") or 0)
    fed_liab = int(est.get("fed_liability_minor") or 0)
    state_liab = int(est.get("state_liability_minor") or 0)
    total_liab = int(est.get("total_liability_minor") or 0)
    withheld = int(est.get("projected_total_withheld_minor") or 0)
    net_due = int(est.get("net_balance_due_minor") or 0)

    if total_liab != fed_liab + state_liab:
        violations.append(
            _violation(
                "TAX_TOTAL_LIABILITY_IDENTITY",
                "tax",
                "total_liability_minor != fed_liability_minor + state_liability_minor.",
                expected=fed_liab + state_liab,
                actual=total_liab,
            )
        )

    if est.get("tax_regime") == "us" and est.get("data_source") != "filed_return":
        if not (gross >= agi >= fed_taxable >= 0):
            violations.append(
                _violation(
                    "TAX_INCOME_HIERARCHY",
                    "tax",
                    "Expected annualized_gross_minor >= agi_minor >= fed_taxable_income_minor >= 0.",
                    expected=f"{gross} >= {agi} >= {fed_taxable} >= 0",
                    actual=(gross, agi, fed_taxable),
                )
            )
        if net_due != total_liab - withheld:
            violations.append(
                _violation(
                    "TAX_BALANCE_DUE_IDENTITY",
                    "tax",
                    "net_balance_due_minor != total_liability_minor - projected_total_withheld_minor.",
                    expected=total_liab - withheld,
                    actual=net_due,
                )
            )

    bd = est.get("income_breakdown")
    if (
        isinstance(bd, dict)
        and bd.get("included_paystubs")
        and est.get("data_source") != "filed_return"
    ):
        inc_sum = sum(int(p.get("counted_gross_minor") or 0) for p in bd["included_paystubs"])
        other_inc = int(bd.get("other_income_minor") or 0)
        if inc_sum + other_inc != gross:
            violations.append(
                _violation(
                    "TAX_BREAKDOWN_SUM_MISMATCH",
                    "tax",
                    "Sum of included paystubs counted_gross_minor + other_income_minor != annualized_gross_minor.",
                    expected=gross,
                    actual=inc_sum + other_inc,
                )
            )

    util = est.get("tax_advantaged_utilization")
    if isinstance(util, dict):
        for pu in util.get("per_partner") or []:
            ee = int(pu.get("ee_401k_minor") or 0)
            ee_lim = int(pu.get("ee_401k_limit_minor") or 0)
            ee_rem = int(pu.get("ee_401k_remaining_minor") or 0)
            ee_maxed = bool(pu.get("ee_401k_maxed"))
            if ee_rem != max(0, ee_lim - ee) or ee_maxed != (ee >= ee_lim):
                violations.append(
                    _violation(
                        "TAX_ADV_401K_LIMIT_CONSISTENCY",
                        "tax",
                        f"401(k) EE remaining/maxed mismatch for {pu.get('partner_name')}.",
                        expected=(max(0, ee_lim - ee), ee >= ee_lim),
                        actual=(ee_rem, ee_maxed),
                    )
                )
            c_tot = int(pu.get("total_415c_minor") or 0)
            c_lim = int(pu.get("limit_415c_minor") or 0)
            c_rem = int(pu.get("remaining_415c_minor") or 0)
            c_maxed = bool(pu.get("maxed_415c"))
            if c_rem != max(0, c_lim - c_tot) or c_maxed != (c_tot >= c_lim):
                violations.append(
                    _violation(
                        "TAX_ADV_415C_LIMIT_CONSISTENCY",
                        "tax",
                        f"415(c) total remaining/maxed mismatch for {pu.get('partner_name')}.",
                        expected=(max(0, c_lim - c_tot), c_tot >= c_lim),
                        actual=(c_rem, c_maxed),
                    )
                )
        hh_hsa = util.get("household_hsa")
        if isinstance(hh_hsa, dict):
            h_tot = int(hh_hsa.get("total_hsa_minor") or 0)
            h_lim = int(hh_hsa.get("hsa_limit_minor") or 0)
            h_rem = int(hh_hsa.get("hsa_remaining_minor") or 0)
            h_maxed = bool(hh_hsa.get("hsa_maxed"))
            if h_rem != max(0, h_lim - h_tot) or h_maxed != (h_tot >= h_lim):
                violations.append(
                    _violation(
                        "TAX_ADV_HSA_LIMIT_CONSISTENCY",
                        "tax",
                        "Household HSA remaining/maxed mismatch.",
                        expected=(max(0, h_lim - h_tot), h_tot >= h_lim),
                        actual=(h_rem, h_maxed),
                    )
                )

    return violations


def validate_cashflow_summary_invariants(summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate cashflow accounting identity, non-negativity, period_months, and date window."""
    violations: list[dict[str, Any]] = []
    inc = int(summary.get("income_minor") or 0)
    exp = int(summary.get("expense_minor") or 0)
    net = int(summary.get("net_cashflow_minor") or 0)

    if inc - exp != net:
        violations.append(
            _violation(
                "CASHFLOW_NET_IDENTITY",
                "cashflow",
                "income_minor - expense_minor != net_cashflow_minor.",
                expected=inc - exp,
                actual=net,
            )
        )
    if inc < 0 or exp < 0:
        violations.append(
            _violation(
                "CASHFLOW_NON_NEGATIVE_TOTALS",
                "cashflow",
                "income_minor and expense_minor must be non-negative.",
                expected=">= 0",
                actual=(inc, exp),
            )
        )
    pm = summary.get("period_months")
    if pm is not None and int(pm) < 1:
        violations.append(
            _violation(
                "CASHFLOW_INVALID_PERIOD_MONTHS",
                "cashflow",
                "period_months must be >= 1.",
                expected=">= 1",
                actual=pm,
            )
        )
    p_start = summary.get("period_start")
    p_end = summary.get("period_end")
    if p_start and p_end and str(p_start) > str(p_end):
        violations.append(
            _violation(
                "CASHFLOW_INVALID_DATE_WINDOW",
                "cashflow",
                "period_start must be <= period_end.",
                expected=f"{p_start} <= {p_end}",
                actual=(p_start, p_end),
            )
        )

    return violations


def validate_forecast_invariants(
    forecast: dict[str, Any],
    milestones: list[Any],
    members: list[Any],
) -> list[dict[str, Any]]:
    """Validate DRIP effective compounding rate, milestone W-2 shutoff/pause, and real <= nominal inflation discounting."""
    violations: list[dict[str, Any]] = []
    assump = forecast.get("assumptions_summary") or {}
    hist = forecast.get("historical_10y_model") or {}
    reinvest = forecast.get("reinvest_dividends")
    eff_comp = assump.get("effective_compounding_return_bps")
    eff_unif = forecast.get("effective_unified_return_bps")

    if reinvest is not None and eff_comp is not None and eff_unif is not None:
        div_yield = max(0, int(hist.get("weighted_dividend_yield_bps") or 0))
        expected_comp = int(eff_unif) if bool(reinvest) else max(0, int(eff_unif) - div_yield)
        if int(eff_comp) != expected_comp:
            violations.append(
                _violation(
                    "FORECAST_DRIP_RATE_MISMATCH",
                    "forecast",
                    "effective_compounding_return_bps does not match reinvest_dividends & weighted_dividend_yield_bps.",
                    expected=expected_comp,
                    actual=int(eff_comp),
                )
            )

    points = forecast.get("points") or []
    base_year = int(forecast.get("base_year") or 0)
    inflation_bps = int(forecast.get("inflation_bps") or 0)

    for m in milestones:
        cat = (getattr(m, "category", None) or "").strip().lower()
        person = (getattr(m, "linked_person_name", None) or "").strip()
        target_yr = int(getattr(m, "target_year", 0) or 0)
        is_household = (not person) or (len(members) <= 1)

        if cat == "retirement" and is_household:
            for pt in points:
                if int(pt.get("year") or 0) > target_yr:
                    if pt.get("w2_income_active") is not False or int(pt.get("w2_income_factor_bps") or 0) != 0:
                        violations.append(
                            _violation(
                                "FORECAST_RETIREMENT_W2_STILL_ACTIVE",
                                "forecast",
                                f"W-2 income remained active in {pt.get('year')} after household retirement in {target_yr}.",
                                expected=(False, 0),
                                actual=(pt.get("w2_income_active"), pt.get("w2_income_factor_bps")),
                            )
                        )
                        break
        elif cat == "sabbatical" and is_household:
            for pt in points:
                if int(pt.get("year") or 0) == target_yr:
                    if int(pt.get("w2_income_factor_bps") or 0) != 0:
                        violations.append(
                            _violation(
                                "FORECAST_SABBATICAL_NOT_PAUSED",
                                "forecast",
                                f"W-2 savings were not paused in sabbatical year {target_yr}.",
                                expected=0,
                                actual=pt.get("w2_income_factor_bps"),
                            )
                        )
                        break

    if inflation_bps > 0:
        for pt in points:
            yr = int(pt.get("year") or 0)
            nom = int(pt.get("nominal_net_worth_minor") or 0)
            real = int(pt.get("real_net_worth_minor") or 0)
            if yr > base_year and nom > 0 and real > nom:
                violations.append(
                    _violation(
                        "FORECAST_REAL_EXCEEDS_NOMINAL",
                        "forecast",
                        f"Real net worth ({real}) exceeds nominal net worth ({nom}) in {yr} with positive inflation ({inflation_bps} bps).",
                        expected=f"<= {nom}",
                        actual=real,
                    )
                )
                break

    return violations


def validate_monte_carlo_invariants(mc: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Monte Carlo percentile ordering, probability bounds, and positive target."""
    violations: list[dict[str, Any]] = []
    prob = int(mc.get("probability_of_success_bps") or 0)
    if prob < 0 or prob > 10000:
        violations.append(
            _violation(
                "MC_PROBABILITY_BOUNDS",
                "forecast",
                "Monte Carlo probability_of_success_bps must be within [0, 10000].",
                expected="0 <= bps <= 10000",
                actual=prob,
            )
        )
    target = int(mc.get("target_net_worth_minor") or 0)
    if target <= 0:
        violations.append(
            _violation(
                "MC_POSITIVE_TARGET",
                "forecast",
                "Monte Carlo target_net_worth_minor must be > 0.",
                expected="> 0",
                actual=target,
            )
        )
    fp10 = int(mc.get("final_p10_minor") or 0)
    fp50 = int(mc.get("final_p50_minor") or 0)
    fp90 = int(mc.get("final_p90_minor") or 0)
    if not (fp10 <= fp50 <= fp90):
        violations.append(
            _violation(
                "MC_PERCENTILE_ORDERING",
                "forecast",
                "Final Monte Carlo percentiles violate P10 <= P50 <= P90.",
                expected="p10 <= p50 <= p90",
                actual=(fp10, fp50, fp90),
            )
        )
    for b in mc.get("bands") or []:
        p10 = int(b.get("p10_minor") or 0)
        p25 = int(b.get("p25_minor") or 0)
        p50 = int(b.get("p50_minor") or 0)
        p75 = int(b.get("p75_minor") or 0)
        p90 = int(b.get("p90_minor") or 0)
        if not (p10 <= p25 <= p50 <= p75 <= p90):
            violations.append(
                _violation(
                    "MC_PERCENTILE_ORDERING",
                    "forecast",
                    f"Monte Carlo band in year {b.get('year')} violates P10 <= P25 <= P50 <= P75 <= P90.",
                    expected="p10 <= p25 <= p50 <= p75 <= p90",
                    actual=(p10, p25, p50, p75, p90),
                )
            )
            break
    return violations
