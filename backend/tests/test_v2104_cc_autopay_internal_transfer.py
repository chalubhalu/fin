"""v2.10.4 tests: Auto-classify credit card autopays as Internal Transfers & Transfer category patch."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.migrate import reclassify_credit_card_autopays
from app.db.models import Account, Category, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.transfer_matcher import match_internal_transfers
from tests.conftest import init_and_get_csrf


def test_cc_autopay_reclassified_and_mortgage_preserved(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2104_cc_autopay", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        chk = c.post(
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
        ).json()

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None

            loan_cat = Category(
                household_id=user.household_id,
                name="Loan Payments",
                group_type="expense",
            )
            coffee_cat = Category(
                household_id=user.household_id,
                name="Dining",
                group_type="expense",
            )
            db.add_all([loan_cat, coffee_cat])
            db.flush()

            cc_tx = Transaction(
                household_id=user.household_id,
                account_id=chk["id"],
                idempotency_fingerprint="fp_cc_autopay_1",
                posted_date=date(2026, 3, 15),
                amount_minor=-240_000,  # -$2,400.00
                currency="USD",
                status="posted",
                merchant_raw="ACH Debit CHASE CREDIT CRD - AUTOPAY",
                merchant_normalized="ACH Debit CHASE CREDIT CRD - AUTOPAY",
                description_raw="ACH Debit CHASE CREDIT CRD - AUTOPAY",
                category_id=loan_cat.id,
            )
            mtg_tx = Transaction(
                household_id=user.household_id,
                account_id=chk["id"],
                idempotency_fingerprint="fp_mtg_1",
                posted_date=date(2026, 3, 16),
                amount_minor=-350_000,  # -$3,500.00
                currency="USD",
                status="posted",
                merchant_raw="ACH Debit CHASE MORTGAGE PAYMENT",
                merchant_normalized="ACH Debit CHASE MORTGAGE PAYMENT",
                description_raw="ACH Debit CHASE MORTGAGE PAYMENT",
                category_id=loan_cat.id,
            )
            income_tx = Transaction(
                household_id=user.household_id,
                account_id=chk["id"],
                idempotency_fingerprint="fp_inc_1",
                posted_date=date(2026, 3, 1),
                amount_minor=1_000_000,
                currency="USD",
                status="posted",
                merchant_raw="EMPLOYER PAYROLL",
                merchant_normalized="EMPLOYER PAYROLL",
                description_raw="EMPLOYER PAYROLL",
            )
            db.add_all([cc_tx, mtg_tx, income_tx])
            db.commit()

            ctx = ViewerContext(
                user_id=user.id,
                household_id=user.household_id,
                session_id="test-session",
            )
            match_internal_transfers(db, ctx)

            db.refresh(cc_tx)
            db.refresh(mtg_tx)
            assert cc_tx.is_internal_transfer is True
            assert cc_tx.is_excluded_from_cashflow is True
            cc_cat = db.scalar(select(Category).where(Category.id == cc_tx.category_id))
            assert cc_cat is not None
            assert cc_cat.name == "Internal Transfer"

            assert mtg_tx.is_internal_transfer is False
            assert mtg_tx.is_excluded_from_cashflow is False
            assert mtg_tx.category_id == loan_cat.id

            # Reset cc_tx and verify startup self-heal reclassify_credit_card_autopays also handles it
            cc_tx.is_internal_transfer = False
            cc_tx.is_excluded_from_cashflow = False
            cc_tx.category_id = loan_cat.id
            db.commit()

        with app.state.vault_runtime.engine.begin() as conn:
            reclassified = reclassify_credit_card_autopays(conn)
            assert reclassified >= 1

        with Session(app.state.vault_runtime.engine) as db:
            reloaded_cc = db.scalar(select(Transaction).where(Transaction.idempotency_fingerprint == "fp_cc_autopay_1"))
            assert reloaded_cc is not None
            assert reloaded_cc.is_internal_transfer is True
            assert reloaded_cc.is_excluded_from_cashflow is True
            reloaded_cat = db.scalar(select(Category).where(Category.id == reloaded_cc.category_id))
            assert reloaded_cat is not None
            assert reloaded_cat.name == "Internal Transfer"

        # Cashflow should exclude the -$2,400 CC autopay and only count -$3,500 mortgage
        cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-03").json()
        assert cf["expense_minor"] == 350_000


def test_patch_transaction_transfer_category_auto_sets_internal_transfer(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2104_patch", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        chk = c.post(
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
        ).json()

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            xfer_cat = Category(
                household_id=user.household_id,
                name="Transfer",
                group_type="transfer",
                color="#64748B",
                is_system=True,
            )
            tx = Transaction(
                household_id=user.household_id,
                account_id=chk["id"],
                idempotency_fingerprint="fp_manual_xfer_1",
                posted_date=date(2026, 3, 20),
                amount_minor=-125_000,
                currency="USD",
                status="posted",
                merchant_raw="CUSTOM PAYMENT",
                merchant_normalized="CUSTOM PAYMENT",
                description_raw="CUSTOM PAYMENT",
            )
            db.add_all([xfer_cat, tx])
            db.commit()
            tx_id = tx.id
            xfer_cat_id = xfer_cat.id

        res = c.patch(
            f"/api/v1/transactions/{tx_id}",
            headers={"X-CSRF-Token": csrf},
            json={"category_id": xfer_cat_id},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["is_internal_transfer"] is True
        assert body["is_excluded_from_cashflow"] is True


def test_automatic_payment_hyphen_and_robinhood_depository_debit_reclassified(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2104_rh_hyphen", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        card = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 100_000,
                "visibility": "household",
            },
        ).json()

        rh_sav = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood",
                "name": "Robinhood Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 800_000,
                "visibility": "household",
            },
        ).json()

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None

            shop_cat = Category(household_id=user.household_id, name="Shopping", group_type="expense")
            db.add(shop_cat)
            db.flush()

            auto_pmt = Transaction(
                household_id=user.household_id,
                account_id=card["id"],
                idempotency_fingerprint="fp_auto_pmt_hyphen",
                posted_date=date(2026, 3, 10),
                amount_minor=-50_000,
                currency="USD",
                status="posted",
                merchant_raw="AUTOMATIC PAYMENT - THANK YOU",
                merchant_normalized="AUTOMATIC PAYMENT - THANK YOU",
                description_raw="AUTOMATIC PAYMENT - THANK YOU",
            )
            rh_debit = Transaction(
                household_id=user.household_id,
                account_id=rh_sav["id"],
                idempotency_fingerprint="fp_rh_debit_1",
                posted_date=date(2026, 3, 11),
                amount_minor=-100_000,
                currency="USD",
                status="posted",
                merchant_raw="Debit",
                merchant_normalized="Debit",
                description_raw="Debit",
                category_id=shop_cat.id,
            )
            rh_ach_debit = Transaction(
                household_id=user.household_id,
                account_id=rh_sav["id"],
                idempotency_fingerprint="fp_rh_ach_debit_1",
                posted_date=date(2026, 3, 12),
                amount_minor=-75_000,
                currency="USD",
                status="posted",
                merchant_raw="ACH Debit - Brokerage",
                merchant_normalized="ACH Debit - Brokerage",
                description_raw="ACH Debit - Brokerage",
                category_id=shop_cat.id,
            )
            rh_card_purchase = Transaction(
                household_id=user.household_id,
                account_id=rh_sav["id"],
                idempotency_fingerprint="fp_rh_card_purchase",
                posted_date=date(2026, 3, 13),
                amount_minor=-4_500,
                currency="USD",
                status="posted",
                merchant_raw="Debit Card Purchase Trader Joe's",
                merchant_normalized="Debit Card Purchase Trader Joe's",
                description_raw="Debit Card Purchase Trader Joe's",
                category_id=shop_cat.id,
            )
            db.add_all([auto_pmt, rh_debit, rh_ach_debit, rh_card_purchase])
            db.commit()

            ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="test-session")
            match_internal_transfers(db, ctx)

            for tx in (auto_pmt, rh_debit, rh_ach_debit):
                db.refresh(tx)
                assert tx.is_internal_transfer is True
                assert tx.is_excluded_from_cashflow is True
                cat = db.scalar(select(Category).where(Category.id == tx.category_id))
                assert cat is not None and cat.name == "Internal Transfer"

            db.refresh(rh_card_purchase)
            assert rh_card_purchase.is_internal_transfer is False
            assert rh_card_purchase.is_excluded_from_cashflow is False
            assert rh_card_purchase.category_id == shop_cat.id

            # Reset and verify startup self-heal reclassify_credit_card_autopays
            for tx in (auto_pmt, rh_debit, rh_ach_debit):
                tx.is_internal_transfer = False
                tx.is_excluded_from_cashflow = False
                tx.category_id = None if tx is auto_pmt else shop_cat.id
            db.commit()

        with app.state.vault_runtime.engine.begin() as conn:
            updated = reclassify_credit_card_autopays(conn)
            assert updated >= 3

        with Session(app.state.vault_runtime.engine) as db:
            for fp in ("fp_auto_pmt_hyphen", "fp_rh_debit_1", "fp_rh_ach_debit_1"):
                tx = db.scalar(select(Transaction).where(Transaction.idempotency_fingerprint == fp))
                assert tx is not None
                assert tx.is_internal_transfer is True
                assert tx.is_excluded_from_cashflow is True
                cat = db.scalar(select(Category).where(Category.id == tx.category_id))
                assert cat is not None and cat.name == "Internal Transfer"

            card_tx = db.scalar(select(Transaction).where(Transaction.idempotency_fingerprint == "fp_rh_card_purchase"))
            assert card_tx is not None
            assert card_tx.is_internal_transfer is False
            assert card_tx.is_excluded_from_cashflow is False
