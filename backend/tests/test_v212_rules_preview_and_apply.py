"""v2.12.0 tests: Null-safe categorization rules, live dry-run preview, and apply."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Category, Transaction, User
from app.main import create_app
from app.services.rules_service import _matches_rule
from app.db.models import CategorizationRule
from tests.conftest import init_and_get_csrf


def test_rules_null_safe_preview_apply_and_redos_validation(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v212_rules", deployment_mode="local")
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
            hh = user.household_id

            groceries = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Groceries"))
            uncat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Shopping"))
            xfer = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Internal Transfer"))
            assert groceries is not None and uncat is not None and xfer is not None

            # Empty merchant_normalized tx in DB (plus in-memory None check below)
            tx_null = Transaction(
                household_id=hh,
                account_id=chk["id"],
                idempotency_fingerprint="fp_wf_null",
                posted_date=date(2026, 11, 15),
                amount_minor=-8450,
                currency="USD",
                status="posted",
                merchant_raw="WHOLEFDS #102",
                merchant_normalized="",
                description_raw="WHOLEFDS #102 AUSTIN TX",
                category_id=uncat.id,
            )
            tx_already = Transaction(
                household_id=hh,
                account_id=chk["id"],
                idempotency_fingerprint="fp_wf_already",
                posted_date=date(2026, 11, 10),
                amount_minor=-4200,
                currency="USD",
                status="posted",
                merchant_raw="WHOLEFDS #102",
                merchant_normalized="WHOLEFDS #102",
                description_raw="WHOLEFDS #102",
                category_id=groceries.id,
            )
            tx_xfer = Transaction(
                household_id=hh,
                account_id=chk["id"],
                idempotency_fingerprint="fp_rh_xfer",
                posted_date=date(2026, 11, 12),
                amount_minor=-50_000,
                currency="USD",
                status="posted",
                merchant_raw="ROBINHOOD FUNDING",
                merchant_normalized="ROBINHOOD FUNDING",
                description_raw="ROBINHOOD FUNDING",
                category_id=uncat.id,
            )
            db.add_all([tx_null, tx_already, tx_xfer])
            db.commit()

            # Direct unit check on null merchant_normalized & null description_raw
            dummy_rule = CategorizationRule(
                household_id=hh,
                name="Whole Foods",
                priority=100,
                match_field="merchant",
                match_operator="contains",
                match_value="WHOLEFDS",
            )
            in_mem_null_tx = Transaction(
                household_id=hh,
                account_id=chk["id"],
                idempotency_fingerprint="fp_mem",
                posted_date=date(2026, 11, 15),
                amount_minor=-100,
                currency="USD",
                status="posted",
                merchant_raw="WHOLEFDS #102",
                merchant_normalized=None,
                description_raw=None,
            )
            assert _matches_rule(dummy_rule, in_mem_null_tx, None) is True
            assert _matches_rule(dummy_rule, tx_null, None) is True

            groceries_id = groceries.id
            xfer_id = xfer.id
            tx_null_id = tx_null.id
            tx_xfer_id = tx_xfer.id

        # 1. Preview without mutating
        prev = c.post(
            "/api/v1/rules/preview",
            headers={"X-CSRF-Token": csrf},
            json={
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "WHOLEFDS",
                "assign_category_id": groceries_id,
                "mark_as_transfer": False,
            },
        )
        assert prev.status_code == 200
        pdata = prev.json()
        assert pdata["matched_count"] == 2
        assert pdata["would_update_count"] == 1
        assert pdata["already_matching_count"] == 1
        assert pdata["sample_matches"][0]["will_change"] is True
        assert pdata["sample_matches"][0]["new_category_name"] == "Groceries"

        # 2. ReDoS / invalid regex rejected with 422
        bad = c.post(
            "/api/v1/rules/preview",
            headers={"X-CSRF-Token": csrf},
            json={
                "match_field": "merchant",
                "match_operator": "regex",
                "match_value": "(a+)+",
                "assign_category_id": groceries_id,
            },
        )
        assert bad.status_code == 422

        # 3. Create & apply Groceries rule
        created = c.post(
            "/api/v1/rules",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Whole Foods -> Groceries",
                "priority": 100,
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "WHOLEFDS",
                "assign_category_id": groceries_id,
                "mark_as_transfer": False,
            },
        )
        assert created.status_code == 201
        rule_id = created.json()["id"]

        applied = c.post(
            "/api/v1/rules/apply",
            headers={"X-CSRF-Token": csrf},
            json={"dry_run": False, "rule_id": rule_id},
        )
        assert applied.status_code == 200
        assert applied.json()["matched_count"] == 2
        assert applied.json()["updated_count"] == 1

        # Re-preview shows 0 would_update_count
        prev2 = c.post(
            "/api/v1/rules/preview",
            headers={"X-CSRF-Token": csrf},
            json={
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "WHOLEFDS",
                "assign_category_id": groceries_id,
            },
        )
        assert prev2.json()["would_update_count"] == 0
        assert prev2.json()["already_matching_count"] == 2

        # 4. Internal Transfer category rule auto-sets is_internal_transfer & is_excluded_from_cashflow
        xfer_rule = c.post(
            "/api/v1/rules",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Robinhood -> Internal Transfer",
                "priority": 90,
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "ROBINHOOD FUNDING",
                "assign_category_id": xfer_id,
                "mark_as_transfer": False,
            },
        ).json()
        c.post(
            "/api/v1/rules/apply",
            headers={"X-CSRF-Token": csrf},
            json={"dry_run": False, "rule_id": xfer_rule["id"]},
        )

        with Session(app.state.vault_runtime.engine) as db:
            reloaded_wf = db.get(Transaction, tx_null_id)
            reloaded_rh = db.get(Transaction, tx_xfer_id)
            assert reloaded_wf is not None and reloaded_wf.category_id == groceries_id
            assert reloaded_rh is not None
            assert reloaded_rh.category_id == xfer_id
            assert reloaded_rh.is_internal_transfer is True
            assert reloaded_rh.is_excluded_from_cashflow is True
