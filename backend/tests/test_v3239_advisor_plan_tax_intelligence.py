"""Synthetic tests for v3.23.9 Track B: Deep, Dollar-Quantified Advisor Plan & Tax Intelligence (SEC-01)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import (
    Holding,
    HouseholdDependent,
    PaystubSnapshot,
    ProjectionMilestone,
    Security,
    TaxProfile,
    User,
    VaultDocument,
)
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.advisor_chat_service import (
    _build_structured_meta,
    _build_system_prompt,
    build_financial_context_snapshot,
)


def test_v3239_advisor_forecast_monte_carlo_tax_cliffs_prompt_and_routing(tmp_path: Path, monkeypatch) -> None:
    """Verify enriched Forecast/Monte Carlo slice, Tax cliff_radar slice, Strategic Analysis prompt, and intent-aware routing/followups."""
    monkeypatch.setenv("FIN_QUOTE_PROVIDER", "offline")
    app = create_app(Settings(data_dir=tmp_path / "vault_v3239", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3239 Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 80_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        cur_yr = date.today().year
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            alex.birth_year = 1988
            alex.employment_status = "employed"
            alex.employer_name = "Synthetic Tech"
            alex.job_title = "Staff Engineer"
            alex.annual_compensation_minor = 45_000_000
            alex.target_retirement_age = 52
            alex.notes = "Prefers low-cost index funds and Mega Backdoor Roth"
            db.add(
                HouseholdDependent(
                    household_id=alex.household_id,
                    name="Riley Synthetic",
                    birth_year=cur_yr - 5,
                    relationship="child",
                )
            )
            db.add(
                TaxProfile(
                    household_id=alex.household_id,
                    tax_year=cur_yr,
                    filing_status="mfj",
                    state="CA",
                    mortgage_interest_minor=2_400_000,
                    property_tax_minor=1_800_000,
                    charitable_contributions_minor=600_000,
                )
            )
            db.add(
                VaultDocument(
                    household_id=alex.household_id,
                    owner_user_id=alex.id,
                    series_key="synth-equity-xlsx",
                    version_number=1,
                    category="portfolio_statements",
                    title="2026 Equity Vesting Schedule",
                    document_date=f"{cur_yr}-03-15",
                    filename="vesting.xlsx",
                    file_ext=".xlsx",
                    sha256="b" * 64,
                    byte_size=4096,
                    visibility="household",
                    structured_summary_json=json.dumps(
                        {
                            "institution": "Synthetic Equity Portal",
                            "summary": "Quarterly RSU vesting schedule through 2029",
                            "sheet_names": ["Vesting", "Taxes"],
                        }
                    ),
                    raw_text_char_count=512,
                )
            )

            sec_qqq = Security(symbol="QQQ", name="Invesco QQQ Trust", asset_class="us_equity")
            db.add(sec_qqq)
            db.flush()
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec_qqq.id,
                    quantity_decimal="2000",
                    unit_price_decimal="400.00",
                    market_value_minor=80_000_000,
                    cost_basis_minor=50_000_000,
                    quote_source="manual",
                )
            )
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=cur_yr,
                    source_type="manual",
                    employer_name="Synthetic Tech",
                    pay_date=date(cur_yr, 6, 30),
                    pay_periods_per_year=24,
                    periods_elapsed=12,
                    ytd_gross_minor=49_000_000,       # $980k annualized -> approaching $1M CA cliffs!
                    ytd_fed_withheld_minor=16_000_000,
                    ytd_ca_withheld_minor=4_800_000,
                    ytd_pretax_401k_minor=1_225_000,
                    ytd_pretax_hsa_minor=400_000,
                )
            )
            db.add(
                ProjectionMilestone(
                    household_id=alex.household_id,
                    title="Early Retirement",
                    category="retirement",
                    target_year=cur_yr + 12,
                    target_amount_minor=500_000_000,
                )
            )
            db.commit()

            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-v3239")

            # 1. Plan / P90 query triggers enriched Forecast slice + Monte Carlo P10/P50/P90 slice
            plan_ctx, _tags, plan_srcs, plan_metrics = build_financial_context_snapshot(
                db, ctx, scope="household", context_preset="all", query="How do I capture the P90 spread in my retirement plan?"
            )
            assert "DRIP" in plan_ctx
            assert "10Y Model (10y_actual_holdings)" in plan_ctx
            assert "QQQ" in plan_ctx
            assert "Early Retirement" in plan_ctx
            assert "Monte Carlo Simulation" in plan_ctx
            assert "P90-P50 spread" in plan_ctx
            assert "monte_carlo" in plan_metrics

            # Non-plan simple lookup skips Monte Carlo for speed
            _nw_ctx, _t2, _s2, nw_metrics = build_financial_context_snapshot(
                db, ctx, scope="household", context_preset="all", query="What is my net worth?"
            )
            assert "monte_carlo" not in nw_metrics

            # 2. Tax query includes cliff_radar CRITICAL / APPROACHING CLIFFS with headroom & priority
            tax_ctx, _t3, tax_srcs, tax_metrics = build_financial_context_snapshot(
                db, ctx, scope="household", context_preset="all", query="How do I stay under my CA $1M tax cliff?"
            )
            assert "CRITICAL / APPROACHING CLIFFS:" in tax_ctx
            assert "CA $1M Safe Harbor Disallowance" in tax_ctx
            assert "priority=critical" in tax_ctx
            assert "headroom $" in tax_ctx

            # 3. _build_system_prompt includes Strategic / Advisory Analysis Mode with dollar-quantified levers
            sys_prompt = _build_system_prompt("household", "tax", tax_ctx)
            assert "Strategic / Advisory Analysis Mode" in sys_prompt
            assert "Concrete Levers" in sys_prompt
            assert "NEVER give generic textbook advice without exact household math" in sys_prompt
            assert "Key Tradeoff / Nuance" in sys_prompt

            # 4. Intent-aware routing & specific follow-ups in preset='all'
            tax_meta = _build_structured_meta(
                query="How do I stay under my CA $1M tax cliff?",
                preset="all",
                scope="household",
                metrics=tax_metrics,
                citations=tax_srcs,
                model_used="gemma4",
                provider_used="ollama",
            )
            assert tax_meta["suggested_actions"][0]["label"] == "Open Tax Center"
            assert tax_meta["suggested_actions"][0]["route"] == "/tax"
            assert any("$" in q for q in tax_meta["follow_ups"])

            plan_meta = _build_structured_meta(
                query="How do I capture the P90 spread in my retirement plan?",
                preset="all",
                scope="household",
                metrics=plan_metrics,
                citations=plan_srcs,
                model_used="gemma4",
                provider_used="ollama",
            )
            assert plan_meta["suggested_actions"][0]["label"] == "Open Forecast"
            assert plan_meta["suggested_actions"][0]["route"] == "/forecast"
            assert any("P50→P90" in q or "DRIP" in q or "horizon" in q for q in plan_meta["follow_ups"])

            # 5. Full Raw + Distilled Context Addendum (#1359)
            assert "Household Profiles & Dependents" in plan_ctx
            assert "Staff Engineer" in plan_ctx
            assert "Prefers low-cost index funds and Mega Backdoor Roth" in plan_ctx
            assert "Riley Synthetic" in plan_ctx
            assert f"Tax Inputs & Paystubs ({cur_yr})" in plan_ctx
            assert "Mortgage Int $24,000" in plan_ctx
            assert "Charitable $6,000" in plan_ctx
            assert "Basis $500,000, Unrealized G/L $300,000" in plan_ctx
            assert "Distilled: Quarterly RSU vesting schedule through 2029" in plan_ctx
