"""Tests for v3.16.0: Cashflow W-2/YTD Reconciliation, Duration Scaling & Paystub Cache Invalidation (SEC-01)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Category, PaystubSnapshot, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.analytics.cashflow_sankey import compute_cashflow_summary


def _node_by_label(summary: dict, label: str) -> dict | None:
    return next((n for n in summary.get("sankey_nodes", []) if n.get("label") == label), None)


def _setup_cashflow_vault(tmp_path: Path, name: str):
    app = create_app(Settings(data_dir=tmp_path / name, secure_cookies=False))
    c = TestClient(app, base_url="http://127.0.0.1:8420")
    init_r = c.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Synthetic Cashflow Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": "passphrase123456",
        },
    )
    assert init_r.status_code in (200, 201), init_r.text
    csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

    chk_id = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Synthetic Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 10_000_000,
            "visibility": "household",
        },
    ).json()["id"]

    with Session(app.state.vault_runtime.engine) as db:
        alex = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert alex is not None
        sam = User(
            household_id=alex.household_id,
            display_name="Sam",
            email="sam@example.com",
            password_hash=alex.password_hash,
            role="member",
        )
        db.add(sam)
        db.flush()

        # Categories
        cat_groceries = Category(household_id=alex.household_id, name="Groceries", group_type="expense")
        cat_div = Category(household_id=alex.household_id, name="Dividends", group_type="income")
        db.add_all([cat_groceries, cat_div])
        db.flush()

        # 2 Partners' full-year W-2/YTD summaries for 2026
        # Alex: $180k gross ($150k regular + $30k RSU), $45k tax, $24k 401k, $6k match
        # Sam:  $120k gross, $30k tax, $12k 401k
        db.add_all(
            [
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=2026,
                    source_type="pdf_upload",
                    employer_name="Acme Corp",
                    pay_date=date(2026, 12, 26),
                    pay_periods_per_year=24,
                    periods_elapsed=24,
                    is_full_year_summary=True,
                    ytd_gross_minor=18_000_000,
                    ytd_regular_minor=15_000_000,
                    ytd_rsu_minor=3_000_000,
                    ytd_fed_withheld_minor=3_500_000,
                    ytd_ca_withheld_minor=1_000_000,
                    ytd_pretax_401k_minor=2_400_000,
                    ytd_employer_401k_match_minor=600_000,
                ),
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=sam.id,
                    tax_year=2026,
                    source_type="pdf_upload",
                    employer_name="Globex LLC",
                    pay_date=date(2026, 12, 26),
                    pay_periods_per_year=24,
                    periods_elapsed=24,
                    is_full_year_summary=True,
                    ytd_gross_minor=12_000_000,
                    ytd_fed_withheld_minor=2_200_000,
                    ytd_ca_withheld_minor=800_000,
                    ytd_pretax_401k_minor=1_200_000,
                ),
            ]
        )

        # Lumpy/missing bank payroll across 3 months + consistent groceries + dividend in Feb
        db.add_all(
            [
                # Jan: 3 paychecks ($9,000) + $2,000 groceries
                Transaction(
                    household_id=alex.household_id,
                    account_id=chk_id,
                    idempotency_fingerprint="fp-jan-pay",
                    posted_date=date(2026, 1, 15),
                    amount_minor=900_000,
                    merchant_raw="ACME PAYROLL DIRECT DEP",
                    merchant_normalized="Acme Payroll",
                    description_raw="ACME PAYROLL DIRECT DEP",
                ),
                Transaction(
                    household_id=alex.household_id,
                    account_id=chk_id,
                    idempotency_fingerprint="fp-jan-groc",
                    posted_date=date(2026, 1, 20),
                    amount_minor=-200_000,
                    category_id=cat_groceries.id,
                    merchant_raw="Fresh Market",
                    merchant_normalized="Fresh Market",
                    description_raw="Fresh Market",
                ),
                # Feb: 0 payroll deposits (missing!) + $500 dividend + $2,500 groceries
                Transaction(
                    household_id=alex.household_id,
                    account_id=chk_id,
                    idempotency_fingerprint="fp-feb-div",
                    posted_date=date(2026, 2, 10),
                    amount_minor=50_000,
                    category_id=cat_div.id,
                    merchant_raw="Vanguard Dividend",
                    merchant_normalized="Vanguard Dividend",
                    description_raw="Vanguard Dividend Distribution",
                ),
                Transaction(
                    household_id=alex.household_id,
                    account_id=chk_id,
                    idempotency_fingerprint="fp-feb-groc",
                    posted_date=date(2026, 2, 18),
                    amount_minor=-250_000,
                    category_id=cat_groceries.id,
                    merchant_raw="Fresh Market",
                    merchant_normalized="Fresh Market",
                    description_raw="Fresh Market",
                ),
                # Mar: 2 paychecks ($6,000) + $1,800 groceries
                Transaction(
                    household_id=alex.household_id,
                    account_id=chk_id,
                    idempotency_fingerprint="fp-mar-pay",
                    posted_date=date(2026, 3, 15),
                    amount_minor=600_000,
                    merchant_raw="ACME PAYROLL DIRECT DEP",
                    merchant_normalized="Acme Payroll",
                    description_raw="ACME PAYROLL DIRECT DEP",
                ),
                Transaction(
                    household_id=alex.household_id,
                    account_id=chk_id,
                    idempotency_fingerprint="fp-mar-groc",
                    posted_date=date(2026, 3, 22),
                    amount_minor=-180_000,
                    category_id=cat_groceries.id,
                    merchant_raw="Fresh Market",
                    merchant_normalized="Fresh Market",
                    description_raw="Fresh Market",
                ),
            ]
        )
        db.commit()

    return app, c, csrf


def test_ytd_reconciliation_consistent_across_months_and_preserves_dividends_and_expenses(tmp_path: Path) -> None:
    """source=auto yields identical W-2 Salary & Payroll Retirement across Jan/Feb/Mar while keeping actual expenses & dividends."""
    app, _c, _csrf = _setup_cashflow_vault(tmp_path, "vault_cf_cons")
    with Session(app.state.vault_runtime.engine) as db:
        alex = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert alex is not None
        ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-cons")

        s_jan = compute_cashflow_summary(db, ctx, "household", "2026-01", months=1, source="auto")
        s_feb = compute_cashflow_summary(db, ctx, "household", "2026-02", months=1, source="auto")
        s_mar = compute_cashflow_summary(db, ctx, "household", "2026-03", months=1, source="auto")

        for summ in (s_jan, s_feb, s_mar):
            assert summ["income_source"] == "ytd_paystubs"
            assert summ["period_months"] == 1
            assert summ["income_minor"] - summ["expense_minor"] == summ["net_cashflow_minor"]

        sal_jan = _node_by_label(s_jan, "Salary & Payroll")
        sal_feb = _node_by_label(s_feb, "Salary & Payroll")
        sal_mar = _node_by_label(s_mar, "Salary & Payroll")
        assert sal_jan is not None and sal_feb is not None and sal_mar is not None
        assert sal_jan["amount_minor"] == sal_feb["amount_minor"] == sal_mar["amount_minor"]
        assert sal_jan["provenance"] == "model_ytd"

        ret_jan = _node_by_label(s_jan, "Payroll Retirement & HSA")
        ret_feb = _node_by_label(s_feb, "Payroll Retirement & HSA")
        ret_mar = _node_by_label(s_mar, "Payroll Retirement & HSA")
        assert ret_jan is not None and ret_feb is not None and ret_mar is not None
        assert ret_jan["amount_minor"] == ret_feb["amount_minor"] == ret_mar["amount_minor"] == 350_000  # ($24k+$6k+$12k)/12

        # Actual bank expenses preserved per month
        assert s_jan["expense_minor"] == 200_000
        assert s_feb["expense_minor"] == 250_000
        assert s_mar["expense_minor"] == 180_000

        # Non-payroll dividend preserved in Feb only
        div_feb = _node_by_label(s_feb, "Investments & Dividends")
        assert div_feb is not None and div_feb["amount_minor"] == 50_000
        assert s_feb["income_minor"] == s_jan["income_minor"] + 50_000


def test_duration_scaling_auto_and_plan_and_actuals_isolation(tmp_path: Path) -> None:
    """Duration months=1/3/6/12 scales W-2 income 1x/3x/6x/12x in auto & plan; source=actuals stays pure bank tx."""
    app, c, csrf = _setup_cashflow_vault(tmp_path, "vault_cf_scale")

    # Configure a Cashflow plan for source=plan scaling test
    cf_put = c.put(
        "/api/v1/cashflow/model",
        headers={"X-CSRF-Token": csrf},
        json={
            "income_streams": [{"name": "Alex Salary", "amount_minor": 1_000_000, "cadence": "monthly", "owner": "Alex"}],
            "fixed_expenses": [{"name": "Rent", "monthly_amount_minor": 300_000}],
            "everyday_expenses": {"low_minor": 100_000, "typical_minor": 150_000, "high_minor": 200_000, "categories": []},
            "sporadic_buckets": [],
        },
    )
    assert cf_put.status_code == 200, cf_put.text

    with Session(app.state.vault_runtime.engine) as db:
        alex = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert alex is not None
        ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-scale")

        # 1) source="auto" W-2 buckets scale strictly 1x/3x/6x/12x
        base_auto = compute_cashflow_summary(db, ctx, "household", "2026-03", months=1, source="auto")
        base_sal = _node_by_label(base_auto, "Salary & Payroll")["amount_minor"]  # type: ignore[index]
        base_ret = _node_by_label(base_auto, "Payroll Retirement & HSA")["amount_minor"]  # type: ignore[index]
        for mult in (3, 6, 12):
            scaled = compute_cashflow_summary(db, ctx, "household", "2026-03", months=mult, source="auto")
            assert scaled["period_months"] == mult
            assert scaled["income_source"] == "ytd_paystubs"
            assert _node_by_label(scaled, "Salary & Payroll")["amount_minor"] == base_sal * mult  # type: ignore[index]
            assert _node_by_label(scaled, "Payroll Retirement & HSA")["amount_minor"] == base_ret * mult  # type: ignore[index]
            assert scaled["income_minor"] - scaled["expense_minor"] == scaled["net_cashflow_minor"]

        # 2) source="plan" scales strictly 1x/3x/6x/12x
        base_plan = compute_cashflow_summary(db, ctx, "household", "2026-03", months=1, source="plan")
        assert base_plan["income_source"] == "plan"
        assert base_plan["period_months"] == 1
        for mult in (3, 6, 12):
            scaled_p = compute_cashflow_summary(db, ctx, "household", "2026-03", months=mult, source="plan")
            assert scaled_p["income_source"] == "plan"
            assert scaled_p["period_months"] == mult
            assert scaled_p["income_minor"] == base_plan["income_minor"] * mult
            assert scaled_p["expense_minor"] == base_plan["expense_minor"] * mult
            assert scaled_p["net_cashflow_minor"] == base_plan["net_cashflow_minor"] * mult

        # 3) source="actuals" stays pure bank transactions (Feb has $500 dividend, 0 payroll!)
        act_feb = compute_cashflow_summary(db, ctx, "household", "2026-02", months=1, source="actuals")
        assert act_feb["income_source"] == "transactions"
        assert _node_by_label(act_feb, "Salary & Payroll") is None
        assert _node_by_label(act_feb, "Investments & Dividends")["amount_minor"] == 50_000  # type: ignore[index]


def test_cashflow_cache_invalidates_on_paystub_insert(tmp_path: Path) -> None:
    """Inserting a new PaystubSnapshot immediately invalidates _cashflow_state_stamp and updates summary."""
    app, _c, _csrf = _setup_cashflow_vault(tmp_path, "vault_cf_cache")
    with Session(app.state.vault_runtime.engine) as db:
        alex = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert alex is not None
        ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-cache")

        from app.services.analytics.cashflow_sankey import _compute_cashflow_summary_uncached

        before = _compute_cashflow_summary_uncached(db, ctx, "household", "2026-01", months=1, source="auto")
        before_income = before["income_minor"]

        # Insert newer higher paystub for Alex (same household) -> stamp changes immediately!
        db.add(
            PaystubSnapshot(
                household_id=alex.household_id,
                partner_user_id=alex.id,
                tax_year=2026,
                source_type="pdf_upload",
                employer_name="Acme Corp",
                pay_date=date(2026, 12, 31),
                pay_periods_per_year=24,
                periods_elapsed=24,
                is_full_year_summary=True,
                ytd_gross_minor=24_000_000,
                ytd_fed_withheld_minor=4_800_000,
                ytd_ca_withheld_minor=1_200_000,
                ytd_pretax_401k_minor=2_400_000,
                ytd_employer_401k_match_minor=600_000,
            )
        )
        db.commit()

        after = _compute_cashflow_summary_uncached(db, ctx, "household", "2026-01", months=1, source="auto")
        assert after["income_minor"] > before_income
