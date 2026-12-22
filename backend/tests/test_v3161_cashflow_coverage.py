"""Tests for v3.16.1: Data-Aware Cashflow Expense Coverage Bounds (SEC-01 synthetic data)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Category, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.analytics.cashflow_sankey import compute_cashflow_summary


def test_expense_coverage_bounds_ignores_stray_month_and_counts_trailing_months(tmp_path: Path) -> None:
    """Full expense months 2026-09..2026-12 + stray $15 in 2026-08 -> earliest_valid_month=2026-09, latest=2026-12."""
    app = create_app(Settings(data_dir=tmp_path / "vault_cov", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_r = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Coverage Household",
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
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            cat = Category(household_id=alex.household_id, name="Groceries", group_type="expense")
            db.add(cat)
            db.flush()

            # 1 tiny stray $15 outflow in 2026-08 (should NOT mark 2026-08 as covered!)
            db.add(
                Transaction(
                    household_id=alex.household_id,
                    account_id=chk_id,
                    idempotency_fingerprint="fp-aug-stray",
                    posted_date=date(2026, 8, 29),
                    amount_minor=-1_500,
                    category_id=cat.id,
                    merchant_raw="Coffee Shop",
                    merchant_normalized="Coffee Shop",
                    description_raw="Coffee Shop",
                )
            )
            # Full expense months in 2026-09, 2026-10, 2026-11, 2026-12 (5 txns / $4,000 each)
            for m_num in (9, 10, 11, 12):
                for idx in range(5):
                    db.add(
                        Transaction(
                            household_id=alex.household_id,
                            account_id=chk_id,
                            idempotency_fingerprint=f"fp-2026-{m_num:02d}-{idx}",
                            posted_date=date(2026, m_num, 5 + idx * 4),
                            amount_minor=-80_000,  # $800 x 5 = $4,000
                            category_id=cat.id,
                            merchant_raw="Fresh Market",
                            merchant_normalized="Fresh Market",
                            description_raw="Fresh Market",
                        )
                    )
            db.commit()

            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-cov")

            s_dec = compute_cashflow_summary(db, ctx, "household", "2026-12", months=1, source="auto")
            assert s_dec["data_coverage"] == {
                "earliest_valid_month": "2026-09",
                "latest_valid_month": "2026-12",
                "available_months_through_selected": 4,
            }

            s_oct = compute_cashflow_summary(db, ctx, "household", "2026-10", months=1, source="auto")
            assert s_oct["data_coverage"] == {
                "earliest_valid_month": "2026-09",
                "latest_valid_month": "2026-12",
                "available_months_through_selected": 2,
            }

            s_aug = compute_cashflow_summary(db, ctx, "household", "2026-08", months=1, source="auto")
            assert s_aug["data_coverage"] == {
                "earliest_valid_month": "2026-09",
                "latest_valid_month": "2026-12",
                "available_months_through_selected": 0,
            }


def test_empty_accounts_returns_null_data_coverage(tmp_path: Path) -> None:
    """Empty-account response cleanly returns data_coverage with None fields."""
    app = create_app(Settings(data_dir=tmp_path / "vault_cov_empty", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Empty Coverage Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-cov-empty")
            res = compute_cashflow_summary(db, ctx, "household", "2026-12", months=1, source="auto")
            assert res["data_coverage"] == {
                "earliest_valid_month": None,
                "latest_valid_month": None,
                "available_months_through_selected": None,
            }
