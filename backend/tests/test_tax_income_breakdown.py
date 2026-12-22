"""Tests for v3.15.0: Tax Income & YTD Summary Breakdown (included vs superseded paystubs, filed-return fallback) (SEC-01)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import PaystubSnapshot, TaxProfile, User, VaultDocument
from app.main import create_app


def test_tax_estimate_income_breakdown_included_and_superseded_paystubs(tmp_path: Path) -> None:
    """3 uploaded YTD summaries (2 for Partner A, 1 for Partner B) + other_income -> 2 included, 1 superseded, exact sum."""
    app = create_app(Settings(data_dir=tmp_path / "vault_tax_bd", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_r = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Breakdown Household",
                "display_name": "Partner A",
                "email": "partner_a@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert init_r.status_code in (200, 201), init_r.text

        tax_yr = 2026
        with Session(app.state.vault_runtime.engine) as db:
            partner_a = db.scalar(select(User).where(User.email == "partner_a@example.com"))
            assert partner_a is not None
            partner_b = User(
                household_id=partner_a.household_id,
                display_name="Partner B",
                email="partner_b@example.com",
                password_hash=partner_a.password_hash,
                role="member",
            )
            db.add(partner_b)
            db.flush()

            prof = db.scalar(select(TaxProfile).where(TaxProfile.household_id == partner_a.household_id))
            if prof is None:
                prof = TaxProfile(
                    household_id=partner_a.household_id,
                    filing_status="mfj",
                    state="CA",
                    other_income_minor=1_500_000,  # $15,000
                )
                db.add(prof)
            else:
                prof.other_income_minor = 1_500_000

            # Partner A — older snapshot (should be superseded)
            stub_a_old = PaystubSnapshot(
                household_id=partner_a.household_id,
                partner_user_id=partner_a.id,
                tax_year=tax_yr,
                source_type="pdf_upload",
                employer_name="Acme Corp",
                pay_date=date(tax_yr, 6, 30),
                pay_periods_per_year=24,
                periods_elapsed=12,
                is_full_year_summary=False,
                ytd_gross_minor=10_000_000,
                ytd_fed_withheld_minor=1_800_000,
                ytd_ca_withheld_minor=600_000,
                ytd_pretax_401k_minor=1_000_000,
            )
            # Partner A — newer full-year snapshot (should be included)
            stub_a_new = PaystubSnapshot(
                household_id=partner_a.household_id,
                partner_user_id=partner_a.id,
                tax_year=tax_yr,
                source_type="pdf_upload",
                employer_name="Acme Corp",
                pay_date=date(tax_yr, 12, 26),
                pay_periods_per_year=24,
                periods_elapsed=24,
                is_full_year_summary=True,
                ytd_gross_minor=22_000_000,
                ytd_fed_withheld_minor=4_200_000,
                ytd_ca_withheld_minor=1_400_000,
                ytd_pretax_401k_minor=2_350_000,
            )
            # Partner B — mid-year snapshot (annualized, included)
            stub_b = PaystubSnapshot(
                household_id=partner_a.household_id,
                partner_user_id=partner_b.id,
                tax_year=tax_yr,
                source_type="pdf_upload",
                employer_name="Globex LLC",
                pay_date=date(tax_yr, 6, 30),
                pay_periods_per_year=24,
                periods_elapsed=12,
                is_full_year_summary=False,
                ytd_gross_minor=8_000_000,
                ytd_fed_withheld_minor=1_200_000,
                ytd_ca_withheld_minor=400_000,
                ytd_pretax_401k_minor=1_000_000,
            )
            db.add_all([stub_a_old, stub_a_new, stub_b])
            db.commit()
            stub_a_old_id = stub_a_old.id
            stub_a_new_id = stub_a_new.id
            stub_b_id = stub_b.id

        res = c.get("/api/v1/tax/estimate", params={"tax_year": tax_yr, "scope": "household"})
        assert res.status_code == 200, res.text
        est = res.json()
        bd = est["income_breakdown"]

        assert len(bd["included_paystubs"]) == 2
        assert len(bd["superseded_paystubs"]) == 1

        sup = bd["superseded_paystubs"][0]
        assert sup["id"] == stub_a_old_id
        assert sup["partner_name"] == "Partner A"
        assert sup["employer_name"] == "Acme Corp"
        assert sup["pay_date"] == f"{tax_yr}-06-30"
        assert sup["reason"] == "superseded_by_newer"
        assert sup["superseded_by_id"] == stub_a_new_id

        inc_by_id = {x["id"]: x for x in bd["included_paystubs"]}
        assert set(inc_by_id.keys()) == {stub_a_new_id, stub_b_id}
        assert inc_by_id[stub_a_new_id]["annualization_mode"] == "as_is"
        assert inc_by_id[stub_a_new_id]["counted_gross_minor"] == 22_000_000
        assert inc_by_id[stub_b_id]["annualization_mode"] == "annualized"
        assert inc_by_id[stub_b_id]["counted_gross_minor"] == 16_000_000

        assert bd["other_income_minor"] == 1_500_000
        assert bd["w2_gross_total_minor"] == 38_000_000
        assert sum(x["counted_gross_minor"] for x in bd["included_paystubs"]) + bd["other_income_minor"] == est["annualized_gross_minor"]
        assert bd["total_gross_minor"] == est["annualized_gross_minor"]
        assert bd["fed_deduction_minor"] > 0
        assert bd["fed_deduction_type"] == "standard"
        assert bd["selection_rule"] == "Latest YTD summary per partner for the selected tax year"


def test_tax_estimate_income_breakdown_filed_return_only(tmp_path: Path) -> None:
    """When no paystubs exist but a valid filed_return packet exists, income_breakdown reports filed-return actuals cleanly."""
    app = create_app(Settings(data_dir=tmp_path / "vault_tax_fr", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Return Household",
                "display_name": "Partner A",
                "email": "partner_a@example.com",
                "passphrase": "passphrase123456",
            },
        )
        tax_yr = 2025
        from app.services.tax_packet_parser import TAX_PACKET_PARSER_VERSION

        with Session(app.state.vault_runtime.engine) as db:
            partner_a = db.scalar(select(User).where(User.email == "partner_a@example.com"))
            assert partner_a is not None
            summary = {
                "tax_packet": {
                    "parser_version": TAX_PACKET_PARSER_VERSION,
                    "tax_year": tax_yr,
                    "page_count": 6,
                    "actuals": {
                        "fed_agi_minor": 30_000_000,
                        "fed_wages_minor": 31_000_000,
                        "fed_total_tax_minor": 5_500_000,
                        "ca_total_tax_minor": 2_200_000,
                        "fed_refund_minor": 100_000,
                        "fed_owed_minor": 0,
                    },
                    "sub_documents": [{"form_type": "1040", "title": "Form 1040", "page_start": 1, "page_end": 2}],
                    "insights": [],
                }
            }
            db.add(
                VaultDocument(
                    household_id=partner_a.household_id,
                    owner_user_id=partner_a.id,
                    series_key="tax-2025",
                    version_number=1,
                    category="tax_returns",
                    title="2025 Federal 1040 Return",
                    document_date="2026-04-01",
                    filename="2025_1040.pdf",
                    file_ext="pdf",
                    sha256="b" * 64,
                    byte_size=24000,
                    visibility="household",
                    structured_summary_json=json.dumps(summary),
                    raw_text_char_count=1200,
                )
            )
            db.commit()

        res = c.get("/api/v1/tax/estimate", params={"tax_year": tax_yr, "scope": "household"})
        assert res.status_code == 200, res.text
        est = res.json()
        assert est["filed_return"] is not None
        bd = est["income_breakdown"]
        assert bd["included_paystubs"] == []
        assert bd["superseded_paystubs"] == []
        assert bd["w2_gross_total_minor"] == 0
        assert bd["total_gross_minor"] == 31_000_000
        assert bd["selection_rule"] == "Derived from filed tax return actuals"
