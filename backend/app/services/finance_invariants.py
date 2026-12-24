"""RSI First-Principles Financial Invariants & Defense-in-Depth Validators (v3.21.0)."""

from __future__ import annotations

import json
import logging
import math
from datetime import date, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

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


def validate_filed_tax_return_invariants(
    actuals: dict[str, Any],
    *,
    tax_year: int | None = None,
) -> list[dict[str, Any]]:
    """Validate RSI first-principles accounting invariants on a parsed filed tax return packet."""
    violations: list[dict[str, Any]] = []
    yr_tag = f" (TY {tax_year})" if tax_year else ""
    fed_wages = int(actuals.get("fed_wages_minor") or 0)
    fed_agi = int(actuals.get("fed_agi_minor") or 0)
    fed_taxable = int(actuals.get("fed_taxable_income_minor") or 0)
    fed_total_tax = int(actuals.get("fed_total_tax_minor") or 0)
    fed_refund = int(actuals.get("fed_refund_minor") or 0)
    fed_owed = int(actuals.get("fed_owed_minor") or 0)

    ca_agi = int(actuals.get("ca_agi_minor") or 0)
    ca_taxable = int(actuals.get("ca_taxable_income_minor") or 0)
    ca_total_tax = int(actuals.get("ca_total_tax_minor") or 0)
    ca_refund = int(actuals.get("ca_refund_minor") or 0)
    ca_owed = int(actuals.get("ca_owed_minor") or 0)

    sh_fed = int(actuals.get("safe_harbor_fed_110_minor") or 0)
    sh_ca = int(actuals.get("safe_harbor_ca_110_minor") or 0)

    if fed_wages > 0 and fed_agi > 0 and fed_wages > int(fed_agi * 1.35):
        violations.append(
            _violation(
                "FILED_RETURN_WAGES_EXCEED_AGI_ANOMALY",
                "tax",
                f"Filed return Federal wages ({fed_wages}) exceed 1.35x Federal AGI ({fed_agi}){yr_tag} — possible duplicate Form 1040/W-2 extraction.",
                expected=f"<= {int(fed_agi * 1.35)}",
                actual=fed_wages,
            )
        )

    if fed_agi > 0 and fed_taxable > 0 and not (fed_agi >= fed_taxable >= 0):
        violations.append(
            _violation(
                "FILED_RETURN_FED_HIERARCHY",
                "tax",
                f"Filed return Federal taxable income ({fed_taxable}) exceeds Federal AGI ({fed_agi}){yr_tag}.",
                expected=f"0 <= {fed_taxable} <= {fed_agi}",
                actual=(fed_agi, fed_taxable),
            )
        )
    elif fed_agi > 0 and fed_taxable > 0 and fed_agi == fed_taxable:
        violations.append(
            _violation(
                "FILED_RETURN_AGI_EQUALS_TAXABLE_ANOMALY",
                "tax",
                f"Filed return Federal AGI ({fed_agi}) exactly equals Federal taxable income ({fed_taxable}){yr_tag} — possible Form 1040 Line 15/Line 11 mis-extraction.",
                expected="fed_agi > fed_taxable (deduction > 0)",
                actual=(fed_agi, fed_taxable),
            )
        )

    if fed_agi > 0 and fed_total_tax > 0:
        fed_eff = fed_total_tax / float(fed_agi)
        if fed_eff <= 0.0 or fed_eff > 0.45:
            violations.append(
                _violation(
                    "FILED_RETURN_FED_EFFECTIVE_RATE_BOUNDS",
                    "tax",
                    f"Filed return Federal effective tax rate ({fed_eff * 100:.1f}%) is outside (0%, 45%]{yr_tag}.",
                    expected="0 < rate <= 0.45",
                    actual=round(fed_eff, 4),
                )
            )

    if ca_agi > 0 and ca_taxable > 0 and not (ca_agi >= ca_taxable >= 0):
        violations.append(
            _violation(
                "FILED_RETURN_CA_HIERARCHY",
                "tax",
                f"Filed return CA taxable income ({ca_taxable}) exceeds CA AGI ({ca_agi}){yr_tag}.",
                expected=f"0 <= {ca_taxable} <= {ca_agi}",
                actual=(ca_agi, ca_taxable),
            )
        )

    ca_denom = ca_agi if ca_agi > 0 else fed_agi
    if ca_denom > 0 and ca_total_tax > 0:
        ca_eff = ca_total_tax / float(ca_denom)
        if ca_eff <= 0.0 or ca_eff > 0.15:
            violations.append(
                _violation(
                    "FILED_RETURN_CA_EFFECTIVE_RATE_BOUNDS",
                    "tax",
                    f"Filed return CA effective tax rate ({ca_eff * 100:.1f}%) is outside (0%, 15%]{yr_tag}.",
                    expected="0 < rate <= 0.15",
                    actual=round(ca_eff, 4),
                )
            )
        if ca_denom >= 25_000_000 and ca_eff < 0.03:
            violations.append(
                _violation(
                    "FILED_RETURN_CA_IMPLAUSIBLY_LOW_TAX",
                    "tax",
                    f"CA effective tax rate ({ca_eff * 100:.2f}%) is implausibly low for high AGI{yr_tag} — possible Line 97/100 balance due mis-extracted as Line 64 Total Tax.",
                    expected="rate >= 0.03 for AGI >= $250,000",
                    actual=round(ca_eff, 4),
                )
            )

    if fed_total_tax > 0 and ca_total_tax > 0 and ca_total_tax == fed_total_tax:
        violations.append(
            _violation(
                "FILED_RETURN_CA_EQUALS_FED_TAX_ANOMALY",
                "tax",
                f"Filed return CA total tax ({ca_total_tax}) equals Federal total tax ({fed_total_tax}){yr_tag} — possible cover-page cross-form mis-extraction.",
                expected="ca_total_tax != fed_total_tax",
                actual=(fed_total_tax, ca_total_tax),
            )
        )

    if fed_total_tax >= 5_000_000 and ca_total_tax > 0 and ca_total_tax < int(fed_total_tax * 0.10):
        violations.append(
            _violation(
                "FILED_RETURN_CA_FED_RATIO_ANOMALY",
                "tax",
                f"CA total tax ({ca_total_tax}) is < 10% of Federal total tax ({fed_total_tax}){yr_tag} — possible balance-due / credit line mis-extracted as CA Total Tax.",
                expected=f"ca_total_tax >= {int(fed_total_tax * 0.10)}",
                actual=(fed_total_tax, ca_total_tax),
            )
        )

    if (fed_refund > 0 and fed_owed > 0) or (ca_refund > 0 and ca_owed > 0):
        violations.append(
            _violation(
                "FILED_RETURN_MUTUAL_EXCLUSION_REFUND_OWED",
                "tax",
                f"Filed return simultaneously reports positive refund and positive amount owed{yr_tag}.",
                expected="refund == 0 or owed == 0",
                actual={"fed": (fed_refund, fed_owed), "ca": (ca_refund, ca_owed)},
            )
        )

    if fed_total_tax > 0 and sh_fed > 0:
        exp_sh_fed = int(round(fed_total_tax * 1.10))
        if abs(sh_fed - exp_sh_fed) > 1:
            violations.append(
                _violation(
                    "FILED_RETURN_SAFE_HARBOR_IDENTITY",
                    "tax",
                    f"Federal 110% safe harbor ({sh_fed}) != 1.10 * fed_total_tax ({exp_sh_fed}){yr_tag}.",
                    expected=exp_sh_fed,
                    actual=sh_fed,
                )
            )

    if ca_total_tax > 0 and sh_ca > 0:
        exp_sh_ca = int(round(ca_total_tax * 1.10))
        if abs(sh_ca - exp_sh_ca) > 1:
            violations.append(
                _violation(
                    "FILED_RETURN_SAFE_HARBOR_IDENTITY",
                    "tax",
                    f"CA 110% safe harbor ({sh_ca}) != 1.10 * ca_total_tax ({exp_sh_ca}){yr_tag}.",
                    expected=exp_sh_ca,
                    actual=sh_ca,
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

    if est.get("tax_regime") == "us" and est.get("data_source") != "filed_return":
        # v3.23.0 Pro-Grade Tax Software Invariants (6 checks)
        ltcg_tax = est.get("fed_ltcg_tax_minor")
        pref_inc = est.get("preferential_income_minor")
        if ltcg_tax is not None and pref_inc is not None:
            pref_taxable = min(max(0, fed_taxable), max(0, int(pref_inc)))
            max_ltcg_tax = int(round(pref_taxable * 0.20)) + 1
            if int(ltcg_tax) < 0 or int(ltcg_tax) > max_ltcg_tax:
                violations.append(
                    _violation(
                        "TAX_LTCG_PREFERENTIAL_BOUND",
                        "tax",
                        f"Federal LTCG tax ({ltcg_tax}) exceeds 20% of preferential taxable income ({pref_taxable}).",
                        expected=f"0 <= tax <= {max_ltcg_tax}",
                        actual=int(ltcg_tax),
                    )
                )

        if "niit_minor" in est and "nii_minor" in est:
            from app.services.tax_tables import compute_niit, get_federal_tax_table

            ft = get_federal_tax_table(int(est.get("tax_year") or 2026))
            fs = str(est.get("filing_status") or "mfj")
            exp_niit = compute_niit(int(est["nii_minor"] or 0), agi, ft.niit_threshold_minor.get(fs, 0))
            if int(est["niit_minor"] or 0) != exp_niit:
                violations.append(
                    _violation(
                        "TAX_NIIT_FORMULA_IDENTITY",
                        "tax",
                        f"NIIT ({est['niit_minor']}) != 3.8% * min(NII, max(0, MAGI - threshold)) ({exp_niit}).",
                        expected=exp_niit,
                        actual=int(est["niit_minor"] or 0),
                    )
                )

        if "schedule_2_total_minor" in est and "niit_minor" in est:
            exp_s2 = int(est.get("niit_minor") or 0) + int(est.get("additional_medicare_minor") or 0)
            if int(est["schedule_2_total_minor"] or 0) != exp_s2:
                violations.append(
                    _violation(
                        "TAX_SCHEDULE2_TOTAL_IDENTITY",
                        "tax",
                        f"Schedule 2 total ({est['schedule_2_total_minor']}) != NIIT + Additional Medicare ({exp_s2}).",
                        expected=exp_s2,
                        actual=int(est["schedule_2_total_minor"] or 0),
                    )
                )

        ded_sum = est.get("deduction_summary")
        if isinstance(ded_sum, dict):
            s_cap = int(ded_sum.get("salt_cap_minor") or 0)
            s_ded = int(ded_sum.get("fed_salt_deductible_minor") or 0)
            if s_cap > 0 and s_ded > s_cap:
                violations.append(
                    _violation(
                        "TAX_SALT_CAP_BOUND",
                        "tax",
                        f"Federal deductible SALT ({s_ded}) exceeds OBBBA SALT cap ({s_cap}).",
                        expected=f"<= {s_cap}",
                        actual=s_ded,
                    )
                )

        f_sh = est.get("federal_safe_harbor")
        s_sh = est.get("state_safe_harbor")
        if isinstance(f_sh, dict) and isinstance(s_sh, dict):
            exp_sh_tgt = int(f_sh.get("target_minor") or 0) + int(s_sh.get("target_minor") or 0)
            exp_sh_gap = int(f_sh.get("gap_minor") or 0) + int(s_sh.get("gap_minor") or 0)
            if int(est.get("safe_harbor_target_minor") or 0) != exp_sh_tgt or int(est.get("safe_harbor_gap_minor") or 0) != exp_sh_gap:
                violations.append(
                    _violation(
                        "TAX_SAFE_HARBOR_SPLIT_IDENTITY",
                        "tax",
                        "Top-level safe_harbor_target/gap does not equal Federal + State split safe harbor sums.",
                        expected=(exp_sh_tgt, exp_sh_gap),
                        actual=(int(est.get("safe_harbor_target_minor") or 0), int(est.get("safe_harbor_gap_minor") or 0)),
                    )
                )

        mr = est.get("marginal_rates")
        if isinstance(mr, dict) and fed_taxable > 0:
            fed_eff_bps = int((est.get("federal") or {}).get("effective_rate_bps") or 0)
            fed_ord_marg_bps = int(mr.get("fed_ordinary_marginal_bps") or 0)
            if int(est.get("niit_minor") or 0) == 0 and int(est.get("additional_medicare_minor") or 0) == 0 and int(est.get("fed_ltcg_tax_minor") or 0) == 0:
                if fed_ord_marg_bps < fed_eff_bps:
                    violations.append(
                        _violation(
                            "TAX_MARGINAL_GE_EFFECTIVE",
                            "tax",
                            f"Federal ordinary marginal rate ({fed_ord_marg_bps} bps) is below effective rate ({fed_eff_bps} bps).",
                            expected=f">= {fed_eff_bps}",
                            actual=fed_ord_marg_bps,
                        )
                    )

    fr = est.get("filed_return")
    if isinstance(fr, dict) and isinstance(fr.get("actuals"), dict):
        violations.extend(
            validate_filed_tax_return_invariants(
                fr["actuals"],
                tax_year=int(fr.get("tax_year") or est.get("tax_year") or 0) or None,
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
        if forecast.get("benchmark_mode") == "spy" and hist.get("spy_dividend_yield_bps") is not None:
            div_yield = max(0, int(hist.get("spy_dividend_yield_bps") or 0))
        else:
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
    """Validate Monte Carlo percentile ordering, P90 spread identity, p90_strategies structure, and optional legacy bounds."""
    violations: list[dict[str, Any]] = []
    prob_raw = mc.get("probability_of_success_bps")
    if prob_raw is not None:
        prob = int(prob_raw)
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
    target_raw = mc.get("target_net_worth_minor")
    if target_raw is not None and int(target_raw) <= 0:
        violations.append(
            _violation(
                "MC_POSITIVE_TARGET",
                "forecast",
                "Monte Carlo target_net_worth_minor must be > 0.",
                expected="> 0",
                actual=int(target_raw),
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
    spread_raw = mc.get("p90_spread_minor")
    if spread_raw is not None:
        exp_spread = max(0, fp90 - fp50)
        if int(spread_raw) != exp_spread:
            violations.append(
                _violation(
                    "MC_P90_SPREAD_MISMATCH",
                    "forecast",
                    f"Monte Carlo p90_spread_minor ({spread_raw}) != final_p90_minor - final_p50_minor ({exp_spread}).",
                    expected=exp_spread,
                    actual=int(spread_raw),
                )
            )
    strats = mc.get("p90_strategies")
    if strats is not None:
        if not isinstance(strats, list) or len(strats) == 0:
            violations.append(
                _violation(
                    "MC_P90_STRATEGIES_EMPTY",
                    "forecast",
                    "Monte Carlo p90_strategies must be a non-empty list when present.",
                    expected="len >= 1",
                    actual=len(strats) if isinstance(strats, list) else type(strats).__name__,
                )
            )
        else:
            req_keys = ("id", "title", "category", "impact_label", "rationale", "advisor_prompt")
            for s in strats:
                if not isinstance(s, dict) or any(not str(s.get(k) or "").strip() for k in req_keys):
                    violations.append(
                        _violation(
                            "MC_P90_STRATEGY_MALFORMED",
                            "forecast",
                            "Monte Carlo p90_strategies item is missing required fields.",
                            expected=req_keys,
                            actual=list(s.keys()) if isinstance(s, dict) else type(s).__name__,
                        )
                    )
                    break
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


def _is_non_finite(val: Any) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, float):
        return math.isnan(val) or math.isinf(val)
    return False


def validate_historical_series_invariants(
    history: dict[str, Any] | None = None,
    *,
    growth_inflows: dict[str, Any] | None = None,
    performance: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Validate Check #22: Past historical Net Worth series, portfolio growth-inflows, and performance bounds."""
    violations: list[dict[str, Any]] = []

    if isinstance(history, dict):
        points = history.get("points") or []
        prev_date: str | None = None
        for idx, pt in enumerate(points):
            dt_str = str(pt.get("date") or "")
            if prev_date is not None and dt_str <= prev_date:
                violations.append(
                    _violation(
                        "HISTORY_NON_ASCENDING_DATES",
                        "history",
                        f"Net Worth history dates are not strictly ascending/unique at index {idx}: {dt_str!r} <= {prev_date!r}.",
                        expected=f"> {prev_date}",
                        actual=dt_str,
                    )
                )
                break
            prev_date = dt_str

            a_raw = pt.get("assets_minor")
            l_raw = pt.get("liabilities_minor")
            nw_raw = pt.get("net_worth_minor")
            if _is_non_finite(a_raw) or _is_non_finite(l_raw) or _is_non_finite(nw_raw):
                violations.append(
                    _violation(
                        "HISTORY_NON_FINITE_VALUE",
                        "history",
                        f"Non-finite (NaN/Inf) value in Net Worth history at {dt_str}.",
                        expected="finite numbers",
                        actual=(a_raw, l_raw, nw_raw),
                    )
                )
                break
            a_val = int(a_raw or 0)
            l_val = int(l_raw or 0)
            nw_val = int(nw_raw or 0)
            if a_val < 0:
                violations.append(
                    _violation(
                        "HISTORY_NEGATIVE_ASSETS",
                        "history",
                        f"Negative asset total ({a_val}) in Net Worth history at {dt_str}.",
                        expected=">= 0",
                        actual=a_val,
                    )
                )
                break
            if abs((a_val - l_val) - nw_val) > 1:
                violations.append(
                    _violation(
                        "HISTORY_ACCOUNTING_IDENTITY",
                        "history",
                        f"Net Worth history identity broken at {dt_str}: assets ({a_val}) - liabilities ({l_val}) != net_worth ({nw_val}).",
                        expected=a_val - l_val,
                        actual=nw_val,
                    )
                )
                break

    if isinstance(growth_inflows, dict):
        stmts = growth_inflows.get("statements") or []
        beg_raw = growth_inflows.get("total_beginning_value_minor", growth_inflows.get("beginning_value_minor"))
        contrib_raw = growth_inflows.get("total_net_contributions_minor", growth_inflows.get("net_contributions_minor"))
        growth_raw = growth_inflows.get("total_organic_growth_minor", growth_inflows.get("organic_growth_minor"))
        end_raw = growth_inflows.get("total_ending_value_minor", growth_inflows.get("ending_value_minor"))

        has_values = any(v is not None for v in (beg_raw, contrib_raw, growth_raw, end_raw))
        if has_values and (
            stmts
            or any(
                int(v or 0) != 0
                for v in (beg_raw, contrib_raw, growth_raw, end_raw)
                if not _is_non_finite(v)
            )
        ):
            if any(_is_non_finite(v) for v in (beg_raw, contrib_raw, growth_raw, end_raw)):
                violations.append(
                    _violation(
                        "GROWTH_INFLOWS_NON_FINITE",
                        "portfolio",
                        "Non-finite (NaN/Inf) value in portfolio growth-inflows.",
                        expected="finite numbers",
                        actual=(beg_raw, contrib_raw, growth_raw, end_raw),
                    )
                )
            else:
                beg = int(beg_raw or 0)
                contrib = int(contrib_raw or 0)
                growth = int(growth_raw or 0)
                end = int(end_raw or 0)
                if beg + contrib + growth != end:
                    violations.append(
                        _violation(
                            "GROWTH_INFLOWS_IDENTITY",
                            "portfolio",
                            f"Portfolio growth-inflows identity broken: beginning ({beg}) + net_contributions ({contrib}) + organic_growth ({growth}) != ending ({end}).",
                            expected=beg + contrib + growth,
                            actual=end,
                        )
                    )

        for st in stmts:
            if not isinstance(st, dict):
                continue
            sb = st.get("beginning_value_minor")
            sc = st.get("net_contributions_minor")
            sg = st.get("organic_growth_minor")
            se = st.get("ending_value_minor")
            if None not in (sb, sc, sg, se) and int(sb) + int(sc) + int(sg) != int(se):
                violations.append(
                    _violation(
                        "GROWTH_INFLOWS_IDENTITY",
                        "portfolio",
                        f"Portfolio statement {st.get('id') or st.get('period_end')} breaks beginning + contributions + organic_growth == ending.",
                        expected=int(sb) + int(sc) + int(sg),
                        actual=int(se),
                    )
                )
                break

    if isinstance(performance, dict):
        for key in ("twrr_bps", "xirr_bps", "unrealized_gain_bps", "dividend_yield_bps"):
            val = performance.get(key)
            if val is not None and _is_non_finite(val):
                violations.append(
                    _violation(
                        "PERFORMANCE_NON_FINITE_VALUE",
                        "portfolio",
                        f"Non-finite (NaN/Inf) value in portfolio performance field '{key}'.",
                        expected="finite number",
                        actual=val,
                    )
                )
        for key in ("twrr_bps", "xirr_bps"):
            val = performance.get(key)
            if val is not None and not _is_non_finite(val):
                ival = int(val)
                if ival < -9900 or ival > 50000:
                    violations.append(
                        _violation(
                            "PERFORMANCE_RETURN_BOUNDS",
                            "portfolio",
                            f"Portfolio performance '{key}' ({ival} bps) is outside [-9900, 50000] bps.",
                            expected="-9900 <= bps <= 50000",
                            actual=ival,
                        )
                    )
        div_y = performance.get("dividend_yield_bps")
        if div_y is not None and not _is_non_finite(div_y):
            idiv = int(div_y)
            if idiv < 0 or idiv > 2500:
                violations.append(
                    _violation(
                        "PERFORMANCE_DIVIDEND_YIELD_BOUNDS",
                        "portfolio",
                        f"Portfolio performance dividend_yield_bps ({idiv} bps) is outside [0, 2500] bps.",
                        expected="0 <= bps <= 2500",
                        actual=idiv,
                    )
                )

    return violations


_TEXT_EXTRACTABLE_EXTS = frozenset({
    ".pdf",
    ".csv",
    ".tsv",
    ".xlsx",
    ".docx",
    ".txt",
    ".md",
    ".json",
    ".html",
    ".ofx",
})


def validate_vault_document_invariants(
    db: Session,
    ctx: Any,
    scope: str = "household",
) -> list[dict[str, Any]]:
    """Validate Check #23: Vault document extraction, chunking, linked accounts, duplicate SHA-256, and tax return integrity."""
    from app.db.models import Account, DocumentChunk, VaultDocument

    violations: list[dict[str, Any]] = []
    if scope == "mine":
        cond = and_(VaultDocument.household_id == ctx.household_id, VaultDocument.owner_user_id == ctx.user_id)
    elif scope == "partner":
        cond = and_(
            VaultDocument.household_id == ctx.household_id,
            VaultDocument.owner_user_id != ctx.user_id,
            VaultDocument.visibility == "household",
        )
    else:
        cond = and_(
            VaultDocument.household_id == ctx.household_id,
            or_(VaultDocument.visibility == "household", VaultDocument.owner_user_id == ctx.user_id),
        )

    docs = list(db.scalars(select(VaultDocument).where(cond)))
    if not docs:
        return violations

    doc_ids = [d.id for d in docs]
    chunk_counts = {
        str(doc_id): int(cnt)
        for doc_id, cnt in db.execute(
            select(DocumentChunk.document_id, func.count(DocumentChunk.id))
            .where(DocumentChunk.document_id.in_(doc_ids))
            .group_by(DocumentChunk.document_id)
        ).all()
    }
    valid_account_ids = {
        str(aid)
        for aid in db.scalars(select(Account.id).where(Account.household_id == ctx.household_id))
    }

    sha_to_series: dict[str, set[str]] = {}
    current_year = date.today().year

    for doc in docs:
        ext = (doc.file_ext or "").strip().lower()
        has_raw = doc.raw_content is not None
        if ext in _TEXT_EXTRACTABLE_EXTS and has_raw:
            char_cnt = int(doc.raw_text_char_count or 0)
            c_cnt = chunk_counts.get(doc.id, 0)
            if char_cnt <= 0 or c_cnt < 1:
                violations.append(
                    _violation(
                        "VAULT_UNINDEXED_DOCUMENT",
                        "vault",
                        f"Vault document '{doc.title}' ({doc.filename}) has raw content but raw_text_char_count={char_cnt} and chunks={c_cnt}.",
                        expected="raw_text_char_count > 0 and chunks >= 1",
                        actual={"raw_text_char_count": char_cnt, "chunks": c_cnt, "document_id": doc.id},
                    )
                )

        summary_obj: dict[str, Any] = {}
        if doc.structured_summary_json:
            try:
                parsed = json.loads(doc.structured_summary_json)
                if isinstance(parsed, dict):
                    summary_obj = parsed
            except Exception:
                summary_obj = {}

        linked_acc_id = summary_obj.get("linked_account_id")
        if linked_acc_id and str(linked_acc_id) not in valid_account_ids:
            violations.append(
                _violation(
                    "VAULT_ORPHAN_LINKED_ACCOUNT",
                    "vault",
                    f"Vault document '{doc.title}' references nonexistent linked_account_id={linked_acc_id}.",
                    expected="existing household account_id",
                    actual=str(linked_acc_id),
                )
            )

        if doc.sha256:
            sha_to_series.setdefault(doc.sha256, set()).add(doc.series_key)

        if doc.category == "tax_returns":
            pkt = summary_obj.get("tax_packet") if isinstance(summary_obj.get("tax_packet"), dict) else {}
            ty_raw = summary_obj.get("tax_year") or pkt.get("tax_year")
            try:
                ty_int = int(ty_raw) if ty_raw is not None else 0
            except (TypeError, ValueError):
                ty_int = 0
            if ty_int < 2015 or ty_int > current_year:
                violations.append(
                    _violation(
                        "VAULT_TAX_RETURN_INVALID_YEAR",
                        "vault",
                        f"Tax return document '{doc.title}' has invalid or missing tax_year={ty_raw!r}.",
                        expected=f"2015 <= tax_year <= {current_year}",
                        actual=ty_raw,
                    )
                )
            pkt_warns = pkt.get("validation_warnings") if isinstance(pkt.get("validation_warnings"), list) else []
            if not pkt_warns and isinstance(pkt.get("tax_return_actuals"), dict):
                pkt_warns = validate_filed_tax_return_invariants(
                    pkt["tax_return_actuals"],
                    tax_year=ty_int or None,
                )
            if pkt_warns:
                violations.append(
                    _violation(
                        "VAULT_TAX_RETURN_VALIDATION_WARNINGS",
                        "vault",
                        f"Tax return document '{doc.title}' has {len(pkt_warns)} validation warning(s): {[w.get('code') for w in pkt_warns]}.",
                        expected=0,
                        actual=len(pkt_warns),
                    )
                )

    for sha, series_set in sha_to_series.items():
        if len(series_set) > 1:
            violations.append(
                _violation(
                    "VAULT_DUPLICATE_SHA256",
                    "vault",
                    f"Duplicate identical SHA-256 ({sha[:12]}...) uploaded across distinct series: {sorted(series_set)}.",
                    expected="1 series_key per sha256",
                    actual=sorted(series_set),
                    severity="warn",
                )
            )

    return violations


def validate_ledger_and_credit_invariants(
    db: Session,
    ctx: Any,
    scope: str = "household",
) -> list[dict[str, Any]]:
    """Validate Check #24: Split transaction sum conservation, no far-future posted dates, credit score & liability APR/term bounds."""
    from app.db.models import AccountLiabilityDetail, CreditScoreRecord, Transaction
    from app.db.repository import scoped_accounts_stmt

    violations: list[dict[str, Any]] = []
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_ids = [a.id for a in accounts]

    if acc_ids:
        # 1. Split transactions: sum(splits) == parent_amount
        child_rows = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.household_id == ctx.household_id,
                        Transaction.account_id.in_(acc_ids),
                        Transaction.parent_transaction_id.is_not(None),
                    )
                )
            )
        )
        if child_rows:
            sums_by_parent: dict[str, int] = {}
            for ch in child_rows:
                pid = str(ch.parent_transaction_id)
                sums_by_parent[pid] = sums_by_parent.get(pid, 0) + int(ch.amount_minor or 0)
            parents = {
                p.id: p
                for p in db.scalars(select(Transaction).where(Transaction.id.in_(list(sums_by_parent.keys()))))
            }
            for pid, child_sum in sums_by_parent.items():
                parent = parents.get(pid)
                if parent is None:
                    violations.append(
                        _violation(
                            "LEDGER_SPLIT_SUM_MISMATCH",
                            "ledger",
                            f"Orphan split children reference missing parent transaction {pid}.",
                            expected="existing parent transaction",
                            actual=pid,
                        )
                    )
                    break
                if child_sum != int(parent.amount_minor or 0):
                    violations.append(
                        _violation(
                            "LEDGER_SPLIT_SUM_MISMATCH",
                            "ledger",
                            f"Split children sum ({child_sum}) != parent transaction ({parent.id}) amount ({parent.amount_minor}).",
                            expected=int(parent.amount_minor or 0),
                            actual=child_sum,
                        )
                    )
                    break

        # 2. Far-future posted dates (> today + 7d)
        max_posted_date = date.today() + timedelta(days=7)
        future_tx = db.scalar(
            select(Transaction)
            .where(
                and_(
                    Transaction.household_id == ctx.household_id,
                    Transaction.account_id.in_(acc_ids),
                    Transaction.status == "posted",
                    Transaction.posted_date > max_posted_date,
                )
            )
            .limit(1)
        )
        if future_tx is not None:
            violations.append(
                _violation(
                    "LEDGER_FUTURE_POSTED_DATE",
                    "ledger",
                    f"Posted transaction {future_tx.id} has impossible future date {future_tx.posted_date.isoformat()} (> {max_posted_date.isoformat()}).",
                    expected=f"<= {max_posted_date.isoformat()}",
                    actual=future_tx.posted_date.isoformat(),
                )
            )

        # 4. Active liability accounts APR & remaining term bounds
        liab_acc_ids = [a.id for a in accounts if a.is_liability]
        if liab_acc_ids:
            liab_rows = list(
                db.scalars(
                    select(AccountLiabilityDetail).where(AccountLiabilityDetail.account_id.in_(liab_acc_ids))
                )
            )
            for liab in liab_rows:
                if liab.apr_bps is not None and (int(liab.apr_bps) < 0 or int(liab.apr_bps) > 5000):
                    violations.append(
                        _violation(
                            "LIABILITY_APR_OUT_OF_RANGE",
                            "credit",
                            f"Liability account {liab.account_id} has apr_bps={liab.apr_bps} outside [0, 5000] (0-50%).",
                            expected="0 <= apr_bps <= 5000",
                            actual=int(liab.apr_bps),
                        )
                    )
                rem_term = getattr(liab, "remaining_term_months", None)
                if rem_term is not None and int(rem_term) < 0:
                    violations.append(
                        _violation(
                            "LIABILITY_NEGATIVE_REMAINING_TERM",
                            "credit",
                            f"Liability account {liab.account_id} has negative remaining_term_months={rem_term}.",
                            expected=">= 0",
                            actual=int(rem_term),
                        )
                    )

    # 3. Credit scores bounds
    cs_stmt = select(CreditScoreRecord).where(CreditScoreRecord.household_id == ctx.household_id)
    if scope == "mine":
        cs_stmt = cs_stmt.where(CreditScoreRecord.user_id == ctx.user_id)
    elif scope == "partner":
        cs_stmt = cs_stmt.where(CreditScoreRecord.user_id != ctx.user_id)

    for cs in db.scalars(cs_stmt):
        score = int(cs.score or 0)
        if score < 300 or score > 850:
            violations.append(
                _violation(
                    "CREDIT_SCORE_OUT_OF_RANGE",
                    "credit",
                    f"Credit score {score} ({cs.bureau}) is outside [300, 850].",
                    expected="300 <= score <= 850",
                    actual=score,
                )
            )
        util_bps = int(cs.utilization_bps or 0)
        if util_bps < 0:
            violations.append(
                _violation(
                    "CREDIT_NEGATIVE_UTILIZATION",
                    "credit",
                    f"Credit utilization_bps ({util_bps}) is negative ({cs.bureau}).",
                    expected=">= 0",
                    actual=util_bps,
                )
            )
        ot_bps = int(cs.on_time_payment_bps or 0)
        if ot_bps < 0 or ot_bps > 10000:
            violations.append(
                _violation(
                    "CREDIT_ON_TIME_BOUNDS",
                    "credit",
                    f"Credit on_time_payment_bps ({ot_bps}) is outside [0, 10000] ({cs.bureau}).",
                    expected="0 <= bps <= 10000",
                    actual=ot_bps,
                )
            )

    return violations


def validate_future_projection_coherence(
    forecast: dict[str, Any],
    *,
    mc: dict[str, Any] | None = None,
    annual_goals: dict[str, Any] | None = None,
    tax_profile: Any | None = None,
    prior_filed_return: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Validate Check #25: Forecast contiguity, real vs nominal, Monte Carlo coherence, milestone/goal parity, and multi-year safe harbor continuity."""
    violations: list[dict[str, Any]] = []
    base_year = int(forecast.get("base_year") or 0)
    horizon = int(forecast.get("horizon_years") or 0)
    inflation_bps = int(forecast.get("inflation_bps") or 0)
    points = forecast.get("points") or []

    if points:
        expected_years = list(range(base_year, base_year + horizon + 1))
        actual_years = [int(pt.get("year") or 0) for pt in points]
        if actual_years != expected_years:
            violations.append(
                _violation(
                    "FORECAST_NON_CONTIGUOUS_YEARS",
                    "forecast",
                    f"Forecast years {actual_years[:3]}..{actual_years[-1] if actual_years else '?'} do not match contiguous [{base_year}..{base_year + horizon}].",
                    expected=f"{base_year}..{base_year + horizon} ({len(expected_years)} pts)",
                    actual=f"{len(actual_years)} pts",
                )
            )

        for pt in points:
            yr = int(pt.get("year") or 0)
            nom_raw = pt.get("nominal_net_worth_minor")
            real_raw = pt.get("real_net_worth_minor")
            if _is_non_finite(nom_raw) or _is_non_finite(real_raw):
                violations.append(
                    _violation(
                        "FORECAST_NON_FINITE_VALUE",
                        "forecast",
                        f"Non-finite (NaN/Inf) net worth in forecast year {yr}.",
                        expected="finite numbers",
                        actual=(nom_raw, real_raw),
                    )
                )
                break
            nom = int(nom_raw or 0)
            real = int(real_raw or 0)
            if inflation_bps > 0 and nom > 0 and real > nom:
                violations.append(
                    _violation(
                        "FORECAST_REAL_EXCEEDS_NOMINAL",
                        "forecast",
                        f"Real net worth ({real}) exceeds nominal net worth ({nom}) in year {yr} with inflation_bps={inflation_bps}.",
                        expected=f"<= {nom}",
                        actual=real,
                    )
                )
                break
            if inflation_bps == 0 and real != nom:
                violations.append(
                    _violation(
                        "FORECAST_ZERO_INFLATION_MISMATCH",
                        "forecast",
                        f"Real net worth ({real}) != nominal net worth ({nom}) in year {yr} with inflation_bps=0.",
                        expected=nom,
                        actual=real,
                    )
                )
                break

    if isinstance(mc, dict):
        fc_start = int(forecast.get("starting_net_worth_minor") or 0)
        mc_start = int(mc.get("starting_net_worth_minor") or 0)
        if mc_start != fc_start:
            violations.append(
                _violation(
                    "FORECAST_MC_START_NW_MISMATCH",
                    "forecast",
                    f"Monte Carlo starting_net_worth_minor ({mc_start}) != forecast ({fc_start}).",
                    expected=fc_start,
                    actual=mc_start,
                )
            )
        mc_years = int(mc.get("years") or 0)
        if mc_years != horizon:
            violations.append(
                _violation(
                    "FORECAST_MC_HORIZON_MISMATCH",
                    "forecast",
                    f"Monte Carlo years ({mc_years}) != forecast horizon_years ({horizon}).",
                    expected=horizon,
                    actual=mc_years,
                )
            )
        expected_basis = "real" if inflation_bps > 0 else "nominal"
        mc_basis = str(mc.get("basis") or "")
        if mc_basis != expected_basis:
            violations.append(
                _violation(
                    "FORECAST_MC_BASIS_MISMATCH",
                    "forecast",
                    f"Monte Carlo basis ({mc_basis!r}) != expected ({expected_basis!r}) for inflation_bps={inflation_bps}.",
                    expected=expected_basis,
                    actual=mc_basis,
                )
            )
        det_end = int(
            (
                forecast.get("ending_real_net_worth_minor")
                if expected_basis == "real"
                else forecast.get("ending_nominal_net_worth_minor")
            )
            or 0
        )
        p10 = int(mc.get("final_p10_minor") or 0)
        p90 = int(mc.get("final_p90_minor") or 0)
        vol_bps = int(mc.get("volatility_bps") or 0)
        if p90 > p10 and vol_bps > 0 and not (p10 <= det_end <= p90):
            violations.append(
                _violation(
                    "FORECAST_MC_DETERMINISTIC_OUTSIDE_BAND",
                    "forecast",
                    f"Deterministic ending {expected_basis} NW ({det_end}) lies outside Monte Carlo [P10={p10}, P90={p90}].",
                    expected=f"[{p10}, {p90}]",
                    actual=det_end,
                )
            )

    pt_by_year = {int(pt["year"]): pt for pt in points if pt.get("year") is not None}
    for ms in forecast.get("milestones_summary") or []:
        if not isinstance(ms, dict):
            continue
        hit_yr = ms.get("projected_hit_year")
        target = int(ms.get("target_amount_minor") or 0)
        if hit_yr is not None and int(hit_yr) in pt_by_year:
            yr_nom = int(pt_by_year[int(hit_yr)].get("nominal_net_worth_minor") or 0)
            if yr_nom < target:
                violations.append(
                    _violation(
                        "FORECAST_MILESTONE_HIT_YEAR_INCOHERENT",
                        "forecast",
                        f"Milestone '{ms.get('title')}' projected_hit_year={hit_yr} has nominal NW ({yr_nom}) < target ({target}).",
                        expected=f">= {target}",
                        actual=yr_nom,
                    )
                )

    if isinstance(annual_goals, dict):
        for g in annual_goals.get("goals") or []:
            if not isinstance(g, dict):
                continue
            tgt = int(g.get("target_minor") or 0)
            cur = int(g.get("contributed_minor", g.get("current_minor")) or 0)
            rem = int(g.get("remaining_minor") or 0)
            exp_rem = max(0, tgt - cur)
            if rem != exp_rem:
                violations.append(
                    _violation(
                        "GOAL_REMAINING_IDENTITY_MISMATCH",
                        "goals",
                        f"Annual goal '{g.get('title') or g.get('key')}' remaining_minor ({rem}) != max(0, target {tgt} - current {cur}).",
                        expected=exp_rem,
                        actual=rem,
                    )
                )

    if tax_profile is not None and isinstance(prior_filed_return, dict):
        actuals = (
            prior_filed_return.get("actuals")
            if isinstance(prior_filed_return.get("actuals"), dict)
            else prior_filed_return
        )
        prior_fed = int(actuals.get("fed_total_tax_minor") or 0)
        prior_ca = int(actuals.get("ca_total_tax_minor") or 0)
        prof_fed = int(getattr(tax_profile, "prior_year_fed_tax_minor", 0) or 0)
        prof_ca = int(getattr(tax_profile, "prior_year_ca_tax_minor", 0) or 0)
        if prior_fed > 0 and prof_fed != prior_fed:
            violations.append(
                _violation(
                    "TAX_SAFE_HARBOR_STALE_FED",
                    "tax",
                    f"TaxProfile prior_year_fed_tax_minor ({prof_fed}) does not match prior-year filed return fed_total_tax_minor ({prior_fed}).",
                    expected=prior_fed,
                    actual=prof_fed,
                )
            )
        if prior_ca > 0 and prof_ca != prior_ca:
            violations.append(
                _violation(
                    "TAX_SAFE_HARBOR_STALE_CA",
                    "tax",
                    f"TaxProfile prior_year_ca_tax_minor ({prof_ca}) does not match prior-year filed return ca_total_tax_minor ({prior_ca}).",
                    expected=prior_ca,
                    actual=prof_ca,
                )
            )

    return violations


def collect_runtime_rsi_warnings(
    db: Session,
    ctx: Any,
    scope: str = "household",
    *,
    tax_est: dict[str, Any] | None = None,
    filed_hist: list[dict[str, Any]] | None = None,
    forecast: dict[str, Any] | None = None,
    mc: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Aggregate active RSI invariant violations across Past, Vault, Present, and Future for Advisor guardrails & Check #26."""
    raw_warnings: list[dict[str, Any]] = []

    try:
        returns = filed_hist
        if returns is None:
            from app.services.tax_service import list_filed_tax_returns

            returns = list_filed_tax_returns(db, ctx, scope=scope)
        for fr in returns or []:
            if isinstance(fr, dict):
                raw_warnings.extend(
                    validate_filed_tax_return_invariants(
                        fr.get("actuals") or {},
                        tax_year=int(fr.get("tax_year") or 0) or None,
                    )
                )
    except Exception as exc:
        logger.debug("collect_runtime_rsi_warnings filed_returns skipped: %s", exc)

    try:
        raw_warnings.extend(validate_vault_document_invariants(db, ctx, scope=scope))
    except Exception as exc:
        logger.debug("collect_runtime_rsi_warnings vault skipped: %s", exc)

    if isinstance(tax_est, dict):
        try:
            raw_warnings.extend(validate_tax_estimate_invariants(tax_est))
        except Exception as exc:
            logger.debug("collect_runtime_rsi_warnings tax_est skipped: %s", exc)

    try:
        raw_warnings.extend(validate_ledger_and_credit_invariants(db, ctx, scope=scope))
    except Exception as exc:
        logger.debug("collect_runtime_rsi_warnings ledger_credit skipped: %s", exc)

    if isinstance(forecast, dict):
        try:
            raw_warnings.extend(validate_future_projection_coherence(forecast, mc=mc))
        except Exception as exc:
            logger.debug("collect_runtime_rsi_warnings forecast skipped: %s", exc)

    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for w in raw_warnings:
        key = (str(w.get("pillar") or ""), str(w.get("code") or ""), str(w.get("message") or ""))
        if key not in seen:
            seen.add(key)
            out.append(w)
    return out
