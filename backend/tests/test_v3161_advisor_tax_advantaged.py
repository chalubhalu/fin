"""Tests for v3.16.1: Tax-Advantaged Maximization & IRS Statutory Limits Exposed to Advisor (SEC-01 synthetic data)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import PaystubSnapshot, TaxProfile, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.advisor_chat_service import build_financial_context_snapshot
from app.services.tax_service import compute_tax_estimate


def test_tax_advantaged_maxed_utilization_and_advisor_context_slice(tmp_path: Path) -> None:
    """Maxed 401(k) EE ($24,500), 415(c) ($72,000), and Family HSA ($8,750) surface as MAXED in Tax & Advisor."""
    app = create_app(Settings(data_dir=tmp_path / "vault_tax_adv", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_r = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Maxed Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert init_r.status_code in (200, 201), init_r.text

        tax_yr = date.today().year
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            prof = db.scalar(select(TaxProfile).where(TaxProfile.household_id == alex.household_id))
            if prof is None:
                prof = TaxProfile(household_id=alex.household_id, filing_status="mfj", state="CA")
                db.add(prof)
            else:
                prof.filing_status = "mfj"
                prof.state = "CA"

            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=tax_yr,
                    source_type="pdf_upload",
                    employer_name="Acme Corp",
                    pay_date=date(tax_yr, 12, 26),
                    pay_periods_per_year=24,
                    periods_elapsed=24,
                    is_full_year_summary=True,
                    ytd_gross_minor=25_000_000,
                    ytd_fed_withheld_minor=5_000_000,
                    ytd_ca_withheld_minor=2_000_000,
                    ytd_pretax_401k_minor=2_450_000,       # $24,500 (2026 EE limit MAXED)
                    ytd_employer_401k_match_minor=1_225_000,  # $12,250
                    ytd_aftertax_401k_minor=3_525_000,     # $35,250 -> $72,000 415(c) MAXED
                    ytd_pretax_hsa_minor=775_000,          # $7,750 EE
                    ytd_hsa_er_seed_minor=100_000,         # $1,000 ER Seed -> $8,750 Family HSA MAXED
                    ytd_pretax_health_fsa_minor=150_000,   # $1,500 Health FSA
                )
            )
            db.commit()

            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-tax-adv")
            est = compute_tax_estimate(db, ctx, tax_year=tax_yr, scope="household")

            assert est["pretax_401k_minor"] == 2_450_000
            assert est["pretax_hsa_minor"] == 775_000
            assert est["hsa_er_seed_minor"] == 100_000

            util = est["tax_advantaged_utilization"]
            assert util["tax_year"] == tax_yr
            assert len(util["per_partner"]) == 1
            p0 = util["per_partner"][0]
            assert p0["partner_name"] == "Alex"
            assert p0["ee_401k_minor"] == 2_450_000
            assert p0["ee_401k_limit_minor"] == 2_450_000
            assert p0["ee_401k_remaining_minor"] == 0
            assert p0["ee_401k_maxed"] is True
            assert p0["total_415c_minor"] == 7_200_000
            assert p0["limit_415c_minor"] == 7_200_000
            assert p0["remaining_415c_minor"] == 0
            assert p0["maxed_415c"] is True

            hh_hsa = util["household_hsa"]
            assert hh_hsa["total_hsa_minor"] == 875_000
            assert hh_hsa["hsa_limit_minor"] == 875_000
            assert hh_hsa["hsa_remaining_minor"] == 0
            assert hh_hsa["hsa_maxed"] is True
            assert util["health_fsa_minor"] == 150_000

            # Verify Advisor context snapshot includes dedicated tax_advantaged slice with MAXED & statutory limits
            context_text, _tags, sources, _metrics = build_financial_context_snapshot(
                db, ctx, scope="household", query="Are my 401k and HSA contributions maximized?", context_preset="all"
            )
            adv_slice = next((s for s in sources if s.get("section_label") == "IRS limits"), None)
            assert adv_slice is not None
            assert f"Tax-Advantaged Contributions ({tax_yr})" in adv_slice["title"]
            assert "MAXED" in context_text
            assert "$24,500" in context_text
            assert "$72,000" in context_text
            assert "$8,750" in context_text
            assert "Health FSA: $1,500" in context_text
