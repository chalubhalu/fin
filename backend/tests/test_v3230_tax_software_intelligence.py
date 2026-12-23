"""Tests for v3.23.0 Track A: Pro-Grade Tax Software Intelligence Engine (SEC-01 100% synthetic)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import PaystubSnapshot, User, VaultDocument
from app.main import create_app
from app.services.finance_invariants import validate_tax_estimate_invariants
from app.services.tax_tables import (
    compute_ltcg_tax,
    compute_marginal_bracket_info,
    compute_niit,
    compute_salt_cap,
    get_federal_tax_table,
)
from tests.conftest import init_and_get_csrf


def test_tax_tables_ltcg_stacking_niit_salt_cap_and_marginal_ladder() -> None:
    """Pure integer-cent helpers: LTCG stacking across 0%/15%/20%, NIIT 3.8%, OBBBA SALT 30% phaseout, and bracket ladder."""
    t26 = get_federal_tax_table(2026)
    mfj_ltcg = t26.ltcg_brackets["mfj"]

    # $80k ordinary + $40k LTCG -> $18.9k in 0% (up to $98.9k) + $21.1k in 15% = $3,165
    ltcg_tax = compute_ltcg_tax(8_000_000, 4_000_000, mfj_ltcg)
    assert ltcg_tax == 316_500

    # Above 20% threshold ($613.7k MFJ): $600k ordinary + $50k LTCG -> $13.7k @ 15% + $36.3k @ 20%
    ltcg_high = compute_ltcg_tax(60_000_000, 5_000_000, mfj_ltcg)
    assert ltcg_high == int(round(1_370_000 * 0.15 + 3_630_000 * 0.20))

    # NIIT: 3.8% * min(NII, MAGI - $250k MFJ)
    assert compute_niit(5_000_000, 22_000_000, t26.niit_threshold_minor["mfj"]) == 0
    assert compute_niit(5_000_000, 27_000_000, t26.niit_threshold_minor["mfj"]) == 76_000  # 3.8% * $20k
    assert compute_niit(5_000_000, 40_000_000, t26.niit_threshold_minor["mfj"]) == 190_000  # 3.8% * $50k

    # OBBBA SALT cap (2026): $40,400 base, phases down 30% above $505k to $10k floor
    assert compute_salt_cap("mfj", 45_000_000, t26) == 4_040_000
    assert compute_salt_cap("mfj", 55_500_000, t26) == 2_540_000  # $40,400 - 30% * $50k = $25,400
    assert compute_salt_cap("mfj", 70_000_000, t26) == 1_000_000  # Floor $10k
    assert compute_salt_cap("mfs", 40_000_000, t26) == 500_000  # MFS floor $5k

    # Marginal bracket ladder
    m_info = compute_marginal_bracket_info(30_000_000, t26.brackets["mfj"])
    assert m_info["marginal_rate_bps"] == 2400
    assert m_info["headroom_to_next_minor"] == 40_355_000 - 30_000_000
    assert sum(1 for row in m_info["ladder"] if row["is_current"]) == 1


def test_full_pro_tax_engine_schedule2_salt_ca1m_rsu_gap_yoy_carryover_and_what_if(tmp_path: Path) -> None:
    """End-to-end API test: Schedule 2 + Line 25c credit, SALT vs CA Sched A, CA $1M rule + 30/40/0/30, RSU gap, carryover & What-If."""
    app = create_app(Settings(data_dir=tmp_path / "vault_v3230", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")

        # 1. Configure 2026 CA MFJ TaxProfile with income character & Schedule A fields
        prof_res = c.put(
            "/api/v1/tax/profile",
            headers={"X-CSRF-Token": csrf},
            json={
                "tax_year": 2026,
                "filing_status": "mfj",
                "state": "CA",
                "dependents_count": 1,
                "other_income_minor": 0,
                "qualified_dividends_minor": 2_000_000,
                "long_term_cap_gains_minor": 8_000_000,
                "short_term_cap_gains_minor": 1_000_000,
                "interest_income_minor": 500_000,
                "capital_loss_carryover_minor": 500_000,
                "mortgage_interest_minor": 2_800_000,
                "property_tax_minor": 1_800_000,
                "charitable_contributions_minor": 1_000_000,
            },
        )
        assert prof_res.status_code == 200, prof_res.text
        assert prof_res.json()["qualified_dividends_minor"] == 2_000_000
        assert prof_res.json()["mortgage_interest_minor"] == 2_800_000

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None

            # Seed high-income 2026 paystub ($1,050,000 total W-2 with $250k RSU + excess Medicare withheld) -> triggers CA $1M rule!
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=2026,
                    source_type="manual",
                    employer_name="Synthetic Tech Corp",
                    pay_date=date(2026, 6, 30),
                    pay_periods_per_year=24,
                    periods_elapsed=12,
                    ytd_gross_minor=65_000_000,
                    ytd_regular_minor=40_000_000,  # annualizes to $800k
                    ytd_rsu_minor=25_000_000,  # + $250k RSU = $1.05M W-2
                    ytd_fed_withheld_minor=12_000_000,
                    ytd_ca_withheld_minor=4_000_000,
                    ytd_pretax_401k_minor=1_225_000,
                    ytd_pretax_hsa_minor=437_500,
                    ytd_medicare_withheld_minor=1_100_000,  # annualizes to $22k (> 1.45% base -> Line 25c credit!)
                )
            )

            # Seed prior-year (2025) filed tax return with sub_documents for auto-linked safe harbor, YoY, & carryover checklist
            prior_pkt = {
                "tax_packet": {
                    "parser_version": 6,
                    "tax_year": 2025,
                    "page_count": 4,
                    "actuals": {
                        "fed_wages_minor": 40_000_000,
                        "fed_agi_minor": 42_000_000,
                        "fed_taxable_income_minor": 38_000_000,
                        "fed_total_tax_minor": 8_000_000,
                        "ca_agi_minor": 42_500_000,
                        "ca_taxable_income_minor": 40_000_000,
                        "ca_total_tax_minor": 3_500_000,
                    },
                    "sub_documents": [
                        {"form_type": "Form 1040", "title": "Form 1040", "issuer": "", "citation_label": "Form 1040 (p. 1)", "page_start": 1, "page_end": 1},
                        {"form_type": "Form W-2", "title": "Form W-2", "issuer": "Synthetic Tech Corp", "citation_label": "W-2 Synthetic Tech Corp (p. 2)", "page_start": 2, "page_end": 2},
                        {"form_type": "Form 1099-DIV", "title": "Form 1099-DIV", "issuer": "Vanguard", "citation_label": "1099-DIV Vanguard (p. 3)", "page_start": 3, "page_end": 3},
                    ],
                    "insights": [],
                }
            }
            db.add(
                VaultDocument(
                    household_id=alex.household_id,
                    owner_user_id=alex.id,
                    series_key="filed-2025",
                    version_number=1,
                    category="tax_returns",
                    title="2025 Filed Tax Return",
                    document_date="2026-04-01",
                    filename="2025_return.pdf",
                    file_ext=".pdf",
                    sha256="a" * 64,
                    byte_size=1000,
                    visibility="household",
                    structured_summary_json=json.dumps(prior_pkt),
                    raw_text_char_count=200,
                )
            )
            db.commit()

        est_res = c.get("/api/v1/tax/estimate?tax_year=2026&scope=household")
        assert est_res.status_code == 200, est_res.text
        est = est_res.json()

        # Zero RSI violations on real engine output
        assert validate_tax_estimate_invariants(est) == []

        # Schedule 2 = NIIT + Additional Medicare, Line 25c credit > 0
        assert est["niit_minor"] > 0
        assert est["additional_medicare_minor"] > 0
        assert est["schedule_2_total_minor"] == est["niit_minor"] + est["additional_medicare_minor"]
        assert est["additional_medicare_withheld_credit_minor"] > 0
        assert est["fed_ltcg_tax_minor"] > 0

        # OBBBA SALT phaseout ($10k floor at >$1M AGI) vs CA Schedule A ($28k mortgage + $18k prop tax + $10k charity = $56k)
        ded = est["deduction_summary"]
        assert ded["salt_cap_minor"] == 1_000_000
        assert ded["fed_itemized_minor"] == 2_800_000 + 1_000_000 + 1_000_000  # $48k
        assert ded["state_itemized_minor"] == 2_800_000 + 1_800_000 + 1_000_000  # $56k (no state income tax, no $10k cap!)
        assert ded["fed_chosen_type"] == "itemized"
        assert ded["state_chosen_type"] == "itemized"

        # Auto-linked prior-year return + CA $1M safe harbor disallowance + 30/40/0/30 CA quarterly split
        assert est["prior_year_source"] == "filed_return"
        assert est["federal_safe_harbor"]["rule_used"] == "110pct_prior_year"
        assert est["state_safe_harbor"]["ca_high_income_disallowed"] is True
        assert est["state_safe_harbor"]["rule_used"] == "90pct_current_year_ca_high_income"
        assert est["safe_harbor_target_minor"] == (
            est["federal_safe_harbor"]["target_minor"] + est["state_safe_harbor"]["target_minor"]
        )
        qs = est["quarterly_schedule"]
        assert len(qs) == 4
        assert qs[2]["state_recommended_minor"] == 0  # CA Q3 is 0%!
        assert sum(q["fed_recommended_minor"] for q in qs) == max(0, est["federal"]["balance_due_minor"])
        assert sum(q["state_recommended_minor"] for q in qs) == max(0, est["state"]["balance_due_minor"])

        # RSU 22% withholding gap & CA $1M cliff in cliff_radar
        cliffs = {cl["id"]: cl for cl in est["cliff_radar"]}
        assert cliffs["ca_1m_safe_harbor"]["status"] == "triggered"
        assert cliffs["rsu_22pct_withholding_gap"]["status"] == "triggered"
        assert cliffs["rsu_22pct_withholding_gap"]["estimated_shortfall_minor"] > 0
        assert cliffs["rsu_22pct_withholding_gap"]["w4_extra_per_paycheck_minor"] > 0

        # Form 1040 trace identities
        f_lines = {ln["line"]: ln["amount_minor"] for ln in est["form_trace"]["federal_lines"]}
        assert f_lines["11"] == est["agi_minor"]
        assert f_lines["15"] == est["fed_taxable_income_minor"]
        assert f_lines["23"] == est["schedule_2_total_minor"]
        assert f_lines["24"] == est["fed_liability_minor"]

        # YoY comparison & Document Carryover Checklist
        assert est["yoy_comparison"]["prior_year"] == 2025
        assert est["yoy_comparison"]["prior_fed_tax_minor"] == 8_000_000
        chk = {(item["form_type"], item["issuer"]): item["status"] for item in est["document_carryover_checklist"]}
        assert chk[("Form W-2", "Synthetic Tech Corp")] == "matched"
        assert chk[("Form 1099-DIV", "Vanguard")] == "missing"

        # What-If Scenario Engine (zero DB mutation)
        scen_res = c.post(
            "/api/v1/tax/scenario",
            headers={"X-CSRF-Token": csrf},
            json={
                "tax_year": 2026,
                "scope": "household",
                "delta_ltcg_minor": 5_000_000,  # +$50k LTCG -> 20% fed + 3.8% NIIT + CA top bracket
            },
        )
        assert scen_res.status_code == 200, scen_res.text
        scen = scen_res.json()
        assert scen["deltas"]["niit_delta_minor"] == 190_000  # 3.8% * $50k
        assert scen["deltas"]["fed_tax_delta_minor"] == 1_000_000 + 190_000  # 20% LTCG + 3.8% NIIT
        assert scen["deltas"]["state_tax_delta_minor"] > 0
        assert scen["deltas"]["total_tax_delta_minor"] == (
            scen["deltas"]["fed_tax_delta_minor"] + scen["deltas"]["state_tax_delta_minor"]
        )
        # Verify profile was NOT mutated
        assert c.get("/api/v1/tax/profile?tax_year=2026").json()["long_term_cap_gains_minor"] == 8_000_000


def test_v3230_all_6_new_tax_rsi_invariants_catch_violations() -> None:
    """All 6 new v3.23.0 RSI tax invariants fire cleanly on corrupted estimates."""
    bad_est = {
        "tax_year": 2026,
        "tax_regime": "us",
        "data_source": "paystubs",
        "filing_status": "mfj",
        "annualized_gross_minor": 40_000_000,
        "agi_minor": 35_000_000,
        "fed_taxable_income_minor": 30_000_000,
        "fed_liability_minor": 7_000_000,
        "state_liability_minor": 2_000_000,
        "total_liability_minor": 9_000_000,
        "projected_total_withheld_minor": 8_000_000,
        "net_balance_due_minor": 1_000_000,
        # 1. TAX_LTCG_PREFERENTIAL_BOUND: LTCG tax > 20% of $50k
        "preferential_income_minor": 5_000_000,
        "fed_ltcg_tax_minor": 1_500_000,
        # 2. TAX_NIIT_FORMULA_IDENTITY: NII $50k @ $350k MAGI -> should be $1,900 (190_000), not 50_000
        "nii_minor": 5_000_000,
        "niit_minor": 50_000,
        "additional_medicare_minor": 90_000,
        # 3. TAX_SCHEDULE2_TOTAL_IDENTITY: 999 != 50_000 + 90_000
        "schedule_2_total_minor": 999,
        # 4. TAX_SALT_CAP_BOUND: deductible SALT > cap
        "deduction_summary": {"salt_cap_minor": 1_000_000, "fed_salt_deductible_minor": 2_500_000},
        # 5. TAX_SAFE_HARBOR_SPLIT_IDENTITY: top-level != fed + state
        "safe_harbor_target_minor": 5_000_000,
        "safe_harbor_gap_minor": 0,
        "federal_safe_harbor": {"target_minor": 4_000_000, "gap_minor": 100_000},
        "state_safe_harbor": {"target_minor": 2_000_000, "gap_minor": 50_000},
    }
    codes = {v["code"] for v in validate_tax_estimate_invariants(bad_est)}
    assert "TAX_LTCG_PREFERENTIAL_BOUND" in codes
    assert "TAX_NIIT_FORMULA_IDENTITY" in codes
    assert "TAX_SCHEDULE2_TOTAL_IDENTITY" in codes
    assert "TAX_SALT_CAP_BOUND" in codes
    assert "TAX_SAFE_HARBOR_SPLIT_IDENTITY" in codes

    # 6. TAX_MARGINAL_GE_EFFECTIVE
    bad_marg = {
        "tax_year": 2026,
        "tax_regime": "us",
        "data_source": "paystubs",
        "filing_status": "mfj",
        "annualized_gross_minor": 20_000_000,
        "agi_minor": 20_000_000,
        "fed_taxable_income_minor": 16_000_000,
        "fed_liability_minor": 3_000_000,
        "state_liability_minor": 0,
        "total_liability_minor": 3_000_000,
        "projected_total_withheld_minor": 3_000_000,
        "net_balance_due_minor": 0,
        "niit_minor": 0,
        "additional_medicare_minor": 0,
        "fed_ltcg_tax_minor": 0,
        "federal": {"effective_rate_bps": 1800},
        "marginal_rates": {"fed_ordinary_marginal_bps": 1200},
    }
    assert "TAX_MARGINAL_GE_EFFECTIVE" in {v["code"] for v in validate_tax_estimate_invariants(bad_marg)}
