"""Cross-surface cashflow math invariants: Sankey == Flex Budget == Actuals parity."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, Category, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.cashflow_service import compute_final_destination_savings_flows
from app.services.tx_classifier import build_classification_context, classify_transaction_role
from tests.conftest import init_and_get_csrf


def test_cross_surface_sankey_flex_budget_and_actuals_parity(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "inv_v215", deployment_mode="local")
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
                "current_balance_minor": 80_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id
            sal_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Salary & Income"))
            din_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Dining & Coffee"))
            assert sal_cat is not None and din_cat is not None

            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv_sal",
                        posted_date=date(2026, 11, 1),
                        amount_minor=500_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="PAYROLL",
                        category_id=sal_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=cc_id,
                        idempotency_fingerprint="inv_din",
                        posted_date=date(2026, 11, 5),
                        amount_minor=-15_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="BISTRO",
                        merchant_normalized="BISTRO",
                        description_raw="BISTRO",
                        category_id=din_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=cc_id,
                        idempotency_fingerprint="inv_din_ref",
                        posted_date=date(2026, 11, 6),
                        amount_minor=3_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="BISTRO REFUND",
                        merchant_normalized="BISTRO REFUND",
                        description_raw="BISTRO REFUND",
                        category_id=din_cat.id,
                    ),
                ]
            )
            db.commit()

        sankey = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        flex = c.get("/api/v1/budgets/flex?scope=household&month=2026-11").json()
        actuals = c.get("/api/v1/cashflow/actuals-suggestion?scope=household&months=1").json()

        assert sankey["income_minor"] == flex["actual_income_minor"] == 500_000
        assert sankey["expense_minor"] == flex["total_spent_minor"] == actuals["monthly_typical_minor"] == 12_000


def test_education_tuition_and_brokerage_noise_invariants(tmp_path: Path) -> None:
    """Education & 529 tuition stays external_expense across all surfaces; brokerage noise never inflates savings."""
    settings = Settings(data_dir=tmp_path / "inv_v2172", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="jordan@example.com", passphrase="jordan-passphrase-123")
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
        edu_529_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 College Plan",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 500_000,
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
            user = db.scalar(select(User).where(User.email == "jordan@example.com"))
            assert user is not None
            hh = user.household_id
            sal_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Salary & Income"))
            edu_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Education & 529"))
            assert sal_cat is not None and edu_cat is not None

            tuition_tx = Transaction(
                household_id=hh,
                account_id=chk_id,
                idempotency_fingerprint="inv2172_tuition",
                posted_date=date(2026, 11, 5),
                amount_minor=-180_000,
                currency="USD",
                status="posted",
                merchant_raw="MAPLE RIDGE PRESCHOOL TUITION",
                merchant_normalized="Maple Ridge Preschool Tuition",
                description_raw="Maple Ridge Preschool Tuition",
                category_id=edu_cat.id,
            )
            contrib_529_tx = Transaction(
                household_id=hh,
                account_id=chk_id,
                idempotency_fingerprint="inv2172_529",
                posted_date=date(2026, 11, 10),
                amount_minor=-50_000,
                currency="USD",
                status="posted",
                merchant_raw="ACH DEBIT UTAH ED SAV",
                merchant_normalized="ACH Debit UTAH ED SAV",
                description_raw="ACH Debit UTAH ED SAV",
                category_id=edu_cat.id,
            )
            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv2172_sal",
                        posted_date=date(2026, 11, 1),
                        amount_minor=200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="PAYROLL",
                        category_id=sal_cat.id,
                    ),
                    tuition_tx,
                    contrib_529_tx,
                    # Positive taxable brokerage noise must NEVER inflate Investments & Savings
                    Transaction(
                        household_id=hh,
                        account_id=brok_id,
                        idempotency_fingerprint="inv2172_sweep",
                        posted_date=date(2026, 11, 12),
                        amount_minor=125_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Cash Sweep",
                        merchant_normalized="Cash Sweep",
                        description_raw="Cash Sweep",
                        is_internal_transfer=True,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=brok_id,
                        idempotency_fingerprint="inv2172_promo",
                        posted_date=date(2026, 11, 14),
                        amount_minor=25_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Promo Credit",
                        merchant_normalized="Promo Credit",
                        description_raw="Promo Credit",
                        is_internal_transfer=True,
                    ),
                ]
            )
            db.commit()

            # 1. Direct canonical classifier check
            ctx = ViewerContext(user_id=user.id, household_id=hh, session_id="inv-test")
            all_txs = list(db.scalars(select(Transaction).where(Transaction.household_id == hh)))
            clf_ctx = build_classification_context(db, ctx, "household", all_txs)
            chk_acc = db.get(Account, chk_id)
            assert chk_acc is not None
            assert (
                classify_transaction_role(
                    tuition_tx,
                    chk_acc,
                    edu_cat,
                    accounts=clf_ctx.accounts,
                    inv_accounts=clf_ctx.inv_accounts,
                    dep_accounts=clf_ctx.dep_accounts,
                    pair_acc_by_tx_id=clf_ctx.pair_acc_by_tx_id,
                )
                == "external_expense"
            )
            assert (
                classify_transaction_role(
                    contrib_529_tx,
                    chk_acc,
                    edu_cat,
                    accounts=clf_ctx.accounts,
                    inv_accounts=clf_ctx.inv_accounts,
                    dep_accounts=clf_ctx.dep_accounts,
                    pair_acc_by_tx_id=clf_ctx.pair_acc_by_tx_id,
                )
                == "investment_contribution"
            )

            # Direct destination-flow check: only my529 receives 50_000; Robinhood Brokerage noise is excluded
            dest_flows = compute_final_destination_savings_flows(
                db, ctx, "household", date(2026, 11, 1), date(2026, 12, 1)
            )
            assert [(f["account_id"], f["amount_minor"]) for f in dest_flows] == [(edu_529_id, 50_000)]

        # 2. Cross-surface API parity: Sankey vs. Spend Buckets vs. Model Actuals
        sankey = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        flex = c.get("/api/v1/budgets/flex?scope=household&month=2026-11").json()
        actuals = c.get("/api/v1/cashflow/actuals-suggestion?scope=household&months=1").json()

        assert sankey["income_minor"] == flex["actual_income_minor"] == 200_000
        assert sankey["expense_minor"] == flex["total_spent_minor"] == actuals["monthly_typical_minor"] == 180_000

        # Sankey nodes: Investments & Savings is exactly 50_000 (my529 only), never inflated by Cash Sweep / Promo Credit
        sankey_nodes = {n["label"]: n["amount_minor"] for n in sankey["sankey_nodes"]}
        assert sankey_nodes["Total Expenses"] == 180_000
        assert sankey_nodes["Investments & Savings"] == 50_000
        assert sankey_nodes["my529 College Plan"] == 50_000
        assert "Robinhood Brokerage" not in sankey_nodes

        # Spend Buckets: Education & 529 fixed bucket reflects exact tuition spend
        fixed_bucket = next(b for b in flex["buckets"] if b["bucket"] == "fixed")
        edu_bucket_cat = next(cat for cat in fixed_bucket["categories"] if cat["category_name"] == "Education & 529")
        assert edu_bucket_cat["spent_minor"] == 180_000

        # Model Actuals: Education & 529 typical spend is 180_000 and inferred investment flows exclude brokerage noise
        actuals_edu = next(cat for cat in actuals["categories"] if cat["name"] == "Education & 529")
        assert actuals_edu["typical_minor"] == 180_000
        inferred_by_acc = {f["target_account_id"]: f["monthly_amount_minor"] for f in actuals["inferred_investment_flows"]}
        assert brok_id not in inferred_by_acc
