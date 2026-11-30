"""v2.13.0 tests: Account-scoped, multi-field AND/OR combination, 'any' field, and direction rules."""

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


def test_account_scoped_any_field_combo_and_direction_rules(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v213_rules", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        acc_a = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "sfcu",
                "name": "Account A",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()["id"]

        acc_b = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Account B",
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
            groceries = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Groceries"))
            shopping = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Shopping"))
            xfer = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Internal Transfer"))
            assert groceries is not None and shopping is not None and xfer is not None

            txs = [
                Transaction(
                    household_id=hh,
                    account_id=acc_a,
                    idempotency_fingerprint="fp_a_out",
                    posted_date=date(2026, 11, 1),
                    amount_minor=-5000,
                    currency="USD",
                    status="posted",
                    merchant_raw="LOCAL STORE",
                    merchant_normalized="LOCAL STORE",
                    description_raw="POS PURCHASE",
                    category_id=shopping.id,
                ),
                Transaction(
                    household_id=hh,
                    account_id=acc_b,
                    idempotency_fingerprint="fp_b_out",
                    posted_date=date(2026, 11, 1),
                    amount_minor=-5000,
                    currency="USD",
                    status="posted",
                    merchant_raw="LOCAL STORE",
                    merchant_normalized="LOCAL STORE",
                    description_raw="POS PURCHASE",
                    category_id=shopping.id,
                ),
                Transaction(
                    household_id=hh,
                    account_id=acc_a,
                    idempotency_fingerprint="fp_a_inflow",
                    posted_date=date(2026, 11, 2),
                    amount_minor=5000,
                    currency="USD",
                    status="posted",
                    merchant_raw="LOCAL STORE",
                    merchant_normalized="LOCAL STORE",
                    description_raw="REFUND",
                    category_id=shopping.id,
                ),
                Transaction(
                    household_id=hh,
                    account_id=acc_b,
                    idempotency_fingerprint="fp_chase_autopay",
                    posted_date=date(2026, 11, 3),
                    amount_minor=-100_000,
                    currency="USD",
                    status="posted",
                    merchant_raw="Chase",
                    merchant_normalized="Chase",
                    description_raw="ACH AUTOPAY 1234",
                    category_id=shopping.id,
                ),
                Transaction(
                    household_id=hh,
                    account_id=acc_b,
                    idempotency_fingerprint="fp_chase_fee",
                    posted_date=date(2026, 11, 4),
                    amount_minor=-2500,
                    currency="USD",
                    status="posted",
                    merchant_raw="Chase",
                    merchant_normalized="Chase",
                    description_raw="MONTHLY FEE",
                    category_id=shopping.id,
                ),
                Transaction(
                    household_id=hh,
                    account_id=acc_b,
                    idempotency_fingerprint="fp_tj_desc",
                    posted_date=date(2026, 11, 5),
                    amount_minor=-4500,
                    currency="USD",
                    status="posted",
                    merchant_raw="UNKNOWN",
                    merchant_normalized="UNKNOWN",
                    description_raw="TRADER JOE #042",
                    category_id=shopping.id,
                ),
            ]
            db.add_all(txs)
            db.commit()

            groceries_id = groceries.id
            shopping_id = shopping.id
            xfer_id = xfer.id

        # 1. Account-scoped + outflow-only rule on acc_a
        r1 = c.post(
            "/api/v1/rules",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Account A Local Outflow",
                "priority": 50,
                "account_id": acc_a,
                "amount_direction": "outflow",
                "match_field": "any",
                "match_operator": "contains",
                "match_value": "LOCAL STORE",
                "assign_category_id": groceries_id,
            },
        )
        assert r1.status_code == 201
        r1_id = r1.json()["id"]
        app1 = c.post("/api/v1/rules/apply", headers={"X-CSRF-Token": csrf}, json={"dry_run": False, "rule_id": r1_id})
        assert app1.json()["matched_count"] == 1
        assert app1.json()["updated_count"] == 1

        # 2. AND combination rule: merchant contains Chase AND description contains AUTOPAY
        prev_and = c.post(
            "/api/v1/rules/preview",
            headers={"X-CSRF-Token": csrf},
            json={
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "Chase",
                "match_combinator": "AND",
                "match_field_2": "description",
                "match_operator_2": "contains",
                "match_value_2": "AUTOPAY",
                "assign_category_id": xfer_id,
            },
        )
        assert prev_and.status_code == 200
        assert prev_and.json()["matched_count"] == 1
        assert prev_and.json()["sample_matches"][0]["description"] == "ACH AUTOPAY 1234"

        # 3. OR combination rule: merchant contains Whole Foods OR description contains TRADER JOE
        r_or = c.post(
            "/api/v1/rules",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "WF or TJ",
                "priority": 60,
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "Whole Foods",
                "match_combinator": "OR",
                "match_field_2": "description",
                "match_operator_2": "contains",
                "match_value_2": "TRADER JOE",
                "assign_category_id": groceries_id,
            },
        )
        assert r_or.status_code == 201
        app_or = c.post(
            "/api/v1/rules/apply",
            headers={"X-CSRF-Token": csrf},
            json={"dry_run": False, "rule_id": r_or.json()["id"]},
        )
        assert app_or.json()["matched_count"] == 1
        assert app_or.json()["updated_count"] == 1

        # 4. Unsafe regex in match_value_2 returns 422
        bad = c.post(
            "/api/v1/rules/preview",
            headers={"X-CSRF-Token": csrf},
            json={
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "Chase",
                "match_combinator": "AND",
                "match_field_2": "description",
                "match_operator_2": "regex",
                "match_value_2": "(a+)+",
                "assign_category_id": groceries_id,
            },
        )
        assert bad.status_code == 422

        with Session(app.state.vault_runtime.engine) as db:
            by_fp = {t.idempotency_fingerprint: t for t in db.scalars(select(Transaction))}
            assert by_fp["fp_a_out"].category_id == groceries_id
            assert by_fp["fp_b_out"].category_id == shopping_id
            assert by_fp["fp_a_inflow"].category_id == shopping_id
            assert by_fp["fp_tj_desc"].category_id == groceries_id

        # 5. match_combinator: None accepted cleanly on both preview & create
        null_comb_prev = c.post(
            "/api/v1/rules/preview",
            headers={"X-CSRF-Token": csrf},
            json={
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "LOCAL STORE",
                "match_combinator": None,
                "assign_category_id": groceries_id,
            },
        )
        assert null_comb_prev.status_code == 200
        assert null_comb_prev.json()["matched_count"] == 3

        null_comb_create = c.post(
            "/api/v1/rules",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Null combinator rule",
                "priority": 100,
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "LOCAL STORE",
                "match_combinator": None,
                "assign_category_id": groceries_id,
            },
        )
        assert null_comb_create.status_code == 201
        assert null_comb_create.json()["match_combinator"] == "AND"
