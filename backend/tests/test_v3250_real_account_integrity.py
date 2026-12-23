"""Synthetic tests for v3.25.0 Track B: Real-Account Data Integrity Fixes (SEC-01)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import (
    Account,
    AccountLiabilityDetail,
    CashflowModelRecord,
    Holding,
    PaystubSnapshot,
    PortfolioStatement,
    Security,
    User,
    VaultDocument,
)
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.advisor_chat_service import _build_system_prompt, _contextual_fallback_followups
from app.services.analytics.shared import _classify_portfolio_account_type
from app.services.cashflow.flex_budget import get_cashflow_model
from app.services.tax_service import compute_tax_estimate


def test_v3250_all_real_account_integrity_fixes(tmp_path: Path, monkeypatch) -> None:
    """Verify cashflow W-2 dedup & default tax, accounts live holdings parity, filed-year tax intelligence, portfolio classification/gainers/inflows, events kind, and advisor followups/prompt."""
    monkeypatch.setenv("FIN_QUOTE_PROVIDER", "offline")
    app = create_app(Settings(data_dir=tmp_path / "vault_v3250", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3250 Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # Create investment brokerage account whose raw cash balance is $5 (500 minor) but holdings are $500,000!
        # Also set subtype='cash' to test that investment accounts NEVER misclassify as bank_accounts!
        brok1_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage One",
                "account_class": "investment",
                "account_subtype": "cash",
                "is_liability": False,
                "current_balance_minor": 500,  # $5 cash sweep
                "visibility": "household",
            },
        ).json()["id"]

        brok2_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Synthetic Brokerage Two",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 20_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        card_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Sapphire Card",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 120_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-v3250")

            # 1. Cashflow Modeler: duplicate W-2 streams for same partner (one untaxed 0.0%, one taxed 32%)
            cf_rec = CashflowModelRecord(
                household_id=alex.household_id,
                income_streams_json=json.dumps(
                    [
                        {
                            "id": "w2-1",
                            "name": "Alex W-2",
                            "owner_user_id": alex.id,
                            "cadence": "monthly",
                            "amount_minor": 2_000_000,
                            "effective_tax_bps": 3200,
                            "source_document_id": "doc-1",
                        },
                        {
                            "id": "w2-2",
                            "name": "  alex w-2 ",
                            "owner_user_id": alex.id,
                            "cadence": "monthly",
                            "amount_minor": 2_000_000,
                            "auto_fed": True,
                        },
                        {
                            "id": "w2-untaxed",
                            "name": "Bonus W-2",
                            "owner_user_id": alex.id,
                            "cadence": "monthly",
                            "amount_minor": 500_000,
                            "auto_fed": True,
                        },
                    ]
                ),
                fixed_expenses_json="[]",
                everyday_expenses_json='{"low_minor":0,"typical_minor":0,"high_minor":0,"categories":[]}',
                sporadic_buckets_json="[]",
            )
            db.add(cf_rec)

            # 2. Holdings across TWO brokerage accounts with the SAME ticker VOO (tests live repricing + Top Gainers dedup)
            sec_voo = Security(symbol="VOO", name="Vanguard S&P 500 ETF", asset_class="us_equity")
            db.add(sec_voo)
            db.flush()
            db.add_all(
                [
                    Holding(
                        account_id=brok1_id,
                        security_id=sec_voo.id,
                        quantity_decimal="1000",
                        unit_price_decimal="500.00",
                        market_value_minor=50_000_000,  # $500k
                        cost_basis_minor=35_000_000,
                        quote_source="manual",
                    ),
                    Holding(
                        account_id=brok2_id,
                        security_id=sec_voo.id,
                        quantity_decimal="400",
                        unit_price_decimal="500.00",
                        market_value_minor=20_000_000,  # $200k
                        cost_basis_minor=15_000_000,
                        quote_source="manual",
                    ),
                ]
            )

            # 3. Multiple sequential PortfolioStatements for the SAME account (must NOT double-count ending value!)
            db.add_all(
                [
                    PortfolioStatement(
                        household_id=alex.household_id,
                        account_id=brok1_id,
                        period_start=date(2026, 1, 1),
                        period_end=date(2026, 1, 31),
                        beginning_value_minor=45_000_000,
                        ending_value_minor=47_000_000,
                        net_contributions_minor=1_000_000,
                        dividends_minor=50_000,
                        organic_growth_minor=1_000_000,
                        growth_bps=220,
                        source_type="manual",
                    ),
                    PortfolioStatement(
                        household_id=alex.household_id,
                        account_id=brok1_id,
                        period_start=date(2026, 2, 1),
                        period_end=date(2026, 2, 28),
                        beginning_value_minor=47_000_000,
                        ending_value_minor=50_000_000,
                        net_contributions_minor=1_000_000,
                        dividends_minor=50_000,
                        organic_growth_minor=2_000_000,
                        growth_bps=420,
                        source_type="manual",
                    ),
                ]
            )

            # 4. Filed 2025 tax return (no 2025 paystubs!) -> marginal_rates & cliffs must reflect real $450k AGI, NOT 10%/1%!
            filed_2025 = {
                "tax_packet": {
                    "parser_version": 7,
                    "tax_year": 2025,
                    "page_count": 4,
                    "actuals": {
                        "fed_wages_minor": 44_000_000,
                        "fed_agi_minor": 45_000_000,
                        "fed_taxable_income_minor": 42_000_000,
                        "fed_total_tax_minor": 9_500_000,
                        "fed_withheld_minor": 9_000_000,
                        "fed_owed_minor": 500_000,
                        "ca_agi_minor": 45_000_000,
                        "ca_taxable_income_minor": 43_800_000,
                        "ca_total_tax_minor": 3_600_000,
                        "ca_withheld_minor": 3_500_000,
                        "ca_owed_minor": 100_000,
                    },
                    "sub_documents": [{"form_type": "Form 1040", "title": "Form 1040", "page_start": 1, "page_end": 2}],
                    "insights": [],
                }
            }
            db.add(
                VaultDocument(
                    household_id=alex.household_id,
                    owner_user_id=alex.id,
                    series_key="filed-2025-v3250",
                    version_number=1,
                    category="tax_returns",
                    title="2025 Filed Return",
                    document_date="2026-04-01",
                    filename="2025_return.pdf",
                    file_ext=".pdf",
                    sha256="1" * 64,
                    byte_size=2048,
                    visibility="household",
                    structured_summary_json=json.dumps(filed_2025),
                    raw_text_char_count=400,
                )
            )

            # 5. Current-year paystub to verify partner_display_name != "Partner"
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=2026,
                    source_type="manual",
                    employer_name="Synthetic Tech",
                    pay_date=date(2026, 6, 30),
                    pay_periods_per_year=24,
                    periods_elapsed=12,
                    ytd_gross_minor=15_000_000,
                    ytd_fed_withheld_minor=3_000_000,
                    ytd_ca_withheld_minor=1_000_000,
                    ytd_pretax_401k_minor=1_225_000,
                    ytd_aftertax_401k_minor=500_000,
                )
            )

            # 6. Liability due date -> events kind must be "bill_due", NOT "tax_deadline"
            db.add(
                AccountLiabilityDetail(
                    household_id=alex.household_id,
                    account_id=card_id,
                    liability_type="credit_card",
                    next_payment_due_date=(date.today() + timedelta(days=5)).isoformat(),
                    minimum_payment_minor=15_000,
                    is_overdue=False,
                )
            )
            db.commit()

            # --- ASSERTIONS ---
            # #1 Cashflow W-2 dedup + default tax rate
            cf_model = get_cashflow_model(db, ctx, scope="household")
            assert len(cf_model["income_streams"]) == 2
            alex_w2 = next(s for s in cf_model["income_streams"] if s["name"] == "Alex W-2")
            assert alex_w2["effective_tax_bps"] == 3200
            bonus_w2 = next(s for s in cf_model["income_streams"] if s["name"] == "Bonus W-2")
            assert bonus_w2["effective_tax_bps"] > 0

            # #2 Portfolio account classification: investment with subtype='cash' is taxable_brokerage, NEVER bank_accounts
            brok1_acc = db.get(Account, brok1_id)
            assert brok1_acc is not None
            assert _classify_portfolio_account_type(brok1_acc) == "taxable_brokerage"

            # #3 Filed 2025 tax estimate computes real marginal rates (>10% Fed / >1% CA)
            est_2025 = compute_tax_estimate(db, ctx, tax_year=2025, scope="household")
            mr_2025 = est_2025["marginal_rates"]
            assert mr_2025["fed_ordinary_marginal_bps"] >= 3200
            assert mr_2025["state_marginal_bps"] >= 930

        # #2b GET /api/v1/accounts reconciles brokerage balance ($5 -> $500,000 live holdings)
        r_accs = c.get("/api/v1/accounts", params={"scope": "household"}).json()["accounts"]
        b1_dto = next(a for a in r_accs if a["id"] == brok1_id)
        assert b1_dto["current_balance_minor"] == 50_000_000
        assert b1_dto["attributed_balance_minor"] == 50_000_000

        # #3b GET /api/v1/tax/paystubs returns real display_name ("Alex", NOT "Partner")
        r_stubs = c.get("/api/v1/tax/paystubs", params={"tax_year": 2026}).json()["paystubs"]
        assert r_stubs[0]["partner_name"] == "Alex"
        assert r_stubs[0]["partner_display_name"] == "Alex"

        # #4b Top Gainers deduplicated by symbol (VOO appears ONCE with aggregated $200k gain!)
        r_perf = c.get("/api/v1/portfolio/performance", params={"scope": "household"}).json()
        voo_gainers = [g for g in r_perf["top_gainers"] if g["symbol"] == "VOO"]
        assert len(voo_gainers) == 1
        assert voo_gainers[0]["market_value_minor"] == 70_000_000
        assert voo_gainers[0]["unrealized_gain_minor"] == 20_000_000

        # #4c Capital Inflows vs Organic Growth does NOT double-count multi-period statements for brok1
        r_gi = c.get("/api/v1/portfolio/growth-inflows", params={"scope": "household"}).json()
        assert r_gi["total_beginning_value_minor"] == 45_000_000
        assert r_gi["total_ending_value_minor"] == 50_000_000
        assert r_gi["total_net_contributions_minor"] == 2_000_000
        assert r_gi["total_organic_growth_minor"] == 3_000_000

        # #5 Events liability due date tagged "bill_due" (NOT "tax_deadline") + checklist pending_count parity
        r_ev = c.get("/api/v1/events/upcoming", params={"scope": "household"}).json()["events"]
        liab_ev = next(e for e in r_ev if e["id"].startswith("liab-due-"))
        assert liab_ev["kind"] == "bill_due"

        r_chk = c.get("/api/v1/checklist").json()
        assert r_chk["pending_count"] == sum(1 for t in r_chk["tasks"] if t["status"] == "pending")

        # #6 Advisor dead-code fix (per_partner + ee_401k_remaining_minor) & prompt guardrails
        fups = _contextual_fallback_followups(
            "tax",
            {
                "tax": {
                    "tax_year": 2026,
                    "tax_advantaged_utilization": {
                        "per_partner": [
                            {
                                "partner_name": "Alex",
                                "ee_401k_remaining_minor": 0,
                                "remaining_415c_minor": 1_963_400,
                                "aftertax_401k_minor": 500_000,
                            }
                        ]
                    },
                }
            },
            [],
        )
        assert any("$19,634" in q and "Mega Backdoor" in q for q in fups)
        prompt = _build_system_prompt("household", "tax", "SOURCES:\n[1] Tax")
        assert "NEVER claim increasing AGI increases headroom" in prompt
        assert "include EVERY requested figure explicitly" in prompt
