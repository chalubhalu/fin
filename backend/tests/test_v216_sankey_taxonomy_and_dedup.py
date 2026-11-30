"""v2.16.0 tests: Multi-hop & settlement dedup in Investments & Savings + non-equal Total Income / Total Expenses Sankey taxonomy."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Category, PortfolioStatement, Transaction, User
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_multihop_settlement_lag_and_quarterly_statement_dedup(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v216_dedup", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 3_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        rh_sav_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood",
                "name": "Robinhood Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()["id"]
        rh_brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood_brokerage",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        my529_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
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

            # Quarterly my529 PortfolioStatement ($3,000 Jul-Sep) must NOT override September's $500 transfer
            db.add(
                PortfolioStatement(
                    household_id=hh,
                    account_id=my529_id,
                    period_start=date(2026, 7, 1),
                    period_end=date(2026, 9, 30),
                    beginning_value_minor=700_000,
                    ending_value_minor=1_000_000,
                    net_contributions_minor=300_000,
                    dividends_minor=0,
                    organic_growth_minor=0,
                    growth_bps=0,
                    source_type="pdf",
                )
            )

            db.add_all(
                [
                    # Income $15,000, Expenses $6,000
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_sal_sep",
                        posted_date=date(2026, 9, 1),
                        amount_minor=1_500_000,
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
                        idempotency_fingerprint="fp_exp_sep",
                        posted_date=date(2026, 9, 3),
                        amount_minor=-600_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="GROCERIES",
                        merchant_normalized="GROCERIES",
                        description_raw="GROCERIES",
                        category_id=groc.id,
                    ),
                    # Multi-hop: Checking (-$2k) -> Robinhood Savings (+$2k, -$2k) -> Robinhood Brokerage
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_hop_1",
                        posted_date=date(2026, 9, 10),
                        amount_minor=-200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Transfer to Robinhood",
                        merchant_normalized="Transfer to Robinhood",
                        description_raw="Transfer to Robinhood",
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=rh_sav_id,
                        idempotency_fingerprint="fp_hop_2",
                        posted_date=date(2026, 9, 11),
                        amount_minor=200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Deposit from SFCU",
                        merchant_normalized="Deposit from SFCU",
                        description_raw="Deposit from SFCU",
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=rh_sav_id,
                        idempotency_fingerprint="fp_hop_3",
                        posted_date=date(2026, 9, 12),
                        amount_minor=-200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Securities",
                        merchant_normalized="Robinhood Securities",
                        description_raw="Robinhood Securities",
                    ),
                    # $500 to my529
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_529_sep",
                        posted_date=date(2026, 9, 15),
                        amount_minor=-50_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="ACH Debit my529",
                        merchant_normalized="ACH Debit my529",
                        description_raw="ACH Debit my529",
                    ),
                ]
            )
            db.commit()

        cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-09").json()
        nodes = {n["label"]: n["amount_minor"] for n in cf["sankey_nodes"]}
        assert nodes.get("Total Income") == 1_500_000
        assert nodes.get("Total Expenses") == 600_000
        assert nodes.get("Investments & Savings") == 900_000
        assert nodes.get("Robinhood Brokerage") == 200_000  # NOT $400,000!
        assert nodes.get("my529") == 50_000  # NOT $300,000!
        from app.services.analytics.cashflow_sankey import _verify_sankey_balance_sheet

        assert "Unallocated Cash" not in nodes
        assert any(n.get("account_id") and n["amount_minor"] == 650_000 for n in cf["sankey_nodes"])
        assert _verify_sankey_balance_sheet(cf["sankey_nodes"], cf["sankey_links"])["ok"]
        assert "From Existing Savings" not in nodes


def test_settlement_lag_7d_and_deficit_month_sankey(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v216_deficit", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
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
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood_brokerage",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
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

            # Test 2: 7-day settlement lag in Nov (Checking -$2k Nov 1, Brokerage +$2k Nov 8) -> $2,000 not $4,000
            # Plus Deficit Month: Income $5,000, Expenses $8,000
            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_def_sal",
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
                        idempotency_fingerprint="fp_def_exp",
                        posted_date=date(2026, 11, 2),
                        amount_minor=-800_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="GROCERIES",
                        merchant_normalized="GROCERIES",
                        description_raw="GROCERIES",
                        category_id=groc.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_lag_chk",
                        posted_date=date(2026, 11, 1),
                        amount_minor=-200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Securities",
                        merchant_normalized="Robinhood Securities",
                        description_raw="Robinhood Securities",
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=brok_id,
                        idempotency_fingerprint="fp_lag_brok",
                        posted_date=date(2026, 11, 8),
                        amount_minor=200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="ACH Deposit",
                        merchant_normalized="ACH Deposit",
                        description_raw="ACH Deposit",
                    ),
                ]
            )
            db.commit()

        cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        nodes = {n["label"]: n["amount_minor"] for n in cf["sankey_nodes"]}
        assert nodes.get("Total Income") == 500_000
        assert nodes.get("Total Expenses") == 800_000
        assert nodes.get("Investments & Savings") == 200_000  # NOT $400,000!
        assert nodes.get("Robinhood Brokerage") == 200_000
        # From Existing Savings = ($8k - $5k) + $2k = $5k
        assert nodes.get("From Existing Savings") == 500_000
        assert nodes.get("Total Cash Available") == 1_000_000
        links = {(lnk["source"], lnk["target"]): lnk["amount_minor"] for lnk in cf["sankey_links"]}
        assert links.get(("hub-income", "hub-cash-pool")) == 500_000
        assert links.get(("src-tapped-savings", "hub-cash-pool")) == 500_000
        assert links.get(("hub-cash-pool", "out-expenses")) == 800_000
        assert links.get(("hub-cash-pool", "out-savings")) == 200_000
        assert ("src-tapped-savings", "out-expenses") not in links
        assert ("src-tapped-savings", "out-savings") not in links


def test_taxable_brokerage_excludes_sweeps_promos_and_robinhood_checking(tmp_path: Path) -> None:
    """Synthetic taxable brokerage noise (cash sweep, promo credit, rebate) and Robinhood Checking transfers must not inflate Investments & Savings."""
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
                "current_balance_minor": 1_500_000,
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
                "current_balance_minor": 2_000_000,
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
                        idempotency_fingerprint="fp_sal_br",
                        posted_date=date(2026, 11, 1),
                        amount_minor=1_000_000,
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
                        idempotency_fingerprint="fp_groc_br",
                        posted_date=date(2026, 11, 2),
                        amount_minor=-700_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="GROCERIES",
                        merchant_normalized="GROCERIES",
                        description_raw="GROCERIES",
                        category_id=groc.id,
                    ),
                    # Outflow to Robinhood Checking must NOT match Robinhood Brokerage
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_rh_chk",
                        posted_date=date(2026, 11, 3),
                        amount_minor=-100_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Checking Transfer",
                        merchant_normalized="Robinhood Checking Transfer",
                        description_raw="Robinhood Checking Transfer",
                    ),
                    # Non-funding brokerage credits must be excluded
                    Transaction(
                        household_id=hh,
                        account_id=brok_id,
                        idempotency_fingerprint="fp_sweep",
                        posted_date=date(2026, 11, 5),
                        amount_minor=45_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Gold Cash Sweep",
                        merchant_normalized="Robinhood Gold Cash Sweep",
                        description_raw="Robinhood Gold Cash Sweep",
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=brok_id,
                        idempotency_fingerprint="fp_promo",
                        posted_date=date(2026, 11, 6),
                        amount_minor=25_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Promo Credit Bonus",
                        merchant_normalized="Promo Credit Bonus",
                        description_raw="Promo Credit Bonus",
                    ),
                    # Explicit ACH Deposit must count
                    Transaction(
                        household_id=hh,
                        account_id=brok_id,
                        idempotency_fingerprint="fp_real_ach",
                        posted_date=date(2026, 11, 7),
                        amount_minor=300_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="ACH Deposit",
                        merchant_normalized="ACH Deposit",
                        description_raw="ACH Deposit",
                    ),
                ]
            )
            db.commit()

        cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        nodes = {n["label"]: n["amount_minor"] for n in cf["sankey_nodes"]}
        assert nodes.get("Investments & Savings") == 300_000
        assert nodes.get("Robinhood Brokerage") == 300_000
