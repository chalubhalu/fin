"""Pro-Grade Tax Software Intelligence Core (v3.23.0): LTCG, NIIT, Schedule 2, OBBBA SALT, Split Safe Harbor, Cliff Radar, Form Trace & What-If Engine."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import PaystubSnapshot, VaultDocument
from app.db.repository import ScopeType, ViewerContext
from app.services.tax_tables import (
    FederalTaxTable,
    StateTaxRule,
    compute_ltcg_tax,
    compute_marginal_bracket_info,
    compute_niit,
    compute_progressive_tax,
    compute_salt_cap,
    compute_state_tax,
)


def _round_minor(val: Decimal) -> int:
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _bps(num: int, den: int) -> int:
    if den <= 0 or num <= 0:
        return 0
    return _round_minor(Decimal(num) * Decimal("10000") / Decimal(den))


def _fmt_usd(minor: int) -> str:
    sign = "-" if minor < 0 else ""
    return f"{sign}${abs(minor) / 100:,.0f}"


def _cliff_status(current: int, threshold: int) -> tuple[str, int]:
    if threshold <= 0:
        return "below", 0
    if current > threshold:
        return "triggered", 0
    headroom = threshold - current
    if headroom <= max(1_500_000, int(threshold * 0.12)):
        return "approaching", headroom
    return "below", headroom


def _build_quarterly_schedule(
    tax_year: int,
    state_code: str,
    fed_balance_due: int,
    state_balance_due: int,
) -> list[dict[str, Any]]:
    fed_rem = max(0, int(fed_balance_due))
    st_rem = max(0, int(state_balance_due))
    fed_weights = (Decimal("0.25"), Decimal("0.25"), Decimal("0.25"), Decimal("0.25"))
    st_weights = (
        (Decimal("0.30"), Decimal("0.40"), Decimal("0.00"), Decimal("0.30"))
        if state_code == "CA"
        else (Decimal("0.25"), Decimal("0.25"), Decimal("0.25"), Decimal("0.25"))
    )
    due_dates = (
        f"{tax_year}-04-15",
        f"{tax_year}-06-15",
        f"{tax_year}-09-15",
        f"{tax_year + 1}-01-15",
    )

    def _alloc(total: int, weights: tuple[Decimal, Decimal, Decimal, Decimal]) -> list[int]:
        if total <= 0:
            return [0, 0, 0, 0]
        parts = [_round_minor(Decimal(total) * w) for w in weights]
        diff = total - sum(parts)
        if diff != 0:
            # Adjust last non-zero quarter so sum(parts) == total exactly
            for i in range(3, -1, -1):
                if weights[i] > 0:
                    parts[i] += diff
                    break
        return parts

    fed_qs = _alloc(fed_rem, fed_weights)
    st_qs = _alloc(st_rem, st_weights)
    out: list[dict[str, Any]] = []
    for idx in range(4):
        out.append(
            {
                "quarter": f"Q{idx + 1}",
                "due_date": due_dates[idx],
                "fed_recommended_minor": fed_qs[idx],
                "state_recommended_minor": st_qs[idx],
                "recommended_payment_minor": fed_qs[idx] + st_qs[idx],
            }
        )
    return out


def evaluate_tax_core(
    *,
    tax_year: int,
    filing_status: str,
    state_code: str,
    fed_table: FederalTaxTable,
    state_rule: StateTaxRule,
    is_non_us: bool,
    hsa_nonconforming: bool,
    dependents_count: int,
    annual_w2_gross: int,
    base_other_income_minor: int,
    qualified_dividends_minor: int,
    long_term_cap_gains_minor: int,
    short_term_cap_gains_minor: int,
    interest_income_minor: int,
    capital_loss_carryover_minor: int,
    annual_401k: int,
    annual_hsa: int,
    annual_hsa_er_seed: int,
    annual_health_fsa: int,
    itemized_deductions_minor: int,
    mortgage_interest_minor: int,
    property_tax_minor: int,
    charitable_contributions_minor: int,
    proj_fed_withheld_base: int,
    proj_state_withheld: int,
    quarterly_payments_made_minor: int,
    ss_liability: int,
    medicare_base: int,
    annual_medicare_withheld: int,
    annual_ss_withheld: int,
    prof_prior_fed_tax: int,
    prof_prior_state_tax: int,
    prior_filed_return: dict[str, Any] | None,
    ytd_rsu_bonus_minor: int = 0,
    remaining_paychecks_est: int = 12,
    extra_ordinary_income_minor: int = 0,
) -> dict[str, Any]:
    """Pure integer-cent Federal + State + Schedule 2 + SALT + Safe Harbor + Planning Intelligence core."""
    q_divs = max(0, int(qualified_dividends_minor))
    ltcg = int(long_term_cap_gains_minor)
    stcg = int(short_term_cap_gains_minor)
    int_inc = max(0, int(interest_income_minor))
    cap_carry = max(0, int(capital_loss_carryover_minor))

    net_cap_gain = stcg + ltcg - cap_carry
    cap_loss_limit = 150_000 if filing_status == "mfs" else 300_000
    cap_loss_deduction = min(0, max(-cap_loss_limit, net_cap_gain))  # <= 0
    unused_cap_loss_carryover_minor = max(0, -net_cap_gain - cap_loss_limit)

    other_income_total = (
        max(0, int(base_other_income_minor))
        + max(0, int(extra_ordinary_income_minor))
        + q_divs
        + int_inc
        + max(0, net_cap_gain)
    )
    annualized_gross = max(0, int(annual_w2_gross)) + other_income_total
    pretax_fed = max(0, int(annual_401k)) + max(0, int(annual_hsa)) + max(0, int(annual_health_fsa))
    pretax_state = (max(0, int(annual_401k)) + max(0, int(annual_health_fsa))) if hsa_nonconforming else pretax_fed
    state_hsa_addback = max(0, int(annual_hsa_er_seed)) if hsa_nonconforming else 0

    fed_agi = max(0, annualized_gross - pretax_fed + cap_loss_deduction)
    state_agi = max(0, annualized_gross - pretax_state + state_hsa_addback + cap_loss_deduction)

    # FICA & Additional Medicare (Form 8959) computed BEFORE finalizing fed_liability
    if not is_non_us:
        medicare_liability = _round_minor(Decimal(max(0, medicare_base)) * Decimal("0.0145"))
        addl_med_thresh = fed_table.addl_medicare_threshold_minor[filing_status]
        addl_medicare_excess = max(0, max(0, medicare_base) - addl_med_thresh)
        additional_medicare = _round_minor(Decimal(addl_medicare_excess) * Decimal("0.009"))
        fica_total_liability = int(ss_liability) + medicare_liability + additional_medicare
        additional_medicare_withheld_credit_minor = (
            max(0, int(annual_medicare_withheld) - medicare_liability)
            if int(annual_medicare_withheld) > medicare_liability
            else 0
        )
    else:
        medicare_liability = 0
        additional_medicare = 0
        fica_total_liability = 0
        additional_medicare_withheld_credit_minor = 0

    fica_total_withheld = int(annual_ss_withheld) + int(annual_medicare_withheld)
    proj_fed_withheld = int(proj_fed_withheld_base) + additional_medicare_withheld_credit_minor

    # Structured Schedule A vs Standard Deduction (with OBBBA SALT phaseout)
    fed_std = 0 if is_non_us else int(fed_table.standard_deduction_minor[filing_status])
    state_std = 0 if is_non_us else int(state_rule.std_deduction_for(filing_status))
    has_structured_sched_a = any(
        int(v or 0) > 0 for v in (mortgage_interest_minor, property_tax_minor, charitable_contributions_minor)
    )
    salt_cap_minor = 0 if is_non_us else compute_salt_cap(filing_status, fed_agi, fed_table)
    raw_salt = max(0, int(proj_state_withheld)) + max(0, int(property_tax_minor))

    if is_non_us:
        fed_salt_deductible = 0
        salt_capped_loss = 0
        fed_itemized = 0
        state_itemized = 0
        fed_deduction = 0
        state_deduction = 0
    elif has_structured_sched_a:
        fed_salt_deductible = min(raw_salt, salt_cap_minor)
        salt_capped_loss = max(0, raw_salt - fed_salt_deductible)
        fed_itemized = (
            max(0, int(mortgage_interest_minor))
            + max(0, int(charitable_contributions_minor))
            + fed_salt_deductible
        )
        # Schedule CA / state Schedule A excludes state income tax from itemized deductions
        state_itemized = (
            max(0, int(mortgage_interest_minor))
            + max(0, int(property_tax_minor))
            + max(0, int(charitable_contributions_minor))
        )
        fed_deduction = max(fed_std, fed_itemized)
        state_deduction = max(state_std, state_itemized) if state_rule.allows_federal_itemized else state_std
    else:
        fed_salt_deductible = 0
        salt_capped_loss = 0
        fed_itemized = max(0, int(itemized_deductions_minor))
        state_itemized = fed_itemized
        fed_deduction = max(fed_std, fed_itemized)
        state_deduction = max(state_std, state_itemized) if state_rule.allows_federal_itemized else state_std

    fed_chosen_type = "itemized" if (not is_non_us and fed_itemized > fed_std) else "standard"
    state_chosen_type = (
        "itemized"
        if (not is_non_us and state_rule.allows_federal_itemized and state_itemized > state_std)
        else "standard"
    )
    deduction_summary = {
        "fed_standard_minor": fed_std,
        "fed_itemized_minor": fed_itemized,
        "fed_chosen_type": fed_chosen_type,
        "fed_deduction_minor": fed_deduction,
        "salt_cap_minor": salt_cap_minor,
        "fed_salt_deductible_minor": fed_salt_deductible,
        "salt_capped_loss_minor": salt_capped_loss,
        "state_standard_minor": state_std,
        "state_itemized_minor": state_itemized,
        "state_chosen_type": state_chosen_type,
        "itemizing_advantage_minor": max(0, fed_itemized - fed_std),
    }

    # Federal Tax (Regular + LTCG Worksheet + CTC + Schedule 2 [NIIT + Addl Medicare])
    nii_minor = q_divs + int_inc + max(0, net_cap_gain)
    preferential_income_minor = q_divs + max(0, min(max(0, ltcg), max(0, net_cap_gain)))
    ctc_credit_minor = 0

    if is_non_us:
        fed_taxable = 0
        ordinary_taxable = 0
        preferential_taxable = 0
        fed_regular_tax = 0
        fed_ltcg_tax = 0
        niit_minor = 0
        schedule_2_total_minor = 0
        fed_liability = 0
        state_taxable = 0
        state_liability = 0
    else:
        fed_taxable = max(0, fed_agi - fed_deduction)
        preferential_taxable = min(fed_taxable, max(0, preferential_income_minor))
        ordinary_taxable = max(0, fed_taxable - preferential_taxable)

        fed_regular_tax = compute_progressive_tax(ordinary_taxable, fed_table.brackets[filing_status])
        ltcg_brackets = fed_table.ltcg_brackets.get(filing_status) or []
        fed_ltcg_tax = compute_ltcg_tax(ordinary_taxable, preferential_taxable, ltcg_brackets)

        if dependents_count > 0:
            raw_ctc = int(dependents_count) * 200_000
            ctc_threshold = fed_table.ctc_phaseout_threshold_minor[filing_status]
            phaseout_excess = max(0, fed_agi - ctc_threshold)
            reduction = ((phaseout_excess + 99_999) // 100_000) * 5_000 if phaseout_excess > 0 else 0
            ctc_credit_minor = max(0, raw_ctc - reduction)

        niit_thresh = fed_table.niit_threshold_minor.get(filing_status, 0)
        niit_minor = compute_niit(nii_minor, fed_agi, niit_thresh)
        schedule_2_total_minor = niit_minor + additional_medicare
        fed_liability = max(0, fed_regular_tax + fed_ltcg_tax - ctc_credit_minor) + schedule_2_total_minor

        state_taxable, state_liability, _ = compute_state_tax(
            state_code,
            filing_status,
            state_agi,
            state_itemized if state_rule.allows_federal_itemized else 0,
        )

    total_liability = fed_liability + state_liability
    proj_total_withheld = proj_fed_withheld + int(proj_state_withheld) + int(quarterly_payments_made_minor)
    net_balance_due = total_liability - proj_total_withheld
    fed_taxes_paid = proj_fed_withheld + int(quarterly_payments_made_minor)
    fed_balance_due = fed_liability - fed_taxes_paid
    state_balance_due = state_liability - int(proj_state_withheld)

    # Auto-linked Prior-Year Return + Split Federal & State Safe Harbor + CA $1M Rule
    prior_act = (prior_filed_return.get("actuals") or {}) if isinstance(prior_filed_return, dict) else {}
    if int(prof_prior_fed_tax or 0) > 0 or int(prof_prior_state_tax or 0) > 0:
        py_fed_tax = max(0, int(prof_prior_fed_tax or 0))
        py_state_tax = max(0, int(prof_prior_state_tax or 0))
        prior_year_source = "profile"
    elif int(prior_act.get("fed_total_tax_minor") or 0) > 0 or int(prior_act.get("ca_total_tax_minor") or 0) > 0:
        py_fed_tax = max(0, int(prior_act.get("fed_total_tax_minor") or 0))
        py_state_tax = max(0, int(prior_act.get("ca_total_tax_minor") or 0))
        prior_year_source = "filed_return"
    else:
        py_fed_tax = 0
        py_state_tax = 0
        prior_year_source = "none"

    py_agi = int(prior_act.get("fed_agi_minor") or 0) or fed_agi
    agi_thresh_110 = fed_table.safe_harbor_110_agi_threshold_minor[filing_status]
    py_mult = Decimal("1.10") if py_agi > agi_thresh_110 else Decimal("1.00")

    if is_non_us:
        fed_sh_target = 0
        fed_sh_rule = "exempt"
        state_sh_target = 0
        state_sh_rule = "exempt"
        ca_high_income_disallowed = False
    else:
        fed_90 = _round_minor(Decimal(fed_liability) * Decimal("0.90"))
        if py_fed_tax > 0:
            fed_py_safe = _round_minor(Decimal(py_fed_tax) * py_mult)
            if fed_py_safe <= fed_90:
                fed_sh_target = fed_py_safe
                fed_sh_rule = "110pct_prior_year" if py_mult > Decimal("1.00") else "100pct_prior_year"
            else:
                fed_sh_target = fed_90
                fed_sh_rule = "90pct_current_year"
        else:
            fed_sh_target = fed_90
            fed_sh_rule = "90pct_current_year"

        state_90 = _round_minor(Decimal(state_liability) * Decimal("0.90"))
        ca_1m_thresh = 50_000_000 if filing_status == "mfs" else 100_000_000
        ca_high_income_disallowed = bool(state_code == "CA" and state_agi >= ca_1m_thresh)
        if state_rule.tax_type == "none" or state_liability <= 0:
            state_sh_target = 0
            state_sh_rule = "no_state_tax"
        elif ca_high_income_disallowed:
            state_sh_target = state_90
            state_sh_rule = "90pct_current_year_ca_high_income"
        elif py_state_tax > 0:
            state_py_safe = _round_minor(Decimal(py_state_tax) * py_mult)
            if state_py_safe <= state_90:
                state_sh_target = state_py_safe
                state_sh_rule = "110pct_prior_year" if py_mult > Decimal("1.00") else "100pct_prior_year"
            else:
                state_sh_target = state_90
                state_sh_rule = "90pct_current_year"
        else:
            state_sh_target = state_90
            state_sh_rule = "90pct_current_year"

    fed_sh_gap = max(0, fed_sh_target - fed_taxes_paid)
    state_sh_gap = max(0, state_sh_target - int(proj_state_withheld))
    safe_harbor_target = fed_sh_target + state_sh_target
    safe_harbor_gap = fed_sh_gap + state_sh_gap

    federal_safe_harbor = {
        "target_minor": fed_sh_target,
        "paid_minor": fed_taxes_paid,
        "gap_minor": fed_sh_gap,
        "rule_used": fed_sh_rule,
        "prior_year_tax_minor": py_fed_tax,
        "prior_year_source": prior_year_source,
    }
    state_safe_harbor = {
        "target_minor": state_sh_target,
        "paid_minor": int(proj_state_withheld),
        "gap_minor": state_sh_gap,
        "rule_used": state_sh_rule,
        "prior_year_tax_minor": py_state_tax,
        "prior_year_source": prior_year_source,
        "ca_high_income_disallowed": ca_high_income_disallowed,
    }

    quarterly_schedule = _build_quarterly_schedule(tax_year, state_code, fed_balance_due, state_balance_due)

    # Marginal Rates & Bracket Ladders
    fed_m_info = (
        compute_marginal_bracket_info(ordinary_taxable, fed_table.brackets[filing_status])
        if not is_non_us
        else {"marginal_rate_bps": 0, "headroom_to_next_minor": None, "ladder": []}
    )
    ltcg_m_info = (
        compute_marginal_bracket_info(fed_taxable, fed_table.ltcg_brackets.get(filing_status) or [])
        if not is_non_us
        else {"marginal_rate_bps": 0}
    )
    st_brackets = state_rule.brackets_for(filing_status)
    st_m_info = (
        compute_marginal_bracket_info(state_taxable, st_brackets)
        if not is_non_us and st_brackets
        else {"marginal_rate_bps": 0, "headroom_to_next_minor": None, "ladder": []}
    )
    st_surtax_bps = 0
    if not is_non_us and state_rule.surtax_rate > 0:
        st_surtax_thresh = (
            state_rule.surtax_threshold_mfj_minor
            if filing_status == "mfj"
            else state_rule.surtax_threshold_single_minor
        )
        if st_surtax_thresh is not None and state_taxable > st_surtax_thresh:
            st_surtax_bps = _round_minor(state_rule.surtax_rate * Decimal("10000"))

    fed_ord_bps = int(fed_m_info["marginal_rate_bps"])
    fed_ltcg_bps = int(ltcg_m_info["marginal_rate_bps"])
    st_marg_bps = int(st_m_info["marginal_rate_bps"]) + st_surtax_bps
    niit_thresh_val = fed_table.niit_threshold_minor.get(filing_status, 0)
    niit_marg_bps = 380 if (not is_non_us and niit_thresh_val > 0 and fed_agi > niit_thresh_val) else 0
    addl_med_thresh_val = fed_table.addl_medicare_threshold_minor.get(filing_status, 0)
    addl_med_marg_bps = 90 if (not is_non_us and addl_med_thresh_val > 0 and medicare_base > addl_med_thresh_val) else 0

    marginal_rates = {
        "fed_ordinary_marginal_bps": fed_ord_bps,
        "fed_ltcg_marginal_bps": fed_ltcg_bps,
        "state_marginal_bps": st_marg_bps,
        "niit_marginal_bps": niit_marg_bps,
        "addl_medicare_marginal_bps": addl_med_marg_bps,
        "combined_ordinary_marginal_bps": fed_ord_bps + st_marg_bps + addl_med_marg_bps,
        "combined_ltcg_marginal_bps": fed_ltcg_bps + niit_marg_bps + st_marg_bps,
        "fed_bracket_headroom_minor": fed_m_info.get("headroom_to_next_minor"),
        "state_bracket_headroom_minor": st_m_info.get("headroom_to_next_minor"),
        "fed_bracket_ladder": fed_m_info.get("ladder") or [],
        "state_bracket_ladder": st_m_info.get("ladder") or [],
    }

    # Cliff & Threshold Radar
    cliff_radar: list[dict[str, Any]] = []
    if not is_non_us:
        if niit_thresh_val > 0:
            st, hr = _cliff_status(fed_agi, niit_thresh_val)
            if fed_agi >= niit_thresh_val and niit_minor == 0:
                st = "approaching"
                niit_detail = (
                    f"MAGI exceeds {_fmt_usd(niit_thresh_val)}, so any new investment income is exposed to 3.8% NIIT (current NIIT $0)."
                )
            elif st == "triggered":
                niit_detail = (
                    f"3.8% surtax applies to investment income above {_fmt_usd(niit_thresh_val)} MAGI (current NIIT {_fmt_usd(niit_minor)})."
                )
            else:
                niit_detail = f"{_fmt_usd(hr)} MAGI headroom before 3.8% NIIT begins."
            cliff_radar.append(
                {
                    "id": "niit_38",
                    "label": "NIIT 3.8% Surtax (Form 8960)",
                    "status": st,
                    "current_minor": fed_agi,
                    "threshold_minor": niit_thresh_val,
                    "headroom_minor": hr,
                    "detail": niit_detail,
                }
            )
        if addl_med_thresh_val > 0:
            st, hr = _cliff_status(medicare_base, addl_med_thresh_val)
            cliff_radar.append(
                {
                    "id": "addl_medicare_09",
                    "label": "Additional Medicare 0.9% (Form 8959)",
                    "status": st,
                    "current_minor": medicare_base,
                    "threshold_minor": addl_med_thresh_val,
                    "headroom_minor": hr,
                    "detail": (
                        f"0.9% surtax active on Medicare wages above {_fmt_usd(addl_med_thresh_val)} (current {_fmt_usd(additional_medicare)})."
                        if st == "triggered"
                        else f"{_fmt_usd(hr)} wage headroom before 0.9% Additional Medicare."
                    ),
                }
            )
        sc = fed_table.salt_cap or {}
        salt_start = int(
            sc.get("mfs_phaseout_start_minor", 25_250_000)
            if filing_status == "mfs"
            else sc.get("phaseout_start_minor", 50_500_000)
        )
        if salt_start > 0:
            st, hr = _cliff_status(fed_agi, salt_start)
            cliff_radar.append(
                {
                    "id": "salt_phaseout",
                    "label": "OBBBA SALT Cap 30% Phaseout",
                    "status": st,
                    "current_minor": fed_agi,
                    "threshold_minor": salt_start,
                    "headroom_minor": hr,
                    "detail": (
                        f"MAGI exceeds {_fmt_usd(salt_start)}; Federal SALT cap reduced to {_fmt_usd(salt_cap_minor)}."
                        if st == "triggered"
                        else f"{_fmt_usd(hr)} MAGI headroom before {_fmt_usd(salt_cap_minor)} SALT cap begins phasing down."
                    ),
                }
            )
        if dependents_count > 0:
            ctc_t = fed_table.ctc_phaseout_threshold_minor[filing_status]
            st, hr = _cliff_status(fed_agi, ctc_t)
            cliff_radar.append(
                {
                    "id": "ctc_phaseout",
                    "label": "Child Tax Credit Phaseout",
                    "status": st,
                    "current_minor": fed_agi,
                    "threshold_minor": ctc_t,
                    "headroom_minor": hr,
                    "detail": (
                        f"CTC phasing out above {_fmt_usd(ctc_t)} AGI (remaining credit {_fmt_usd(ctc_credit_minor)})."
                        if st == "triggered"
                        else f"{_fmt_usd(hr)} AGI headroom before Child Tax Credit phaseout."
                    ),
                }
            )
        if state_code == "CA":
            ca_mhsa_t = state_rule.surtax_threshold_mfj_minor or 100_000_000
            st, hr = _cliff_status(state_taxable, ca_mhsa_t)
            cliff_radar.append(
                {
                    "id": "ca_mhsa_1pct",
                    "label": "CA Mental Health Services Tax (+1%)",
                    "status": st,
                    "current_minor": state_taxable,
                    "threshold_minor": ca_mhsa_t,
                    "headroom_minor": hr,
                    "detail": (
                        f"CA taxable income exceeds {_fmt_usd(ca_mhsa_t)}; +1% MHSA surtax active."
                        if st == "triggered"
                        else f"{_fmt_usd(hr)} CA taxable income headroom before +1% MHSA surtax."
                    ),
                }
            )
            ca_1m_t = 50_000_000 if filing_status == "mfs" else 100_000_000
            st, hr = _cliff_status(state_agi, ca_1m_t)
            cliff_radar.append(
                {
                    "id": "ca_1m_safe_harbor",
                    "label": "CA $1M Safe Harbor Disallowance (R&TC §19136.3)",
                    "status": st,
                    "current_minor": state_agi,
                    "threshold_minor": ca_1m_t,
                    "headroom_minor": hr,
                    "detail": (
                        f"CA AGI >= {_fmt_usd(ca_1m_t)}: prior-year 110% CA safe harbor is DISALLOWED; must pay 90% of current-year CA tax."
                        if st == "triggered"
                        else f"{_fmt_usd(hr)} CA AGI headroom before 110% prior-year safe harbor disallowance."
                    ),
                }
            )
        if ytd_rsu_bonus_minor > 0 and fed_ord_bps > 2200:
            gap_rate = Decimal(fed_ord_bps - 2200) / Decimal("10000")
            shortfall = _round_minor(Decimal(ytd_rsu_bonus_minor) * gap_rate)
            rem_checks = max(1, int(remaining_paychecks_est))
            actual_fed_shortfall = max(0, int(fed_balance_due))
            if proj_fed_withheld > 0:
                effective_shortfall = min(shortfall, actual_fed_shortfall)
            else:
                effective_shortfall = shortfall

            if proj_fed_withheld > 0 and fed_balance_due <= 0:
                cliff_radar.append(
                    {
                        "id": "rsu_22pct_withholding_gap",
                        "label": "RSU / Bonus 22% Supplemental Withholding Gap",
                        "status": "below",
                        "current_minor": ytd_rsu_bonus_minor,
                        "threshold_minor": 0,
                        "headroom_minor": 0,
                        "estimated_shortfall_minor": 0,
                        "w4_extra_per_paycheck_minor": 0,
                        "detail": (
                            f"Supplemental equity/bonus ({_fmt_usd(ytd_rsu_bonus_minor)}) is withheld at 22% vs {fed_ord_bps / 100:.0f}% marginal rate, "
                            "but your overall projected Federal withholding already covers total liability (no W-4 shortfall)."
                        ),
                    }
                )
            elif effective_shortfall > 0:
                w4_extra = effective_shortfall // rem_checks
                cliff_radar.append(
                    {
                        "id": "rsu_22pct_withholding_gap",
                        "label": "RSU / Bonus 22% Supplemental Withholding Gap",
                        "status": "triggered",
                        "current_minor": ytd_rsu_bonus_minor,
                        "threshold_minor": 0,
                        "headroom_minor": 0,
                        "estimated_shortfall_minor": effective_shortfall,
                        "w4_extra_per_paycheck_minor": w4_extra,
                        "detail": (
                            f"Supplemental equity/bonus ({_fmt_usd(ytd_rsu_bonus_minor)}) withheld at 22% vs {fed_ord_bps / 100:.0f}% Federal marginal rate "
                            f"creates ~{_fmt_usd(effective_shortfall)} shortfall (~{_fmt_usd(w4_extra)}/paycheck W-4 Line 4(c))."
                        ),
                    }
                )

    # Signal-First Cliff Classification: distinguish active/new/approaching cliffs from unchanged baseline surtaxes
    prior_fed_agi = int(prior_act.get("fed_agi_minor") or 0)
    for item in cliff_radar:
        c_status = str(item.get("status") or "")
        c_thresh = int(item.get("threshold_minor") or 0)
        c_hr = int(item.get("headroom_minor") or 0)
        c_id = str(item.get("id") or "")
        is_new = bool(c_status == "triggered" and prior_fed_agi > 0 and c_thresh > 0 and prior_fed_agi < c_thresh)
        if prior_fed_agi > 0:
            is_critical = (c_status == "approaching" and c_hr > 0) or (
                c_status == "triggered"
                and (
                    is_new
                    or c_id == "ca_1m_safe_harbor"
                    or (c_id == "rsu_22pct_withholding_gap" and int(item.get("estimated_shortfall_minor") or 0) > 50_000)
                )
            )
        else:
            is_critical = (c_status == "approaching" and c_hr > 0) or (
                c_status == "triggered"
                and (
                    (c_id == "niit_38" and niit_minor > 0)
                    or (c_id == "addl_medicare_09" and additional_medicare > 0)
                    or (c_id == "salt_phaseout" and salt_capped_loss > 0)
                    or c_id in ("ca_1m_safe_harbor", "ca_mhsa_1pct", "ctc_phaseout")
                    or (c_id == "rsu_22pct_withholding_gap" and int(item.get("estimated_shortfall_minor") or 0) > 50_000)
                )
            )
        item["is_new_this_year"] = is_new
        item["priority"] = "critical" if is_critical else "reference"

    # Form 1040 & State Form Line-by-Line Trace
    federal_lines = [
        {"line": "1z", "label": "Wages, salaries, tips (W-2 Box 1 est.)", "amount_minor": max(0, int(annual_w2_gross) - pretax_fed), "source": "paystubs", "note": "Annualized W-2 gross minus pre-tax 401(k)/HSA/FSA"},
        {"line": "2b/3a", "label": "Interest & Qualified Dividends", "amount_minor": int_inc + q_divs, "source": "profile", "note": f"Interest {_fmt_usd(int_inc)}, Qualified Divs {_fmt_usd(q_divs)}"},
        {"line": "7", "label": "Capital Gain or (Loss) (Schedule D)", "amount_minor": max(-cap_loss_limit, net_cap_gain), "source": "profile", "note": f"Unused loss carryover: {_fmt_usd(unused_cap_loss_carryover_minor)}" if unused_cap_loss_carryover_minor > 0 else "STCG + LTCG - carryover"},
        {"line": "11", "label": "Adjusted Gross Income (AGI)", "amount_minor": fed_agi, "source": "computed", "note": "Form 1040 Line 11"},
        {"line": "12", "label": f"Deductions ({fed_chosen_type.title()})", "amount_minor": fed_deduction, "source": "computed", "note": f"Standard {_fmt_usd(fed_std)} vs Itemized {_fmt_usd(fed_itemized)}"},
        {"line": "15", "label": "Taxable Income", "amount_minor": fed_taxable, "source": "computed", "note": f"Ordinary {_fmt_usd(ordinary_taxable)} + Preferential {_fmt_usd(preferential_taxable)}"},
        {"line": "16", "label": "Regular + LTCG Tax", "amount_minor": fed_regular_tax + fed_ltcg_tax, "source": "computed", "note": f"Regular {_fmt_usd(fed_regular_tax)} + LTCG {_fmt_usd(fed_ltcg_tax)}"},
        {"line": "19", "label": "Child Tax Credit", "amount_minor": -ctc_credit_minor, "source": "computed", "note": f"{dependents_count} dependent(s)"},
        {"line": "23", "label": "Other Taxes (Schedule 2: NIIT + Addl Medicare)", "amount_minor": schedule_2_total_minor, "source": "computed", "note": f"NIIT {_fmt_usd(niit_minor)} + Form 8959 {_fmt_usd(additional_medicare)}"},
        {"line": "24", "label": "Total Federal Tax", "amount_minor": fed_liability, "source": "computed", "note": "Form 1040 Line 24"},
        {"line": "25d", "label": "Federal Withholding + Line 25c Addl Medicare Credit", "amount_minor": proj_fed_withheld, "source": "paystubs", "note": f"Includes {_fmt_usd(additional_medicare_withheld_credit_minor)} excess Medicare credit"},
        {"line": "37/34", "label": "Federal Balance Due / (Refund)", "amount_minor": fed_balance_due, "source": "computed", "note": "Positive = owed, Negative = refund"},
    ]
    state_form_name = "CA Form 540" if state_code == "CA" else f"{state_code} State Return"
    state_lines = [
        {"line": "17", "label": f"{state_code} Adjusted Gross Income", "amount_minor": state_agi, "source": "computed", "note": "Includes HSA addback" if hsa_nonconforming else "Conforms to Federal AGI"},
        {"line": "18", "label": f"{state_code} Deductions ({state_chosen_type.title()})", "amount_minor": state_deduction, "source": "computed", "note": f"Standard {_fmt_usd(state_std)} vs Itemized {_fmt_usd(state_itemized)}"},
        {"line": "19", "label": f"{state_code} Taxable Income", "amount_minor": state_taxable, "source": "computed", "note": ""},
        {"line": "64", "label": f"{state_code} Total Tax", "amount_minor": state_liability, "source": "computed", "note": state_rule.agency},
        {"line": "71", "label": f"{state_code} Income Tax Withheld", "amount_minor": int(proj_state_withheld), "source": "paystubs", "note": ""},
        {"line": "100/97", "label": f"{state_code} Balance Due / (Refund)", "amount_minor": state_balance_due, "source": "computed", "note": "Positive = owed, Negative = refund"},
    ]
    form_trace = {
        "federal_form": "IRS Form 1040",
        "federal_lines": federal_lines,
        "state_form": state_form_name,
        "state_lines": state_lines,
    }

    # Prioritized Diagnostics
    diagnostics: list[dict[str, Any]] = []
    if not is_non_us:
        if safe_harbor_gap > 0:
            diagnostics.append(
                {
                    "id": "diag-safe-harbor-gap",
                    "severity": "high",
                    "title": f"Safe-Harbor Underpayment Gap ({_fmt_usd(safe_harbor_gap)})",
                    "detail": f"Federal gap {_fmt_usd(fed_sh_gap)} ({fed_sh_rule}), {state_code} gap {_fmt_usd(state_sh_gap)} ({state_sh_rule}).",
                    "impact_minor": safe_harbor_gap,
                    "action_label": "Simulate Withholding",
                    "action_kind": "what_if",
                    "advisor_prompt": f"How should I close my {_fmt_usd(safe_harbor_gap)} safe-harbor gap via W-4 or quarterly payments?",
                    "what_if_preset": {"delta_withholding_minor": safe_harbor_gap},
                }
            )
        if ca_high_income_disallowed:
            diagnostics.append(
                {
                    "id": "diag-ca-1m-rule",
                    "severity": "high",
                    "title": "CA $1M Safe Harbor Disallowance Active",
                    "detail": "Because CA AGI >= $1M ($500k MFS), prior-year 110% CA safe harbor is disallowed under R&TC §19136.3; 90% current-year CA tax is required.",
                    "impact_minor": state_sh_gap or state_sh_target,
                    "action_label": "Ask Advisor",
                    "action_kind": "advisor",
                    "advisor_prompt": "Explain my California $1M safe harbor requirement and 30/40/0/30 quarterly schedule.",
                    "what_if_preset": None,
                }
            )
        rsu_cliff = next((c for c in cliff_radar if c["id"] == "rsu_22pct_withholding_gap"), None)
        if rsu_cliff and int(rsu_cliff.get("estimated_shortfall_minor") or 0) > 50_000:
            sf = int(rsu_cliff["estimated_shortfall_minor"])
            diagnostics.append(
                {
                    "id": "diag-rsu-withholding-gap",
                    "severity": "medium",
                    "title": f"RSU/Bonus 22% Withholding Shortfall (~{_fmt_usd(sf)})",
                    "detail": rsu_cliff["detail"],
                    "impact_minor": sf,
                    "action_label": "Model W-4 Adjustment",
                    "action_kind": "what_if",
                    "advisor_prompt": f"How much extra W-4 Line 4(c) withholding should I add to cover my ~{_fmt_usd(sf)} RSU withholding shortfall?",
                    "what_if_preset": {"delta_withholding_minor": sf},
                }
            )
        if niit_minor > 0:
            diagnostics.append(
                {
                    "id": "diag-niit-active",
                    "severity": "info",
                    "title": f"3.8% NIIT Active ({_fmt_usd(niit_minor)})",
                    "detail": f"Net Investment Income of {_fmt_usd(nii_minor)} triggers {_fmt_usd(niit_minor)} Form 8960 surtax.",
                    "impact_minor": niit_minor,
                    "action_label": "Model Tax-Loss Harvest",
                    "action_kind": "what_if",
                    "advisor_prompt": "How can I reduce my 3.8% NIIT exposure through tax-loss harvesting or municipal bonds?",
                    "what_if_preset": {"delta_ltcg_minor": -1_000_000},
                }
            )
        if salt_capped_loss > 0:
            diagnostics.append(
                {
                    "id": "diag-salt-capped",
                    "severity": "info",
                    "title": f"Federal SALT Cap Applied ({_fmt_usd(salt_cap_minor)} cap)",
                    "detail": f"{_fmt_usd(salt_capped_loss)} of state/property taxes exceed the Federal SALT cap.",
                    "impact_minor": salt_capped_loss,
                    "action_label": "Ask Advisor",
                    "action_kind": "advisor",
                    "advisor_prompt": "How does the OBBBA SALT cap phaseout affect my standard vs itemized deduction?",
                    "what_if_preset": None,
                }
            )

    return {
        "other_income_total": other_income_total,
        "annualized_gross": annualized_gross,
        "pretax_fed": pretax_fed,
        "pretax_state": pretax_state,
        "state_hsa_addback": state_hsa_addback,
        "net_cap_gain_minor": net_cap_gain,
        "cap_loss_deduction_minor": cap_loss_deduction,
        "unused_cap_loss_carryover_minor": unused_cap_loss_carryover_minor,
        "preferential_income_minor": preferential_income_minor,
        "preferential_taxable_minor": preferential_taxable,
        "nii_minor": nii_minor,
        "fed_agi": fed_agi,
        "state_agi": state_agi,
        "fed_deduction": fed_deduction,
        "state_deduction": state_deduction,
        "fed_taxable": fed_taxable,
        "state_taxable": state_taxable,
        "fed_regular_tax_minor": fed_regular_tax,
        "fed_ltcg_tax_minor": fed_ltcg_tax,
        "ctc_credit_minor": ctc_credit_minor,
        "niit_minor": niit_minor,
        "schedule_2_total_minor": schedule_2_total_minor,
        "fed_liability": fed_liability,
        "state_liability": state_liability,
        "total_liability": total_liability,
        "ss_liability": int(ss_liability),
        "medicare_liability": medicare_liability,
        "additional_medicare": additional_medicare,
        "additional_medicare_withheld_credit_minor": additional_medicare_withheld_credit_minor,
        "fica_total_liability": fica_total_liability,
        "fica_total_withheld": fica_total_withheld,
        "proj_fed_withheld": proj_fed_withheld,
        "proj_state_withheld": int(proj_state_withheld),
        "proj_total_withheld": proj_total_withheld,
        "fed_taxes_paid": fed_taxes_paid,
        "fed_balance_due": fed_balance_due,
        "state_balance_due": state_balance_due,
        "net_balance_due": net_balance_due,
        "prior_year_source": prior_year_source,
        "safe_harbor_target": safe_harbor_target,
        "safe_harbor_gap": safe_harbor_gap,
        "federal_safe_harbor": federal_safe_harbor,
        "state_safe_harbor": state_safe_harbor,
        "quarterly_schedule": quarterly_schedule,
        "deduction_summary": deduction_summary,
        "marginal_rates": marginal_rates,
        "cliff_radar": cliff_radar,
        "form_trace": form_trace,
        "diagnostics": diagnostics,
    }


def build_yoy_comparison(
    *,
    tax_year: int,
    prior_filed_return: dict[str, Any] | None,
    cur_agi: int,
    cur_fed_tax: int,
    cur_state_tax: int,
    cur_total_tax: int,
    cur_fed_eff_bps: int,
) -> dict[str, Any] | None:
    if not isinstance(prior_filed_return, dict):
        return None
    act = prior_filed_return.get("actuals") or {}
    p_yr = int(prior_filed_return.get("tax_year") or (tax_year - 1))
    p_agi = int(act.get("fed_agi_minor") or 0)
    p_fed = int(act.get("fed_total_tax_minor") or 0)
    p_st = int(act.get("ca_total_tax_minor") or 0)
    p_tot = p_fed + p_st
    p_eff = int(act.get("fed_effective_rate_bps") or _bps(p_fed, p_agi))
    return {
        "prior_year": p_yr,
        "current_year": tax_year,
        "prior_document_title": prior_filed_return.get("document_title"),
        "prior_fed_agi_minor": p_agi,
        "current_fed_agi_minor": cur_agi,
        "agi_delta_minor": cur_agi - p_agi,
        "prior_fed_tax_minor": p_fed,
        "current_fed_tax_minor": cur_fed_tax,
        "fed_tax_delta_minor": cur_fed_tax - p_fed,
        "prior_state_tax_minor": p_st,
        "current_state_tax_minor": cur_state_tax,
        "state_tax_delta_minor": cur_state_tax - p_st,
        "prior_total_tax_minor": p_tot,
        "current_total_tax_minor": cur_total_tax,
        "total_tax_delta_minor": cur_total_tax - p_tot,
        "prior_fed_effective_rate_bps": p_eff,
        "current_fed_effective_rate_bps": cur_fed_eff_bps,
        "fed_effective_rate_delta_bps": cur_fed_eff_bps - p_eff,
    }


def build_document_carryover_checklist(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: ScopeType,
    tax_year: int,
    prior_filed_return: dict[str, Any] | None,
    current_stubs: list[PaystubSnapshot],
) -> list[dict[str, Any]]:
    """Compare prior-year tax packet sub_documents against current-year VaultDocuments / PaystubSnapshots."""
    if not isinstance(prior_filed_return, dict):
        return []
    sub_docs = prior_filed_return.get("sub_documents") or []
    if not sub_docs:
        return []

    trackable_forms = {"Form W-2", "Form 1099-DIV", "Form 1099-INT", "Form 1099-B", "Consolidated 1099", "Form 1098"}
    if scope == "mine":
        doc_cond = and_(VaultDocument.household_id == ctx.household_id, VaultDocument.owner_user_id == ctx.user_id)
    elif scope == "partner":
        doc_cond = and_(
            VaultDocument.household_id == ctx.household_id,
            VaultDocument.owner_user_id != ctx.user_id,
            VaultDocument.visibility == "household",
        )
    else:
        doc_cond = and_(
            VaultDocument.household_id == ctx.household_id,
            or_(VaultDocument.visibility == "household", VaultDocument.owner_user_id == ctx.user_id),
        )
    cur_docs = [
        d
        for d in db.scalars(select(VaultDocument).where(doc_cond))
        if str(tax_year) in f"{d.title} {d.filename} {d.document_date}"
    ]

    checklist: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for sub in sub_docs:
        ftype = str(sub.get("form_type") or "")
        if ftype not in trackable_forms:
            continue
        issuer = str(sub.get("issuer") or "").strip()
        key = (ftype, issuer.lower())
        if key in seen:
            continue
        seen.add(key)

        matched_title: str | None = None
        if ftype == "Form W-2":
            for st in current_stubs:
                if not issuer or issuer.lower() in (st.employer_name or "").lower():
                    matched_title = f"{st.employer_name} Paystub/W-2 ({st.tax_year})"
                    break
        if matched_title is None:
            ft_tok = ftype.replace("Form ", "").lower()
            for d in cur_docs:
                hay = f"{d.title} {d.filename}".lower()
                if (issuer and issuer.lower() in hay) or (ft_tok in hay):
                    matched_title = d.title
                    break

        checklist.append(
            {
                "form_type": ftype,
                "issuer": issuer or "Unspecified Issuer",
                "prior_citation": str(sub.get("citation_label") or ftype),
                "status": "matched" if matched_title else "missing",
                "current_doc_title": matched_title,
            }
        )
    return checklist
