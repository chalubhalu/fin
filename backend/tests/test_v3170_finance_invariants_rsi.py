"""RSI First-Principles Financial Invariants & Metamorphic Test Suite (v3.17.0, SEC-01 synthetic data)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Category, Holding, PaystubSnapshot, Security, TaxProfile, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.analytics.cashflow_sankey import compute_cashflow_summary
from app.services.finance_audit_service import run_first_principles_audit
from app.services.finance_invariants import (
    validate_cashflow_summary_invariants,
    validate_forecast_invariants,
    validate_paystub_sanity,
    validate_tax_estimate_invariants,
)
from app.services.projection_service import simulate_forecast
from app.services.tax_service import compute_tax_estimate


def test_paystub_sanity_catches_hours_as_gross_trap_and_audit_flags_fail(tmp_path: Path) -> None:
    """$80 gross with $25,000 withheld triggers PAYSTUB_SUSPICIOUS_LOW_GROSS & PAYSTUB_WITHHOLDING_EXCEEDS_GROSS and fails audit."""
    viols = validate_paystub_sanity(
        ytd_gross_minor=8_000,         # $80.00 (hours-as-gross parser trap!)
        ytd_fed_withheld_minor=2_000_000,
        ytd_ca_withheld_minor=500_000,
        ytd_pretax_401k_minor=2_350_000,
        ytd_pretax_hsa_minor=0,
        pay_periods_per_year=24,
        periods_elapsed=24,
    )
    codes = {v["code"] for v in viols}
    assert "PAYSTUB_SUSPICIOUS_LOW_GROSS" in codes
    assert "PAYSTUB_WITHHOLDING_EXCEEDS_GROSS" in codes
    assert "PAYSTUB_PRETAX_EXCEEDS_GROSS" in codes

    # Also verify run_first_principles_audit flags tax_paystub_sanity as fail
    app = create_app(Settings(data_dir=tmp_path / "vault_bad_stub", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Bad Stub Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=date.today().year,
                    source_type="pdf_upload",
                    employer_name="Acme Corp",
                    pay_date=date(date.today().year, 12, 26),
                    pay_periods_per_year=24,
                    periods_elapsed=24,
                    is_full_year_summary=True,
                    ytd_gross_minor=8_000,
                    ytd_fed_withheld_minor=2_000_000,
                    ytd_ca_withheld_minor=500_000,
                )
            )
            db.commit()
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-bad-stub")
            audit = run_first_principles_audit(db, ctx, scope="household")
            chk = next(ch for ch in audit["checks"] if ch["id"] == "tax_paystub_sanity")
            assert chk["status"] == "fail"
            assert audit["fail_count"] >= 1


@pytest.mark.parametrize(
    ("filing_status", "state"),
    [
        ("single", "CA"),
        ("mfj", "CA"),
        ("single", "TX"),
        ("mfj", "TX"),
        ("non_us", "CA"),
    ],
)
def test_tax_accounting_identities_across_filing_statuses_and_states(
    tmp_path: Path, filing_status: str, state: str
) -> None:
    """Tax estimate satisfies all accounting identities across single/mfj/CA/TX/non_us."""
    app = create_app(Settings(data_dir=tmp_path / f"vault_tax_{filing_status}_{state}", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Tax Matrix",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        tax_yr = date.today().year
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            prof = db.scalar(select(TaxProfile).where(TaxProfile.household_id == alex.household_id))
            if prof is None:
                prof = TaxProfile(household_id=alex.household_id, filing_status=filing_status, state=state)
                db.add(prof)
            else:
                prof.filing_status = filing_status
                prof.state = state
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
                    ytd_gross_minor=20_000_000,
                    ytd_fed_withheld_minor=3_500_000,
                    ytd_ca_withheld_minor=1_200_000 if state == "CA" else 0,
                    ytd_pretax_401k_minor=2_350_000,
                    ytd_pretax_hsa_minor=400_000,
                )
            )
            db.commit()
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-tax-mat")
            est = compute_tax_estimate(db, ctx, tax_year=tax_yr, scope="household")
            assert validate_tax_estimate_invariants(est) == []


def test_rsi_full_synthetic_household_audit_cashflow_scaling_and_forecast_monotonicity(tmp_path: Path) -> None:
    """Realistic clean synthetic household passes all 19 first-principles checks with 0 failures and satisfies all metamorphic invariants."""
    app = create_app(Settings(data_dir=tmp_path / "vault_rsi_clean", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic RSI Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 40_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Cashflow model with positive savings
        c.put(
            "/api/v1/cashflow/model",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {"name": "Alex Salary", "amount_minor": 1_500_000, "cadence": "monthly", "owner": "Alex"},
                ],
                "fixed_expenses": [{"name": "Housing", "monthly_amount_minor": 300_000}],
                "everyday_expenses": {"low_minor": 200_000, "typical_minor": 250_000, "high_minor": 300_000, "categories": []},
                "sporadic_buckets": [],
            },
        )

        # Add household sabbatical + retirement milestones
        base_yr = date.today().year
        c.post(
            "/api/v1/projections/milestones",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "Sabbatical Year",
                "category": "sabbatical",
                "target_year": base_yr + 3,
                "target_amount_minor": 10_000_000,
                "impact_minor": 0,
            },
        )
        c.post(
            "/api/v1/projections/milestones",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "Household Retirement",
                "category": "retirement",
                "target_year": base_yr + 12,
                "target_amount_minor": 200_000_000,
                "impact_minor": 0,
            },
        )

        today = date.today()
        cur_month = f"{today.year:04d}-{today.month:02d}"
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            sec = Security(symbol="VTI", name="Total Stock ETF", asset_class="us_equity")
            cat = Category(household_id=alex.household_id, name="Groceries", group_type="expense")
            db.add_all([sec, cat])
            db.flush()
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec.id,
                    quantity_decimal="1600.0000",
                    unit_price_decimal="250.0000",
                    market_value_minor=40_000_000,
                    cost_basis_minor=30_000_000,
                    quote_source="manual",
                )
            )
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=today.year,
                    source_type="pdf_upload",
                    employer_name="Acme Corp",
                    pay_date=date(today.year, 12, 26),
                    pay_periods_per_year=24,
                    periods_elapsed=24,
                    is_full_year_summary=True,
                    ytd_gross_minor=18_000_000,
                    ytd_fed_withheld_minor=3_200_000,
                    ytd_ca_withheld_minor=1_100_000,
                    ytd_pretax_401k_minor=2_350_000,
                    ytd_employer_401k_match_minor=900_000,
                    ytd_pretax_hsa_minor=400_000,
                )
            )
            for idx in range(4):
                db.add(
                    Transaction(
                        household_id=alex.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint=f"fp-rsi-groc-{idx}",
                        posted_date=date(today.year, today.month, min(28, 2 + idx * 5)),
                        amount_minor=-50_000,
                        category_id=cat.id,
                        merchant_raw="Fresh Market",
                        merchant_normalized="Fresh Market",
                        description_raw="Fresh Market",
                    )
                )
            db.commit()

            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-rsi")

            # 1) Cashflow accounting & 1m/3m/6m/12m scaling invariance
            cf1 = compute_cashflow_summary(db, ctx, "household", cur_month, months=1, source="auto")
            assert validate_cashflow_summary_invariants(cf1) == []
            for m_span in (3, 6, 12):
                cf_n = compute_cashflow_summary(db, ctx, "household", cur_month, months=m_span, source="auto")
                assert validate_cashflow_summary_invariants(cf_n) == []
                assert cf_n["income_minor"] == cf1["income_minor"] * m_span

            # 2) Forecast monotonicity (Low < Typical < High, DRIP Off < DRIP On, real <= nominal, milestones)
            fc_low = simulate_forecast(db, ctx, "household", override_cashflow_scenario="low", override_use_cashflow_savings=True)
            fc_typ = simulate_forecast(db, ctx, "household", override_cashflow_scenario="typical", override_use_cashflow_savings=True)
            fc_high = simulate_forecast(db, ctx, "household", override_cashflow_scenario="high", override_use_cashflow_savings=True)
            assert fc_low["ending_nominal_net_worth_minor"] < fc_typ["ending_nominal_net_worth_minor"] < fc_high["ending_nominal_net_worth_minor"]

            fc_off = simulate_forecast(db, ctx, "household", reinvest_dividends=False)
            fc_on = simulate_forecast(db, ctx, "household", reinvest_dividends=True)
            assert fc_off["ending_nominal_net_worth_minor"] < fc_on["ending_nominal_net_worth_minor"]
            assert validate_forecast_invariants(fc_on, [], []) == []

            # 3) Full 21-check first-principles audit returns 0 failures!
            audit = run_first_principles_audit(db, ctx, scope="household", month=cur_month)
            assert audit["total_checks"] == 27
            assert audit["fail_count"] == 0, [ch for ch in audit["checks"] if ch["status"] == "fail"]
            assert audit["overall_status"] == "pass"
