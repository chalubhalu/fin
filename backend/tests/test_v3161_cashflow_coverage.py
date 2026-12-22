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


def test_partial_late_august_boundary_month_excluded(tmp_path: Path) -> None:
    """Partial late-August slice (5 txns totaling $837 starting Aug 24 vs $4,000 Sep-Dec median) is excluded."""
    app = create_app(Settings(data_dir=tmp_path / "vault_cov_partial", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Partial Coverage Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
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

            # 5 txns in late August starting Aug 24 totaling $837 (83_700 minor)
            aug_amounts = [-16_700, -16_700, -16_700, -16_800, -16_800]
            for idx, amt in enumerate(aug_amounts):
                db.add(
                    Transaction(
                        household_id=alex.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint=f"fp-aug-late-{idx}",
                        posted_date=date(2026, 8, 24 + idx),
                        amount_minor=amt,
                        category_id=cat.id,
                        merchant_raw="Fresh Market",
                        merchant_normalized="Fresh Market",
                        description_raw="Fresh Market",
                    )
                )

            # Full expense months Sep..Dec (5 txns / $4,000 each)
            for m_num in (9, 10, 11, 12):
                for idx in range(5):
                    db.add(
                        Transaction(
                            household_id=alex.household_id,
                            account_id=chk_id,
                            idempotency_fingerprint=f"fp-full-{m_num:02d}-{idx}",
                            posted_date=date(2026, m_num, 2 + idx * 5),
                            amount_minor=-80_000,
                            category_id=cat.id,
                            merchant_raw="Fresh Market",
                            merchant_normalized="Fresh Market",
                            description_raw="Fresh Market",
                        )
                    )
            db.commit()

            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-cov-part")
            s_dec = compute_cashflow_summary(db, ctx, "household", "2026-12", months=1, source="auto")
            assert s_dec["data_coverage"] == {
                "earliest_valid_month": "2026-09",
                "latest_valid_month": "2026-12",
                "available_months_through_selected": 4,
            }


def test_plaid_create_link_token_requests_730_days_and_falls_back_on_invalid_field(tmp_path: Path) -> None:
    """create_link_token sends transactions.days_requested=730 and cleanly drops it on invalid_field retry."""
    from app.errors import ApiError
    from app.services.plaid_config import create_link_token, save_plaid_config

    app = create_app(Settings(data_dir=tmp_path / "vault_plaid_730", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Plaid Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        dek = app.state.vault_runtime.dek
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-plaid-730")
            save_plaid_config(
                db,
                ctx,
                dek,
                client_id="sandbox-client",
                secret="sandbox-secret",  # noqa: S106
                env="sandbox",
            )

            seen_payloads: list[dict] = []

            class _OkTransport:
                def post_json(self, env: str, path: str, payload: dict) -> dict:
                    seen_payloads.append(dict(payload))
                    return {"link_token": "link-sandbox-ok", "expiration": "2026-12-31T00:00:00Z"}

            out = create_link_token(db, ctx, dek, _OkTransport())
            assert out["link_token"] == "link-sandbox-ok"  # noqa: S105
            assert seen_payloads[0]["transactions"] == {"days_requested": 730}

            # Retry fallback when Plaid rejects transactions.days_requested with invalid_field
            retry_payloads: list[dict] = []

            class _FallbackTransport:
                def post_json(self, env: str, path: str, payload: dict) -> dict:
                    retry_payloads.append(dict(payload))
                    if "transactions" in payload:
                        raise ApiError("CONNECTOR_ERROR", "INVALID_FIELD: transactions.days_requested not supported", status_code=400)
                    return {"link_token": "link-sandbox-fallback", "expiration": "2026-12-31T00:00:00Z"}

            out2 = create_link_token(db, ctx, dek, _FallbackTransport())
            assert out2["link_token"] == "link-sandbox-fallback"  # noqa: S105
            assert len(retry_payloads) == 2
            assert retry_payloads[0]["transactions"] == {"days_requested": 730}
            assert "transactions" not in retry_payloads[1]
