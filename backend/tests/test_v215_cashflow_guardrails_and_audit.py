"""v2.15.0 tests: Unified canonical transaction classifier, cross-surface math parity, and cashflow data health audit."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import CashflowModelRecord, Category, InstitutionConnection, Transaction, User
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_cross_surface_cashflow_parity_and_audit_flags(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v215_audit", deployment_mode="local")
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
                "current_balance_minor": 1_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        cc_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 120_000,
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
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        # Balance-only my529 (0 transactions)
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        )

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id

            salary_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Salary & Income"))
            groc_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Groceries"))
            assert salary_cat is not None and groc_cat is not None

            # Previous 2 months recurring bill ($150) missing in 2026-11
            for dt in (date(2026, 9, 10), date(2026, 10, 10)):
                db.add(
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint=f"fp_rec_{dt.isoformat()}",
                        posted_date=dt,
                        amount_minor=-15_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="ELECTRIC UTILITY",
                        merchant_normalized="ELECTRIC UTILITY",
                        description_raw="ELECTRIC UTILITY",
                        category_id=groc_cat.id,
                    )
                )

            db.add_all(
                [
                    # Income: $8,000
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_inc",
                        posted_date=date(2026, 11, 1),
                        amount_minor=800_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="PAYROLL",
                        category_id=salary_cat.id,
                    ),
                    # Expense: $200 groceries on CC
                    Transaction(
                        household_id=hh,
                        account_id=cc_id,
                        idempotency_fingerprint="fp_cc_groc",
                        posted_date=date(2026, 11, 5),
                        amount_minor=-20_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="TRADER JOES",
                        merchant_normalized="TRADER JOES",
                        description_raw="TRADER JOES",
                        category_id=groc_cat.id,
                    ),
                    # CC Refund (expense_offset): +$50 groceries
                    Transaction(
                        household_id=hh,
                        account_id=cc_id,
                        idempotency_fingerprint="fp_cc_refund",
                        posted_date=date(2026, 11, 6),
                        amount_minor=5_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="TRADER JOES REFUND",
                        merchant_normalized="TRADER JOES REFUND",
                        description_raw="TRADER JOES REFUND",
                        category_id=groc_cat.id,
                    ),
                    # Uncategorized spend: -$100
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_uncat",
                        posted_date=date(2026, 11, 7),
                        amount_minor=-10_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="CORNER STORE",
                        merchant_normalized="CORNER STORE",
                        description_raw="CORNER STORE",
                        category_id=None,
                    ),
                    # Brokerage transfer (excluded investment_contribution)
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_brok_xfer",
                        posted_date=date(2026, 11, 8),
                        amount_minor=-100_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Securities",
                        merchant_normalized="Robinhood Securities",
                        description_raw="Robinhood Securities",
                    ),
                    # Equity BUY on brokerage (excluded equity_trade)
                    Transaction(
                        household_id=hh,
                        account_id=brok_id,
                        idempotency_fingerprint="fp_buy_vti",
                        posted_date=date(2026, 11, 9),
                        amount_minor=-50_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="BUY VTI 2 SHARES",
                        merchant_normalized="BUY VTI 2 SHARES",
                        description_raw="BUY VTI 2 SHARES",
                    ),
                    # Unpaired internal transfer
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_unpaired_xfer",
                        posted_date=date(2026, 11, 10),
                        amount_minor=-30_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="EXTERNAL BANK TRANSFER",
                        merchant_normalized="EXTERNAL BANK TRANSFER",
                        description_raw="EXTERNAL BANK TRANSFER",
                        is_internal_transfer=True,
                        is_excluded_from_cashflow=True,
                    ),
                    # Quarantined tx (must be excluded everywhere)
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_quarantined",
                        posted_date=date(2026, 11, 11),
                        amount_minor=-99_900,
                        currency="USD",
                        status="posted",
                        merchant_raw="CORRUPT ROW",
                        merchant_normalized="CORRUPT ROW",
                        description_raw="CORRUPT ROW",
                        is_quarantined=True,
                    ),
                ]
            )

            # CashflowModelRecord with >20% drift
            import json

            db.add(
                CashflowModelRecord(
                    household_id=hh,
                    income_streams_json=json.dumps([{"name": "Salary", "gross_monthly_minor": 400_000, "effective_tax_bps": 0}]),
                    fixed_expenses_json=json.dumps([{"name": "Rent", "monthly_amount_minor": 200_000}]),
                    everyday_expenses_json=json.dumps({"monthly_typical_minor": 100_000}),
                )
            )
            # Stale connection (>7 days)
            db.add(
                InstitutionConnection(
                    household_id=hh,
                    owner_user_id=user.id,
                    institution_id="schwab",
                    connector_type="plaid",
                    display_name="Schwab Stale",
                    encrypted_credentials_blob=b"enc",
                    nonce=b"123456789012",
                    status="needs_reauth",
                    last_synced_at=(datetime.now(timezone.utc) - timedelta(days=10)).isoformat(),
                )
            )
            db.commit()

        sankey = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        flex = c.get("/api/v1/budgets/flex?scope=household&month=2026-11").json()
        actuals = c.get("/api/v1/cashflow/actuals-suggestion?scope=household&months=1").json()

        # Cross-surface parity: Sankey == Flex Budget
        assert sankey["income_minor"] == 800_000
        assert flex["actual_income_minor"] == sankey["income_minor"]
        assert sankey["expense_minor"] == 25_000  # $200 - $50 refund + $100 uncat = $250
        assert flex["total_spent_minor"] == sankey["expense_minor"]

        # Actuals suggestion nets CC refund ($200 - $50 = $150) + $100 uncat = $250, excludes brokerage/BUY
        assert actuals["monthly_typical_minor"] == 25_000

        # Audit flags all 6 conditions
        audit = c.get("/api/v1/cashflow/audit?scope=household&month=2026-11&months=1")
        assert audit.status_code == 200
        adata = audit.json()
        assert adata["status"] == "attention"
        assert adata["checks_total"] == 6
        assert adata["checks_passed"] == 0
        codes = {f["code"] for f in adata["flags"]}
        assert codes == {
            "MISSING_RECURRING_BILL",
            "BALANCE_ONLY_ACCOUNTS",
            "UNMATCHED_INTERNAL_TRANSFERS",
            "UNCATEGORIZED_SPEND",
            "PLAN_VS_ACTUALS_DRIFT",
            "STALE_OR_REAUTH_CONNECTIONS",
        }


def test_cashflow_audit_healthy_when_clean(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v215_healthy", deployment_mode="local")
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
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id
            groc_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Groceries"))
            assert groc_cat is not None
            db.add(
                Transaction(
                    household_id=hh,
                    account_id=chk_id,
                    idempotency_fingerprint="fp_clean_1",
                    posted_date=date(2026, 11, 5),
                    amount_minor=-12_000,
                    currency="USD",
                    status="posted",
                    merchant_raw="WHOLE FOODS",
                    merchant_normalized="WHOLE FOODS",
                    description_raw="WHOLE FOODS",
                    category_id=groc_cat.id,
                )
            )
            db.commit()

        audit = c.get("/api/v1/cashflow/audit?scope=household&month=2026-11&months=1").json()
        assert audit["status"] == "healthy"
        assert audit["checks_passed"] == 6
        assert audit["flags"] == []
