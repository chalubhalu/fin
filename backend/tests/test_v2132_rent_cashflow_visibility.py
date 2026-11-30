"""v2.13.2 tests: Rent cashflow visibility, expense recategorization un-exclude, and Plaid account_id rotation auto-heal."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.migrate import unexclude_explicit_rent_and_housing_txns
from app.db.models import Account, Category, InstitutionConnection, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.security.crypto import encrypt_connection_secret
from app.services.plaid_service import save_plaid_config, sync_plaid_connection
from app.services.transfer_matcher import _is_credit_card_payment_text
from tests.conftest import init_and_get_csrf


def test_rent_cashflow_visibility_recategorize_and_unlock_self_heal(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2132_rent", deployment_mode="local")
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

        # Test 2: BILT RENT AUTOPAY is NOT classified as a credit card autopay
        assert _is_credit_card_payment_text("BILT RENT AUTOPAY") is False

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id

            housing = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Housing & Utilities"))
            xfer = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Internal Transfer"))
            assert housing is not None and xfer is not None

            # Test 1: Rent paid via Zelle / Check / ACH categorized under Housing & Utilities
            rent_zelle = Transaction(
                household_id=hh,
                account_id=chk_id,
                idempotency_fingerprint="fp_rent_zelle",
                posted_date=date(2026, 11, 1),
                amount_minor=-380_000,
                currency="USD",
                status="posted",
                merchant_raw="Zelle Payment - Rent",
                merchant_normalized="Zelle Payment - Rent",
                description_raw="Zelle Payment - Rent",
                category_id=housing.id,
            )
            # Test 3a: Excluded/transfer tx to be recategorized via PATCH
            excluded_patch = Transaction(
                household_id=hh,
                account_id=chk_id,
                idempotency_fingerprint="fp_excl_patch",
                posted_date=date(2026, 11, 2),
                amount_minor=-120_000,
                currency="USD",
                status="posted",
                merchant_raw="Check #1042",
                merchant_normalized="Check #1042",
                description_raw="Check #1042",
                category_id=xfer.id,
                is_internal_transfer=True,
                is_excluded_from_cashflow=True,
            )
            # Test 3b: Excluded/transfer tx to be recategorized via Rule
            excluded_rule = Transaction(
                household_id=hh,
                account_id=chk_id,
                idempotency_fingerprint="fp_excl_rule",
                posted_date=date(2026, 11, 3),
                amount_minor=-80_000,
                currency="USD",
                status="posted",
                merchant_raw="ACH Transfer Rent",
                merchant_normalized="ACH Transfer Rent",
                description_raw="ACH Transfer Rent",
                category_id=xfer.id,
                is_internal_transfer=True,
                is_excluded_from_cashflow=True,
            )
            db.add_all([rent_zelle, excluded_patch, excluded_rule])
            db.commit()

            housing_id = housing.id
            patch_tx_id = excluded_patch.id
            rule_tx_id = excluded_rule.id

        # Test 1: Cashflow Summary places Zelle Rent under Housing & Utilities (not External Payments)
        cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        assert cf["expense_minor"] == 380_000
        node_names = {n["label"]: n["amount_minor"] for n in cf.get("sankey_nodes", [])}
        assert node_names.get("Housing & Utilities") == 380_000
        assert "External Payments" not in node_names

        # Test 3a: PATCH to Housing & Utilities clears is_internal_transfer & is_excluded_from_cashflow
        patched = c.patch(
            f"/api/v1/transactions/{patch_tx_id}",
            headers={"X-CSRF-Token": csrf},
            json={"category_id": housing_id},
        )
        assert patched.status_code == 200
        assert patched.json()["is_internal_transfer"] is False
        assert patched.json()["is_excluded_from_cashflow"] is False

        # Test 3b: Rule assigning Housing & Utilities clears is_internal_transfer & is_excluded_from_cashflow
        r = c.post(
            "/api/v1/rules",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "ACH Rent -> Housing",
                "priority": 50,
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "ACH Transfer Rent",
                "assign_category_id": housing_id,
            },
        ).json()
        app_res = c.post(
            "/api/v1/rules/apply",
            headers={"X-CSRF-Token": csrf},
            json={"dry_run": False, "rule_id": r["id"]},
        ).json()
        assert app_res["updated_count"] == 1

        with Session(app.state.vault_runtime.engine) as db:
            rt = db.get(Transaction, rule_tx_id)
            assert rt is not None
            assert rt.is_internal_transfer is False
            assert rt.is_excluded_from_cashflow is False

            # Test 4: Mark excluded again and verify unexclude_explicit_rent_and_housing_txns restores it
            rt.is_internal_transfer = True
            rt.is_excluded_from_cashflow = True
            db.commit()

        with app.state.vault_runtime.engine.begin() as conn:
            healed = unexclude_explicit_rent_and_housing_txns(conn)
            assert healed >= 1

        with Session(app.state.vault_runtime.engine) as db:
            rt2 = db.get(Transaction, rule_tx_id)
            assert rt2 is not None
            assert rt2.is_internal_transfer is False
            assert rt2.is_excluded_from_cashflow is False


def test_plaid_account_id_rotation_auto_heals_by_mask(tmp_path: Path) -> None:
    """Test 5: Plaid update-mode rotated account_id auto-heals external_account_id and updates balance."""
    class _RotatedAccountTransport:
        def post_json(self, env: str, path: str, payload: dict) -> dict:
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "new_rotated_id_999",
                            "name": "my529 College Savings",
                            "mask": "4321",
                            "type": "investment",
                            "subtype": "529",
                            "balances": {"current": 55000.0},
                        }
                    ]
                }
            if path == "/transactions/sync":
                return {"added": [], "modified": [], "removed": [], "next_cursor": "c1", "has_more": False}
            if path == "/investments/holdings/get":
                return {"holdings": [], "securities": []}
            return {}

    settings = Settings(data_dir=tmp_path / "v2132_rotate", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        dek = app.state.vault_runtime.dek
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="test-session")
            save_plaid_config(db, ctx, dek, client_id="cid", secret="sec", env="sandbox")

            conn = InstitutionConnection(
                household_id=user.household_id,
                owner_user_id=user.id,
                institution_id="my529",
                connector_type="plaid",
                display_name="my529",
                encrypted_credentials_blob=b"tmp",
                nonce=b"123456789012",
            )
            db.add(conn)
            db.flush()
            blob, nonce = encrypt_connection_secret(
                dek, conn.id, conn.connector_type, conn.owner_user_id, {"access_token": "tok-rot", "env": "sandbox"}
            )
            conn.encrypted_credentials_blob = blob
            conn.nonce = nonce

            acc = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                external_account_id="plaid:old_id_111",
                mask_last4="4321",
                institution_id="my529",
                name="my529 College Savings",
                account_class="investment",
                account_subtype="529",
                is_liability=False,
                current_balance_minor=4_200_000,
                currency="USD",
                visibility="household",
            )
            db.add(acc)
            db.commit()

            sync_plaid_connection(db=db, ctx=ctx, dek=dek, transport=_RotatedAccountTransport(), conn=conn)
            db.refresh(acc)
            assert acc.external_account_id == "plaid:new_rotated_id_999"
            assert acc.current_balance_minor == 5_500_000


def test_my529_and_investment_transfers_never_truncated_in_sankey(tmp_path: Path) -> None:
    """Test A & B (#669): my529 + Brokerage exceeding net_cashflow still appear in full, and UTAH ED SAV / Education & 529 routes to my529."""
    settings = Settings(data_dir=tmp_path / "v2132_my529_sankey", deployment_mode="local")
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

        c.post(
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
        )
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
            housing_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Housing & Utilities"))
            edu_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Education & 529"))
            assert salary_cat is not None and housing_cat is not None and edu_cat is not None

            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_sal",
                        posted_date=date(2026, 11, 1),
                        amount_minor=1_000_000,  # $10,000
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="PAYROLL",
                        category_id=salary_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_exp",
                        posted_date=date(2026, 11, 2),
                        amount_minor=-700_000,  # -$7,000
                        currency="USD",
                        status="posted",
                        merchant_raw="RENT",
                        merchant_normalized="RENT",
                        description_raw="RENT",
                        category_id=housing_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_rh_4k",
                        posted_date=date(2026, 11, 5),
                        amount_minor=-400_000,  # -$4,000 to Brokerage
                        currency="USD",
                        status="posted",
                        merchant_raw="Robinhood Securities",
                        merchant_normalized="Robinhood Securities",
                        description_raw="Robinhood Securities",
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_utah_500",
                        posted_date=date(2026, 11, 6),
                        amount_minor=-50_000,  # -$500 via UTAH ED SAV (no "529" digits)
                        currency="USD",
                        status="posted",
                        merchant_raw="ACH Debit UTAH ED SAV",
                        merchant_normalized="ACH Debit UTAH ED SAV",
                        description_raw="ACH Debit UTAH ED SAV",
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_tuition_500",
                        posted_date=date(2026, 11, 7),
                        amount_minor=-50_000,  # -$500 tuition categorized Education & 529 MUST stay expense
                        currency="USD",
                        status="posted",
                        merchant_raw="Preschool Tuition",
                        merchant_normalized="Preschool Tuition",
                        description_raw="Preschool Tuition",
                        category_id=edu_cat.id,
                    ),
                ]
            )
            db.commit()

        cf = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        sankey_nodes = cf.get("sankey_nodes", [])
        nodes = {n["label"]: n["amount_minor"] for n in sankey_nodes}
        node_ids = {n["id"] for n in sankey_nodes}
        assert nodes.get("Total Expenses") == 750_000
        assert nodes.get("Investments & Savings") == 450_000
        assert nodes.get("Robinhood Brokerage") == 400_000
        assert nodes.get("my529") == 50_000
        assert "Cash Reserves / Prior Savings" not in nodes
        assert "src-cash-reserves" not in node_ids
