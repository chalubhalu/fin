"""v2.19.0 tests: Unified Cashflow Model <-> Cashflow Sankey Bridge (3-Tier Waterfall, Off-Bank Payroll Balancing, Provenance)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Category, Transaction, User
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_tier1_transactions_win_over_tier2_model_allocations(tmp_path: Path) -> None:
    """Brokerage account with a Tier 1 bank transfer ($2,000) uses $2,000 (provenance='transactions') and is NOT double-counted with a $3,000 model allocation."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "bofa",
                "name": "Primary Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id
            sal = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Salary & Income"))
            assert sal is not None
            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_t1_sal",
                        posted_date=date(2026, 11, 1),
                        amount_minor=500_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="PAYROLL",
                        category_id=sal.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_t1_rh",
                        posted_date=date(2026, 11, 5),
                        amount_minor=-200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Securities",
                        merchant_normalized="Robinhood Securities",
                        description_raw="Robinhood Securities",
                    ),
                ]
            )
            db.commit()

        # Save a $3,000/mo model allocation targeting the same Robinhood Brokerage account
        put_resp = c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [],
                "fixed_expenses": [],
                "everyday_expenses": {"low_minor": 0, "typical_minor": 0, "high_minor": 0, "categories": []},
                "sporadic_buckets": [],
                "investment_allocations": [
                    {
                        "id": "alloc-rh",
                        "label": "Monthly Brokerage",
                        "target_account_id": brok_id,
                        "account_name": "Robinhood Brokerage",
                        "monthly_amount_minor": 300_000,
                        "source": "post_tax_surplus",
                    }
                ],
            },
        )
        assert put_resp.status_code == 200, put_resp.text

        cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        brok_nodes = [n for n in cf["sankey_nodes"] if n.get("account_id") == brok_id]
        assert len(brok_nodes) == 1
        assert brok_nodes[0]["amount_minor"] == 200_000
        assert brok_nodes[0]["provenance"] == "transactions"
        nodes_by_lbl = {n["label"]: n["amount_minor"] for n in cf["sankey_nodes"]}
        assert nodes_by_lbl.get("Investments & Savings") == 500_000


def test_tier2_fills_off_bank_accounts_and_balances_income_without_fake_savings_tap(tmp_path: Path) -> None:
    """Tier 2 fills 401(k), HSA, and Net RSU accounts with 0 transactions, tags provenance='model_ytd', and balances Total Income so From Existing Savings stays 0."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "bofa",
                "name": "Primary Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Google 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        hsa_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "healthequity",
                "name": "HealthEquity HSA",
                "account_class": "investment",
                "account_subtype": "hsa",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        ).json()["id"]
        rsu_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab RSU Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 8_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id
            sal = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Salary & Income"))
            groc = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Groceries"))
            assert sal is not None and groc is not None
            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_t2_sal",
                        posted_date=date(2026, 11, 1),
                        amount_minor=1_000_000,  # $10,000 net bank paycheck
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="PAYROLL",
                        category_id=sal.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_t2_exp",
                        posted_date=date(2026, 11, 2),
                        amount_minor=-600_000,  # $6,000 expenses
                        currency="USD",
                        status="posted",
                        merchant_raw="GROCERIES",
                        merchant_normalized="GROCERIES",
                        description_raw="GROCERIES",
                        category_id=groc.id,
                    ),
                ]
            )
            db.commit()

        # Upload a synthetic document to cite
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"title": "2026 Nov YTD Pay Summary", "category": "other", "document_date": "2026-11-28", "visibility": "household"},
            files={"file": ("ytd_summary.txt", b"Synthetic YTD reference", "text/plain")},
        )
        assert up.status_code in (200, 201), up.text
        doc_id = up.json()["id"]

        put_resp = c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {
                        "id": "inc-sal",
                        "name": "Base Salary",
                        "cadence": "monthly",
                        "amount_minor": 1_000_000,
                        "is_pretax": False,
                        "source_document_id": doc_id,
                        "source_document_title": "2026 Nov YTD Pay Summary",
                    }
                ],
                "fixed_expenses": [],
                "everyday_expenses": {"low_minor": 0, "typical_minor": 0, "high_minor": 0, "categories": []},
                "sporadic_buckets": [],
                "investment_allocations": [
                    {
                        "id": "alloc-401k-pt",
                        "label": "401(k) Pre-Tax",
                        "target_account_id": k401_id,
                        "account_name": "Google 401(k)",
                        "monthly_amount_minor": 200_000,
                        "source": "payroll_pretax",
                        "source_document_id": doc_id,
                        "source_document_title": "2026 Nov YTD Pay Summary",
                    },
                    {
                        "id": "alloc-401k-m",
                        "label": "401(k) Employer Match",
                        "target_account_id": k401_id,
                        "account_name": "Google 401(k)",
                        "monthly_amount_minor": 100_000,
                        "source": "employer_match",
                        "source_document_id": doc_id,
                        "source_document_title": "2026 Nov YTD Pay Summary",
                    },
                    {
                        "id": "alloc-401k-at",
                        "label": "401(k) After-Tax",
                        "target_account_id": k401_id,
                        "account_name": "Google 401(k)",
                        "monthly_amount_minor": 150_000,
                        "source": "payroll_aftertax",
                        "source_document_id": doc_id,
                        "source_document_title": "2026 Nov YTD Pay Summary",
                    },
                    {
                        "id": "alloc-hsa",
                        "label": "HSA Employee",
                        "target_account_id": hsa_id,
                        "account_name": "HealthEquity HSA",
                        "monthly_amount_minor": 35_000,
                        "source": "payroll_pretax",
                        "source_document_id": doc_id,
                        "source_document_title": "2026 Nov YTD Pay Summary",
                    },
                    {
                        "id": "alloc-rsu",
                        "label": "RSU Net Shares",
                        "target_account_id": rsu_id,
                        "account_name": "Schwab RSU Brokerage",
                        "monthly_amount_minor": 500_000,
                        "source": "payroll_rsu",
                        "source_document_id": doc_id,
                        "source_document_title": "2026 Nov YTD Pay Summary",
                        "is_overridden": True,
                    },
                ],
            },
        )
        assert put_resp.status_code == 200, put_resp.text

        cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        nodes_by_id = {n["id"]: n for n in cf["sankey_nodes"]}
        nodes_by_lbl = {n["label"]: n for n in cf["sankey_nodes"]}

        # Off-bank payroll = 401k (200k + 100k + 150k) + HSA (35k) = 485k; RSU = 500k; bank salary = 1,000k -> Total Income = 1,985k
        assert nodes_by_lbl["Total Income"]["amount_minor"] == 1_985_000
        assert nodes_by_lbl["Payroll Retirement & HSA"]["amount_minor"] == 485_000
        assert nodes_by_lbl["Payroll Retirement & HSA"]["provenance"] == "model_ytd"
        assert nodes_by_lbl["RSU / Equity Vesting"]["amount_minor"] == 500_000
        assert "From Existing Savings" not in nodes_by_lbl

        # Conservation: Level 0 == Level 2
        left_sum = sum(n["amount_minor"] for n in cf["sankey_nodes"] if n["level"] == 0)
        right_sum = sum(n["amount_minor"] for n in cf["sankey_nodes"] if n["level"] == 2)
        assert left_sum == right_sum == 1_985_000

        # Per-account Level 3 nodes
        by_acc = {n.get("account_id"): n for n in cf["sankey_nodes"] if n.get("account_id")}
        assert by_acc[k401_id]["amount_minor"] == 450_000
        assert by_acc[k401_id]["provenance"] == "model_ytd"
        assert by_acc[k401_id]["source_document_id"] == doc_id
        assert len(by_acc[k401_id]["model_items"]) == 3

        assert by_acc[hsa_id]["amount_minor"] == 35_000
        assert by_acc[hsa_id]["provenance"] == "model_ytd"

        assert by_acc[rsu_id]["amount_minor"] == 500_000
        assert by_acc[rsu_id]["provenance"] == "model_ytd"
        assert by_acc[rsu_id]["model_items"][0]["is_overridden"] is True


def test_plan_source_renders_account_linked_allocations_under_investments_and_savings(tmp_path: Path) -> None:
    """source=plan renders saved account-linked investment_allocations as Level 3 child nodes with provenance and model_items."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")
        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Google 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {"id": "inc-1", "name": "Salary", "cadence": "monthly", "amount_minor": 1_500_000, "is_pretax": False}
                ],
                "fixed_expenses": [{"id": "fx-1", "name": "Rent", "category": "Housing", "monthly_amount_minor": 400_000}],
                "everyday_expenses": {"low_minor": 0, "typical_minor": 100_000, "high_minor": 0, "categories": []},
                "sporadic_buckets": [],
                "investment_allocations": [
                    {
                        "id": "al-1",
                        "label": "401(k) Pre-Tax",
                        "target_account_id": k401_id,
                        "account_name": "Google 401(k)",
                        "monthly_amount_minor": 200_000,
                        "source": "payroll_pretax",
                    }
                ],
            },
        )

        plan_cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11&source=plan").json()
        assert plan_cf["data_source"] == "plan"
        by_acc = {n.get("account_id"): n for n in plan_cf["sankey_nodes"] if n.get("account_id")}
        assert k401_id in by_acc
        assert by_acc[k401_id]["amount_minor"] == 200_000
        assert by_acc[k401_id]["provenance"] == "model"
        assert by_acc[k401_id]["model_items"][0]["label"] == "401(k) Pre-Tax"
        from app.services.analytics.cashflow_sankey import _verify_sankey_balance_sheet

        nodes_by_lbl = {n["label"]: n["amount_minor"] for n in plan_cf["sankey_nodes"]}
        assert nodes_by_lbl.get("Investments & Savings") == 1_000_000
        assert "Unallocated Cash" not in nodes_by_lbl
        assert nodes_by_lbl.get("Cash Reserve") == 800_000
        assert _verify_sankey_balance_sheet(plan_cf["sankey_nodes"], plan_cf["sankey_links"])["ok"]


def test_unallocated_cash_subtracts_employee_funded_allocations_but_not_employer_match(tmp_path: Path) -> None:
    """Net Take-Home = Expenses + Employee Invested + Unallocated Cash; employer_match is additive in Invested without reducing surplus."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        resp = c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {
                        "id": "inc-sal",
                        "name": "Base Salary",
                        "cadence": "monthly",
                        "amount_minor": 2_000_000,
                        "is_pretax": False,
                        "pretax_deductions_monthly_minor": 0,
                    }
                ],
                "fixed_expenses": [{"id": "fx-1", "name": "Rent", "category": "Housing", "monthly_amount_minor": 500_000}],
                "everyday_expenses": {"low_minor": 0, "typical_minor": 100_000, "high_minor": 0, "categories": []},
                "sporadic_buckets": [],
                "investment_allocations": [
                    {"id": "al-rsu", "label": "RSU Net", "monthly_amount_minor": 400_000, "source": "payroll_rsu"},
                    {"id": "al-pt", "label": "401k Pre-Tax", "monthly_amount_minor": 200_000, "source": "payroll_pretax"},
                    {"id": "al-at", "label": "401k After-Tax", "monthly_amount_minor": 150_000, "source": "payroll_aftertax"},
                    {"id": "al-pts", "label": "Brokerage", "monthly_amount_minor": 100_000, "source": "post_tax_surplus"},
                    {"id": "al-em", "label": "401k Match", "monthly_amount_minor": 100_000, "source": "employer_match"},
                ],
            },
        )
        assert resp.status_code == 200, resp.text
        summ = resp.json()["summary"]
        # Net Take-Home = 2,000,000; Expenses = 600,000 -> savings_typical = 1,400,000
        # Employee-funded = 400k + 200k + 150k + 100k = 850,000 -> Unallocated = 1,400,000 - 850,000 = 550,000
        # Total Invested = 850,000 + 100,000 (employer_match) = 950,000
        assert summ["monthly_net_income_minor"] == 2_000_000
        assert summ["monthly_allocated_investments_minor"] == 950_000
        assert summ["monthly_unallocated_cash_minor"] == 550_000
        # Conservation: Expenses + Employee Invested + Unallocated == Net Take-Home
        assert (600_000 + 850_000 + summ["monthly_unallocated_cash_minor"]) == summ["monthly_net_income_minor"]

        from app.services.analytics.cashflow_sankey import _verify_sankey_balance_sheet

        plan_cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11&source=plan").json()
        nodes_by_lbl = {n["label"]: n["amount_minor"] for n in plan_cf["sankey_nodes"]}
        assert "Unallocated Cash" not in nodes_by_lbl
        assert nodes_by_lbl.get("Cash Reserve") == 550_000
        assert _verify_sankey_balance_sheet(plan_cf["sankey_nodes"], plan_cf["sankey_links"])["ok"]
