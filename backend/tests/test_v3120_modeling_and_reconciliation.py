"""Tests for v3.12.0: 10-Year Asset-Weighted Return Modeling & Cashflow <-> Tax Income Reconciliation (SEC-01)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Holding, PaystubSnapshot, Security, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.cashflow.flex_budget import get_cashflow_model
from app.services.income_reconciliation import reconcile_income_sources
from app.services.projection_service import compute_10y_weighted_return, get_assumptions_payload, simulate_forecast
from app.services.tax_service import compute_tax_estimate


@pytest.fixture()
def v3120_env(tmp_path: Path):
    app = create_app(Settings(data_dir=tmp_path / "vault_v3120", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        res = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Modeling Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert res.status_code in (200, 201), res.text
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        yield app, c, csrf


def test_10y_weighted_return_empty_and_asset_mix_comparison(tmp_path: Path) -> None:
    """Empty vault falls back to 60/40; equity-heavy mix yields higher 10Y CAGR than cash-heavy mix; weights sum to 10000 bps."""
    # 1) Empty vault -> default_60_40
    app_empty = create_app(Settings(data_dir=tmp_path / "vault_empty", secure_cookies=False))
    with TestClient(app_empty, base_url="http://127.0.0.1:8420") as c_empty:
        c_empty.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Empty Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        with Session(app_empty.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-empty")
            m_empty = compute_10y_weighted_return(db, ctx, "household")
            assert m_empty["basis"] == "default_60_40"
            assert sum(b["weight_bps"] for b in m_empty["buckets"]) == 10000

    # 2) Equity-heavy household vs Cash-heavy household
    app_eq = create_app(Settings(data_dir=tmp_path / "vault_eq", secure_cookies=False))
    with TestClient(app_eq, base_url="http://127.0.0.1:8420") as c_eq:
        c_eq.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Equity Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf_eq = c_eq.get("/api/v1/auth/csrf").json()["csrf_token"]
        brok_id = c_eq.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_eq},
            json={
                "institution_id": "vanguard",
                "name": "Synthetic Equity Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 90_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        c_eq.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_eq},
            json={
                "institution_id": "chase",
                "name": "Synthetic Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        )
        with Session(app_eq.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            sec = Security(symbol="VTI", name="Total Stock ETF", asset_class="us_equity")
            db.add(sec)
            db.flush()
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec.id,
                    quantity_decimal="3000",
                    unit_price_decimal="300.00",
                    market_value_minor=90_000_000,
                    cost_basis_minor=70_000_000,
                    quote_source="manual",
                )
            )
            db.commit()
            ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-eq")
            m_eq = compute_10y_weighted_return(db, ctx, "household")
            assert m_eq["basis"] == "10y_weighted_asset_mix"
            assert sum(b["weight_bps"] for b in m_eq["buckets"]) == 10000
            assump = get_assumptions_payload(db, ctx, "household")
            fc = simulate_forecast(db, ctx, "household")
            assert assump["historical_10y_model"]["weighted_return_10y_bps"] == m_eq["weighted_return_10y_bps"]
            assert fc["historical_10y_model"]["weighted_return_10y_bps"] == m_eq["weighted_return_10y_bps"]

    app_cash = create_app(Settings(data_dir=tmp_path / "vault_cash", secure_cookies=False))
    with TestClient(app_cash, base_url="http://127.0.0.1:8420") as c_cash:
        c_cash.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Cash Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf_cash = c_cash.get("/api/v1/auth/csrf").json()["csrf_token"]
        c_cash.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_cash},
            json={
                "institution_id": "chase",
                "name": "Synthetic HYSA",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 100_000_000,
                "visibility": "household",
            },
        )
        with Session(app_cash.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-cash")
            m_cash = compute_10y_weighted_return(db, ctx, "household")
            assert m_cash["basis"] == "10y_weighted_asset_mix"
            assert sum(b["weight_bps"] for b in m_cash["buckets"]) == 10000

    assert m_eq["weighted_return_10y_bps"] > m_cash["weighted_return_10y_bps"]


def test_income_reconciliation_missing_tax_w2_and_reconciled(v3120_env) -> None:
    """2 partners with 1 YTD paystub -> missing_tax_w2; 2 partners with 4 Cashflow streams & 2 YTD paystubs -> reconciled."""
    app, c, csrf = v3120_env
    tax_yr = date.today().year

    # Model 4 split income streams in Cashflow for 2 partners: Base + Bonus + RSU + Partner Base = $360k/yr
    cf_put = c.put(
        "/api/v1/cashflow/model",
        headers={"X-CSRF-Token": csrf},
        json={
            "income_streams": [
                {"name": "Alex Base Salary", "amount_minor": 1_250_000, "cadence": "monthly", "owner": "Alex"},
                {"name": "Alex Annual Bonus", "amount_minor": 250_000, "cadence": "monthly", "owner": "Alex"},
                {"name": "Alex RSU Vesting", "amount_minor": 250_000, "cadence": "monthly", "owner": "Alex"},
                {"name": "Sam Base Salary", "amount_minor": 1_250_000, "cadence": "monthly", "owner": "Sam"},
            ],
            "fixed_expenses": [],
            "everyday_expenses": {"low_minor": 200_000, "typical_minor": 250_000, "high_minor": 300_000, "categories": []},
            "sporadic_buckets": [],
        },
    )
    assert cf_put.status_code == 200, cf_put.text

    # Add 2nd partner (Sam) to household + seed ONLY 1 partner paystub (Alex $200k annualized) -> missing_tax_w2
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
        sam_id = sam.id
        db.add(
            PaystubSnapshot(
                household_id=alex.household_id,
                partner_user_id=alex.id,
                tax_year=tax_yr,
                employer_name="Synthetic Corp A",
                pay_date=date(tax_yr, 6, 30),
                pay_periods_per_year=24,
                periods_elapsed=12,
                ytd_gross_minor=10_000_000,
                ytd_fed_withheld_minor=1_500_000,
                ytd_ca_withheld_minor=500_000,
            )
        )
        db.commit()

        ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-rec")
        rec = reconcile_income_sources(db, ctx, "household", tax_year=tax_yr)
        assert rec["status"] == "missing_tax_w2"
        assert rec["cashflow_stream_count"] == 4
        assert rec["tax_source_count"] == 1
        assert rec["action_route"] == "/documents"

        # Both compute_tax_estimate and get_cashflow_model expose income_reconciliation
        tx = compute_tax_estimate(db, ctx, tax_year=tax_yr, scope="household")
        assert tx["income_reconciliation"]["status"] == "missing_tax_w2"
        cf_m = get_cashflow_model(db, ctx, scope="household")
        assert cf_m["income_reconciliation"]["status"] == "missing_tax_w2"

        # Now add Sam's YTD paystub ($140k annualized -> $340k combined vs $360k Cashflow across 4 streams)
        # Must be reconciled — NOT false-positive missing_tax_w2!
        db.add(
            PaystubSnapshot(
                household_id=alex.household_id,
                partner_user_id=sam_id,
                tax_year=tax_yr,
                employer_name="Synthetic Corp B",
                pay_date=date(tax_yr, 6, 30),
                pay_periods_per_year=24,
                periods_elapsed=12,
                ytd_gross_minor=7_000_000,
                ytd_fed_withheld_minor=1_000_000,
                ytd_ca_withheld_minor=350_000,
            )
        )
        db.commit()

        rec2 = reconcile_income_sources(db, ctx, "household", tax_year=tax_yr)
        assert rec2["status"] == "reconciled"
        assert rec2["cashflow_stream_count"] == 4
        assert rec2["tax_source_count"] == 2


def test_phantom_all_zero_filed_return_packet_filtered(v3120_env) -> None:
    """Non-return PDF parsed with all-$0 tax packet actuals must NOT be surfaced as filed_return."""
    import json
    from app.db.models import VaultDocument

    app, _c, _csrf = v3120_env
    tax_yr = date.today().year

    with Session(app.state.vault_runtime.engine) as db:
        alex = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert alex is not None
        phantom_summary = {
            "tax_packet": {
                "tax_year": tax_yr,
                "page_count": 11,
                "actuals": {
                    "fed_agi_minor": 0,
                    "fed_wages_minor": 0,
                    "fed_total_tax_minor": 0,
                    "ca_total_tax_minor": 0,
                    "fed_refund_minor": 0,
                    "fed_owed_minor": 0,
                },
                "sub_documents": [],
                "insights": [],
            }
        }
        db.add(
            VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="phantom-non-return-pdf",
                version_number=1,
                category="tax_return",
                title=f"Filed {tax_yr} Tax Return & Supporting Packet",
                document_date=f"{tax_yr}-04-15",
                filename="supporting_packet.pdf",
                file_ext="pdf",
                sha256="a" * 64,
                byte_size=12345,
                visibility="household",
                structured_summary_json=json.dumps(phantom_summary),
                raw_text_char_count=500,
            )
        )
        db.commit()

        ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-phantom")
        est = compute_tax_estimate(db, ctx, tax_year=tax_yr, scope="household", _include_reconciliation=False)
        assert est["filed_return"] is None
