"""Cross-surface invariants for v2.19.0: Cashflow Model <-> Sankey 3-Tier Waterfall, Off-Bank Balancing & Plan Parity."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.db.models import Category, Transaction, User  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.conftest import init_and_get_csrf  # noqa: E402

ORIGIN = "http://127.0.0.1:8420"


def test_model_sankey_bridge_waterfall_offbank_balancing_and_plan_parity(tmp_path: Path) -> None:
    """Verify Tier 1 > Tier 2 precedence, off-bank payroll balancing without tapped savings, and source=plan model parity."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v219", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="avery@example.com", passphrase="avery-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "robinhood",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 3_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 15_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        hsa_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "healthequity",
                "name": "HealthEquity HSA",
                "account_class": "investment",
                "account_subtype": "hsa",
                "is_liability": False,
                "current_balance_minor": 1_800_000,
                "visibility": "household",
            },
        ).json()["id"]
        rsu_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "schwab",
                "name": "Schwab RSU Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 9_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "avery@example.com"))
            assert user is not None
            hh = user.household_id
            sal_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Salary & Income"))
            hous_cat = db.scalar(
                select(Category).where(Category.household_id == hh, Category.name == "Housing & Utilities")
            )
            assert sal_cat is not None and hous_cat is not None

            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv219_sal",
                        posted_date=date(2026, 11, 1),
                        amount_minor=800_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="Direct Deposit Payroll",
                        category_id=sal_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv219_rent",
                        posted_date=date(2026, 11, 3),
                        amount_minor=-450_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="OAKWOOD RENT",
                        merchant_normalized="Oakwood Rent",
                        description_raw="Oakwood Rent",
                        category_id=hous_cat.id,
                    ),
                    # Tier 1 bank-to-investment transfer to Robinhood Brokerage ($2,000)
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv219_rh_xfer",
                        posted_date=date(2026, 11, 8),
                        amount_minor=-200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Brokerage Transfer",
                        merchant_normalized="Robinhood Brokerage Transfer",
                        description_raw="Robinhood Brokerage Transfer",
                    ),
                ]
            )
            db.commit()

        # Save Cashflow Model with:
        # - Robinhood Brokerage allocation (300_000) -> MUST NOT double-count Tier 1 (200_000)
        # - Off-bank payroll allocations for 401(k) (220k + 110k = 330k) & HSA (60k + 10k = 70k)
        # - Off-bank RSU allocation for Schwab RSU Brokerage (250k)
        put_res = c.put(
            "/api/v1/cashflow/model?scope=household",
            headers=h,
            json={
                "income_streams": [
                    {
                        "name": "Avery Base Salary",
                        "owner_user_id": None,
                        "amount_minor": 1_200_000,
                        "is_pretax": True,
                        "gross_monthly_minor": 1_200_000,
                        "effective_tax_bps": 2500,
                        "pretax_deductions_monthly_minor": 280_000,
                        "cadence": "monthly",
                    },
                    {
                        "name": "Avery RSU Vesting",
                        "owner_user_id": None,
                        "amount_minor": 400_000,
                        "is_pretax": True,
                        "gross_monthly_minor": 400_000,
                        "effective_tax_bps": 3750,
                        "pretax_deductions_monthly_minor": 0,
                        "cadence": "monthly",
                    },
                ],
                "fixed_expenses": [
                    {
                        "name": "Rent",
                        "category": "Housing & Utilities",
                        "monthly_amount_minor": 450_000,
                    }
                ],
                "everyday_expenses": {
                    "low_minor": 80_000,
                    "typical_minor": 100_000,
                    "high_minor": 120_000,
                    "categories": [{"name": "Groceries", "low_minor": 80_000, "typical_minor": 100_000, "high_minor": 120_000}],
                },
                "sporadic_buckets": [
                    {"name": "Travel Fund", "annual_amount_minor": 120_000},
                ],
                "investment_allocations": [
                    {
                        "label": "Robinhood Monthly DCA",
                        "target_account_id": brok_id,
                        "account_name": "Robinhood Brokerage",
                        "monthly_amount_minor": 300_000,
                        "source": "post_tax_surplus",
                    },
                    {
                        "label": "401(k) Pre-Tax",
                        "target_account_id": k401_id,
                        "account_name": "Vanguard 401(k)",
                        "monthly_amount_minor": 220_000,
                        "source": "payroll_pretax",
                        "source_document_id": "doc-ytd-1",
                        "source_document_title": "Synthetic 2026 YTD Pay Summary",
                    },
                    {
                        "label": "401(k) Employer Match",
                        "target_account_id": k401_id,
                        "account_name": "Vanguard 401(k)",
                        "monthly_amount_minor": 110_000,
                        "source": "employer_match",
                        "source_document_id": "doc-ytd-1",
                        "source_document_title": "Synthetic 2026 YTD Pay Summary",
                    },
                    {
                        "label": "HSA Employee",
                        "target_account_id": hsa_id,
                        "account_name": "HealthEquity HSA",
                        "monthly_amount_minor": 60_000,
                        "source": "payroll_pretax",
                    },
                    {
                        "label": "HSA Employer Seed",
                        "target_account_id": hsa_id,
                        "account_name": "HealthEquity HSA",
                        "monthly_amount_minor": 10_000,
                        "source": "employer_match",
                    },
                    {
                        "label": "RSU / GSU Net Shares",
                        "target_account_id": rsu_id,
                        "account_name": "Schwab RSU Brokerage",
                        "monthly_amount_minor": 250_000,
                        "source": "payroll_rsu",
                        "source_document_id": "doc-ytd-1",
                        "source_document_title": "Synthetic 2026 YTD Pay Summary",
                    },
                ],
            },
        )
        assert put_res.status_code == 200, put_res.text

        # 1 & 2. Actuals-mode Sankey: Tier 1 > Tier 2 & off-bank balancing without tapped savings
        sankey = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        nodes_by_label = {n["label"]: n for n in sankey["sankey_nodes"]}
        node_ids = {n["id"] for n in sankey["sankey_nodes"]}

        # Off-bank payroll (330k + 70k = 400k) + RSU (250k) + bank payroll (800k) = 1_450_000
        assert sankey["income_minor"] == 1_450_000
        assert sankey["expense_minor"] == 450_000
        assert sankey["net_cashflow_minor"] == 1_000_000
        assert "src-tapped-savings" not in node_ids
        assert "From Existing Savings" not in nodes_by_label

        # Tier 1 wins for Robinhood Brokerage (200k, NOT 300k and NOT 500k)
        rh_node = nodes_by_label["Robinhood Brokerage"]
        assert rh_node["amount_minor"] == 200_000
        assert rh_node["provenance"] == "transactions"

        # Tier 2 fills 0-tx accounts with exact provenance and citations
        k401_node = nodes_by_label["Vanguard 401(k)"]
        assert k401_node["amount_minor"] == 330_000
        assert k401_node["provenance"] == "model_ytd"
        assert k401_node["source_document_id"] == "doc-ytd-1"
        assert len(k401_node["model_items"]) == 2

        hsa_node = nodes_by_label["HealthEquity HSA"]
        assert hsa_node["amount_minor"] == 70_000
        assert hsa_node["provenance"] == "model"

        rsu_node = nodes_by_label["Schwab RSU Brokerage"]
        assert rsu_node["amount_minor"] == 250_000
        assert rsu_node["provenance"] == "model_ytd"

        from app.services.analytics.cashflow_sankey import _verify_sankey_balance_sheet

        # Conservation: Investments & Savings == 1_000_000 (850k allocated + 150k routed to bank account)
        assert nodes_by_label["Investments & Savings"]["amount_minor"] == 1_000_000
        assert "Unallocated Cash" not in nodes_by_label
        assert any(n["amount_minor"] == 150_000 and n.get("account_id") for n in sankey["sankey_nodes"])
        assert _verify_sankey_balance_sheet(sankey["sankey_nodes"], sankey["sankey_links"])["ok"]
        lvl0_in = sum(l["amount_minor"] for l in sankey["sankey_links"] if l["target"] == "hub-income")
        assert lvl0_in == sankey["income_minor"]

        # 3. source=plan Sankey totals match get_cashflow_model
        model = c.get("/api/v1/cashflow/model?scope=household").json()
        plan_sankey = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11&source=plan").json()
        summ = model["summary"]
        expected_plan_expenses = (
            summ["monthly_fixed_minor"] + summ["monthly_everyday_typical_minor"] + summ["monthly_sporadic_minor"]
        )
        assert plan_sankey["income_minor"] == summ["monthly_net_income_minor"]
        assert plan_sankey["expense_minor"] == expected_plan_expenses
        assert plan_sankey["net_cashflow_minor"] == summ["projected_monthly_savings_typical_minor"]

        plan_nodes = {n["label"]: n for n in plan_sankey["sankey_nodes"]}
        assert plan_nodes["Robinhood Brokerage"]["amount_minor"] == 300_000
        assert plan_nodes["Vanguard 401(k)"]["amount_minor"] == 330_000
        assert plan_nodes["HealthEquity HSA"]["amount_minor"] == 70_000
        assert plan_nodes["Schwab RSU Brokerage"]["amount_minor"] == 250_000
        assert plan_nodes["Investments & Savings"]["amount_minor"] == summ["monthly_allocated_investments_minor"]


def test_deficit_tapped_savings_unified_cash_pool_conservation(tmp_path: Path) -> None:
    """Verify Total Income + From Existing Savings == Total Cash Available == Total Expenses + Investments & Savings with zero direct bypass edges."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v2191_pool", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="rowan@example.com", passphrase="rowan-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "robinhood",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        )

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "rowan@example.com"))
            assert user is not None
            hh = user.household_id
            sal_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Salary & Income"))
            hous_cat = db.scalar(
                select(Category).where(Category.household_id == hh, Category.name == "Housing & Utilities")
            )
            groc_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Groceries"))
            assert sal_cat is not None and hous_cat is not None and groc_cat is not None

            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv2191_sal",
                        posted_date=date(2026, 11, 1),
                        amount_minor=500_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="Direct Deposit Payroll",
                        category_id=sal_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv2191_rent",
                        posted_date=date(2026, 11, 3),
                        amount_minor=-400_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="OAKWOOD RENT",
                        merchant_normalized="Oakwood Rent",
                        description_raw="Oakwood Rent",
                        category_id=hous_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv2191_groc",
                        posted_date=date(2026, 11, 6),
                        amount_minor=-200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="CORNER MARKET",
                        merchant_normalized="Corner Market",
                        description_raw="Corner Market",
                        category_id=groc_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv2191_rh_xfer",
                        posted_date=date(2026, 11, 10),
                        amount_minor=-300_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Brokerage Transfer",
                        merchant_normalized="Robinhood Brokerage Transfer",
                        description_raw="Robinhood Brokerage Transfer",
                    ),
                ]
            )
            db.commit()

        sankey = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        nodes_by_id = {n["id"]: n for n in sankey["sankey_nodes"]}
        links = sankey["sankey_links"]

        assert nodes_by_id["hub-income"]["label"] == "Total Income"
        assert nodes_by_id["hub-income"]["level"] == 1
        assert nodes_by_id["src-tapped-savings"]["label"] == "From Existing Savings"
        assert nodes_by_id["src-tapped-savings"]["level"] == 1
        assert nodes_by_id["hub-cash-pool"]["label"] == "Total Cash Available"
        assert nodes_by_id["hub-cash-pool"]["level"] == 2
        assert nodes_by_id["out-expenses"]["label"] == "Total Expenses"
        assert nodes_by_id["out-expenses"]["level"] == 3
        assert nodes_by_id["out-savings"]["label"] == "Investments & Savings"
        assert nodes_by_id["out-savings"]["level"] == 3

        # Conservation law: Total Income + From Existing Savings == Total Cash Available == Total Expenses + Investments & Savings
        total_income = nodes_by_id["hub-income"]["amount_minor"]
        tapped_savings = nodes_by_id["src-tapped-savings"]["amount_minor"]
        cash_pool = nodes_by_id["hub-cash-pool"]["amount_minor"]
        total_expenses = nodes_by_id["out-expenses"]["amount_minor"]
        total_savings = nodes_by_id["out-savings"]["amount_minor"]

        assert total_income == 500_000
        assert tapped_savings == 400_000
        assert cash_pool == 900_000
        assert total_expenses == 600_000
        assert total_savings == 300_000
        assert total_income + tapped_savings == cash_pool == total_expenses + total_savings

        # Link conservation and zero direct bypass edges from src-tapped-savings
        in_pool = sum(l["amount_minor"] for l in links if l["target"] == "hub-cash-pool")
        out_pool = sum(l["amount_minor"] for l in links if l["source"] == "hub-cash-pool")
        assert in_pool == out_pool == cash_pool

        tapped_targets = [l["target"] for l in links if l["source"] == "src-tapped-savings"]
        assert tapped_targets == ["hub-cash-pool"]
        assert not any(
            l["source"] == "src-tapped-savings" and l["target"] in ("out-savings", "out-expenses") for l in links
        )
        assert [l["target"] for l in links if l["source"] == "hub-income"] == ["hub-cash-pool"]
