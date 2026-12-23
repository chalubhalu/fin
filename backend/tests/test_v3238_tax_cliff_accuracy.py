"""Synthetic tests for v3.23.8 Taxes Addendum: Cliff Radar Accuracy (RSU Withholding & NIIT $0) (SEC-01)."""

from __future__ import annotations

from app.services.tax_intelligence import evaluate_tax_core
from app.services.tax_tables import US_STATE_TAX_RULES, get_federal_tax_table


def _base_kwargs() -> dict:
    return {
        "tax_year": 2026,
        "filing_status": "mfj",
        "state_code": "CA",
        "fed_table": get_federal_tax_table(2026),
        "state_rule": US_STATE_TAX_RULES["CA"],
        "is_non_us": False,
        "hsa_nonconforming": True,
        "dependents_count": 0,
        "annual_w2_gross": 60_000_000,           # $600k
        "base_other_income_minor": 0,
        "qualified_dividends_minor": 0,
        "long_term_cap_gains_minor": 0,
        "short_term_cap_gains_minor": 0,
        "interest_income_minor": 0,
        "capital_loss_carryover_minor": 0,
        "annual_401k": 4_900_000,
        "annual_hsa": 875_000,
        "annual_hsa_er_seed": 0,
        "annual_health_fsa": 0,
        "itemized_deductions_minor": 0,
        "mortgage_interest_minor": 0,
        "property_tax_minor": 0,
        "charitable_contributions_minor": 0,
        "proj_state_withheld": 5_000_000,
        "quarterly_payments_made_minor": 0,
        "ss_liability": 1_091_820,
        "medicare_base": 60_000_000,
        "annual_medicare_withheld": 870_000,
        "annual_ss_withheld": 1_091_820,
        "prof_prior_fed_tax": 12_000_000,
        "prof_prior_state_tax": 4_000_000,
        "prior_filed_return": None,
        "ytd_rsu_bonus_minor": 20_000_000,       # $200k RSU/bonus
        "remaining_paychecks_est": 10,
    }


def test_rsu_cliff_below_and_no_duplicate_diagnostic_when_overwithheld() -> None:
    """When overall projected Federal withholding covers liability (fed_balance_due <= 0), RSU cliff is 'below' with $0 shortfall and no diag-rsu-withholding-gap."""
    kw = _base_kwargs()
    kw["proj_fed_withheld_base"] = 18_000_000  # $180k withheld -> well above liability -> refund!
    res = evaluate_tax_core(**kw)

    rsu = next(c for c in res["cliff_radar"] if c["id"] == "rsu_22pct_withholding_gap")
    assert rsu["status"] == "below"
    assert rsu["estimated_shortfall_minor"] == 0
    assert rsu["w4_extra_per_paycheck_minor"] == 0
    assert "no W-4 shortfall" in rsu["detail"]

    diag_ids = {d["id"] for d in res["diagnostics"]}
    assert "diag-rsu-withholding-gap" not in diag_ids


def test_rsu_cliff_triggered_and_capped_at_actual_fed_balance_due() -> None:
    """When underwithheld (fed_balance_due > 0), RSU cliff is 'triggered' and capped at min(theoretical_gap, fed_balance_due)."""
    probe = evaluate_tax_core(**_base_kwargs(), proj_fed_withheld_base=0)
    fed_liab = int(probe["fed_liability"])

    # Set withholding so actual fed_balance_due is exactly $4,000 (400_000 minor) < theoretical RSU gap (~$26k)
    kw = _base_kwargs()
    kw["proj_fed_withheld_base"] = fed_liab - 400_000
    res = evaluate_tax_core(**kw)

    rsu = next(c for c in res["cliff_radar"] if c["id"] == "rsu_22pct_withholding_gap")
    assert rsu["status"] == "triggered"
    assert rsu["estimated_shortfall_minor"] == 400_000
    assert rsu["w4_extra_per_paycheck_minor"] == 40_000

    diag = next(d for d in res["diagnostics"] if d["id"] == "diag-rsu-withholding-gap")
    assert diag["impact_minor"] == 400_000


def test_niit_cliff_approaching_when_magi_exceeds_threshold_but_niit_is_zero() -> None:
    """When fed_agi >= NIIT threshold ($250k MFJ) and investment income is $0 (niit_minor == 0), NIIT cliff is 'approaching' (not 'triggered')."""
    kw = _base_kwargs()
    kw["proj_fed_withheld_base"] = 18_000_000
    res = evaluate_tax_core(**kw)

    niit = next(c for c in res["cliff_radar"] if c["id"] == "niit_38")
    assert niit["status"] == "approaching"
    assert "current NIIT $0" in niit["detail"]
    assert "exposed to 3.8% NIIT" in niit["detail"]

    # When investment income is positive -> niit_minor > 0 -> status is 'triggered'
    kw_inv = dict(kw)
    kw_inv["interest_income_minor"] = 2_000_000  # $20k interest
    res_inv = evaluate_tax_core(**kw_inv)
    niit_inv = next(c for c in res_inv["cliff_radar"] if c["id"] == "niit_38")
    assert niit_inv["status"] == "triggered"


def test_signal_first_cliff_priority_and_is_new_this_year_with_prior_return() -> None:
    """With high prior-year filed AGI ($887,700), unchanged baseline surtaxes are 'reference' while approaching $1M CA cliffs and newly crossed cliffs are 'critical'."""
    kw = _base_kwargs()
    kw["annual_w2_gross"] = 99_000_000           # $990k -> approaching $1M CA cliffs (CA AGI ~$941k, CA taxable ~$929k)
    kw["medicare_base"] = 99_000_000
    kw["proj_fed_withheld_base"] = 35_000_000    # overwithheld -> covered RSU cliff
    kw["prior_filed_return"] = {
        "actuals": {
            "fed_agi_minor": 88_770_000,         # $887,700 prior-year AGI (already above $250k NIIT / Addl Med / $505k SALT)
            "fed_total_tax_minor": 24_000_000,
            "ca_total_tax_minor": 7_600_000,
        }
    }
    res = evaluate_tax_core(**kw)
    by_id = {c["id"]: c for c in res["cliff_radar"]}

    # Unchanged baseline surtaxes & covered RSU -> "reference"
    assert by_id["addl_medicare_09"]["priority"] == "reference"
    assert by_id["addl_medicare_09"]["is_new_this_year"] is False
    assert by_id["salt_phaseout"]["priority"] == "reference"
    assert by_id["salt_phaseout"]["is_new_this_year"] is False
    assert by_id["niit_38"]["priority"] == "reference"
    assert by_id["rsu_22pct_withholding_gap"]["priority"] == "reference"

    # True approaching $1M CA cliffs -> "critical"
    assert by_id["ca_mhsa_1pct"]["status"] == "approaching"
    assert by_id["ca_mhsa_1pct"]["priority"] == "critical"
    assert by_id["ca_1m_safe_harbor"]["status"] == "approaching"
    assert by_id["ca_1m_safe_harbor"]["priority"] == "critical"

    # Newly crossed $1M CA cliff this year (prior AGI $887.7k < $1M, current AGI > $1M) -> "critical" + is_new_this_year=True
    kw_crossed = dict(kw)
    kw_crossed["annual_w2_gross"] = 115_000_000  # $1.15M
    kw_crossed["medicare_base"] = 115_000_000
    res_crossed = evaluate_tax_core(**kw_crossed)
    by_id_c = {c["id"]: c for c in res_crossed["cliff_radar"]}
    assert by_id_c["ca_1m_safe_harbor"]["status"] == "triggered"
    assert by_id_c["ca_1m_safe_harbor"]["is_new_this_year"] is True
    assert by_id_c["ca_1m_safe_harbor"]["priority"] == "critical"
    assert by_id_c["ca_mhsa_1pct"]["status"] == "triggered"
    assert by_id_c["ca_mhsa_1pct"]["is_new_this_year"] is True
    assert by_id_c["ca_mhsa_1pct"]["priority"] == "critical"

