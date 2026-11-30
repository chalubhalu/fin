"""v2.26.5 tests: Cashflow Sankey bank-account retained cash routing & strict balance-sheet conservation."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Category, Transaction, User
from app.main import create_app
from app.services.analytics.cashflow_sankey import _verify_sankey_balance_sheet
from tests.conftest import init_and_get_csrf


def test_actual_sankey_surplus_and_deficit_conservation_and_bank_routing(tmp_path: Path) -> None:
    """Actual mode routes retained surplus to real bank accounts, handles deficits via From Existing Savings, and conserves all nodes."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Primary Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        sav_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "ally",
                "name": "Ally High Yield Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            inc_cat = Category(household_id=user.household_id, name="Salary", group_type="income")
            exp_cat = Category(household_id=user.household_id, name="Groceries", group_type="expense")
            db.add_all([inc_cat, exp_cat])
            db.flush()

            # 2026-08: Surplus month ($10k income in Checking/Savings, $3k expense in Checking -> $7k surplus)
            db.add_all(
                [
                    Transaction(
                        household_id=user.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint="v2265-inc-chk",
                        posted_date=date(2026, 8, 5),
                        amount_minor=600_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="PAYROLL",
                        category_id=inc_cat.id,
                    ),
                    Transaction(
                        household_id=user.household_id,
                        account_id=sav_id,
                        idempotency_fingerprint="v2265-inc-sav",
                        posted_date=date(2026, 8, 6),
                        amount_minor=400_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="BONUS",
                        merchant_normalized="BONUS",
                        description_raw="BONUS",
                        category_id=inc_cat.id,
                    ),
                    Transaction(
                        household_id=user.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint="v2265-exp-chk",
                        posted_date=date(2026, 8, 10),
                        amount_minor=-300_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="MARKET",
                        merchant_normalized="MARKET",
                        description_raw="MARKET",
                        category_id=exp_cat.id,
                    ),
                    # 2026-09: Deficit month ($2k income, $5k expense -> $3k From Existing Savings)
                    Transaction(
                        household_id=user.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint="v2265-def-inc",
                        posted_date=date(2026, 9, 5),
                        amount_minor=200_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="PAYROLL",
                        merchant_normalized="PAYROLL",
                        description_raw="PAYROLL",
                        category_id=inc_cat.id,
                    ),
                    Transaction(
                        household_id=user.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint="v2265-def-exp",
                        posted_date=date(2026, 9, 12),
                        amount_minor=-500_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="CONTRACTOR",
                        merchant_normalized="CONTRACTOR",
                        description_raw="CONTRACTOR",
                        category_id=exp_cat.id,
                    ),
                ]
            )
            db.commit()

        cf_surplus = c.get("/api/v1/cashflow/summary?scope=household&month=2026-08").json()
        ver_s = _verify_sankey_balance_sheet(cf_surplus["sankey_nodes"], cf_surplus["sankey_links"])
        assert ver_s["ok"], ver_s
        lbls_s = {n["label"]: n for n in cf_surplus["sankey_nodes"]}
        assert "Unallocated Cash" not in lbls_s
        assert lbls_s["Chase Primary Checking"]["account_id"] == chk_id
        assert lbls_s["Ally High Yield Savings"]["account_id"] == sav_id
        assert lbls_s["Chase Primary Checking"]["amount_minor"] + lbls_s["Ally High Yield Savings"]["amount_minor"] == 700_000

        # Account-flow DAG uses per-bank-account Ending Cash sinks (no af-ret-cash)
        af_ids = {n["id"]: n for n in cf_surplus["account_flow_nodes"]}
        assert "af-ret-cash" not in af_ids
        assert f"af-ret-{chk_id}" in af_ids
        assert "(Ending Cash)" in af_ids[f"af-ret-{chk_id}"]["label"]

        cf_deficit = c.get("/api/v1/cashflow/summary?scope=household&month=2026-09").json()
        ver_d = _verify_sankey_balance_sheet(cf_deficit["sankey_nodes"], cf_deficit["sankey_links"])
        assert ver_d["ok"], ver_d
        lbls_d = {n["label"]: n for n in cf_deficit["sankey_nodes"]}
        assert lbls_d["From Existing Savings"]["amount_minor"] == 300_000
        assert lbls_d["Total Cash Available"]["amount_minor"] == 500_000


def test_plan_sankey_gt4_everyday_categories_surplus_and_deficit_conservation(tmp_path: Path) -> None:
    """Plan mode folds >4 everyday categories into Other Everyday Living and conserves both surplus and deficit plans."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Primary Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        ).json()["id"]

        # 1. Surplus plan with 6 everyday categories (>4)
        c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {"id": "inc-1", "name": "Salary", "cadence": "monthly", "amount_minor": 1_500_000, "is_pretax": False, "pretax_deductions_monthly_minor": 0}
                ],
                "fixed_expenses": [{"id": "fx-1", "name": "Rent", "category": "Housing", "monthly_amount_minor": 300_000}],
                "everyday_expenses": {
                    "low_minor": 200_000,
                    "typical_minor": 300_000,
                    "high_minor": 400_000,
                    "categories": [
                        {"name": f"Cat {i}", "low_minor": 40_000, "typical_minor": 50_000, "high_minor": 60_000}
                        for i in range(6)
                    ],
                },
                "sporadic_buckets": [],
                "investment_allocations": [
                    {"id": "al-1", "label": "Brokerage", "monthly_amount_minor": 200_000, "source": "post_tax_surplus"}
                ],
            },
        )
        plan_surplus = c.get("/api/v1/cashflow/summary?scope=household&month=2026-10&source=plan").json()
        ver_ps = _verify_sankey_balance_sheet(plan_surplus["sankey_nodes"], plan_surplus["sankey_links"])
        assert ver_ps["ok"], ver_ps
        ps_lbls = {n["label"]: n for n in plan_surplus["sankey_nodes"]}
        assert "Other Everyday Living" in ps_lbls
        assert ps_lbls["Other Everyday Living"]["amount_minor"] == 100_000
        assert ps_lbls["Chase Primary Checking"]["account_id"] == chk_id
        assert ps_lbls["Chase Primary Checking"]["amount_minor"] == 700_000

        # 2. Deficit plan (required_out > inflow_total -> From Existing Savings -> Total Cash Available)
        c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {"id": "inc-1", "name": "Salary", "cadence": "monthly", "amount_minor": 400_000, "is_pretax": False, "pretax_deductions_monthly_minor": 0}
                ],
                "fixed_expenses": [{"id": "fx-1", "name": "Rent", "category": "Housing", "monthly_amount_minor": 500_000}],
                "everyday_expenses": {"low_minor": 100_000, "typical_minor": 100_000, "high_minor": 100_000, "categories": []},
                "sporadic_buckets": [],
                "investment_allocations": [],
            },
        )
        plan_deficit = c.get("/api/v1/cashflow/summary?scope=household&month=2026-10&source=plan").json()
        ver_pd = _verify_sankey_balance_sheet(plan_deficit["sankey_nodes"], plan_deficit["sankey_links"])
        assert ver_pd["ok"], ver_pd
        pd_lbls = {n["label"]: n for n in plan_deficit["sankey_nodes"]}
        assert pd_lbls["From Existing Savings"]["amount_minor"] == 200_000
        assert pd_lbls["Total Cash Available"]["amount_minor"] == 600_000
