"""v2.22.0 tests: Multi-Bureau Credit Rating & Tradeline Linking, HNW Advisor Overhaul, and Per-Profile Financial Checklist."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Holding, Security, User
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_credit_3_bureaus_tradeline_auto_match_link_and_create_account(tmp_path: Path) -> None:
    """Credit API supports all 3 bureaus, auto-matches by last4, 1-click links, and 1-click creates liability accounts."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        # Existing credit card with mask 4242
        cc_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "mask_last4": "4242",
                "current_balance_minor": 120_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Log all 3 bureau scores
        for bureau, score in (("experian", 790), ("equifax", 785), ("transunion", 805)):
            r = c.post(
                "/api/v1/credit/scores",
                headers={"X-CSRF-Token": csrf},
                json={"bureau": bureau, "score": score, "utilization_bps": 450, "on_time_payment_bps": 10000},
            )
            assert r.status_code == 201, r.text

        # Add 2 tradelines: one matching Chase 4242, one new Auto Loan
        tl1 = c.post(
            "/api/v1/credit/accounts",
            headers={"X-CSRF-Token": csrf},
            json={
                "bureau": "experian",
                "creditor_name": "CHASE CARD",
                "account_type": "credit_card",
                "last4": "4242",
                "reported_balance_minor": 120_000,
                "credit_limit_minor": 2_500_000,
            },
        ).json()
        tl2 = c.post(
            "/api/v1/credit/accounts",
            headers={"X-CSRF-Token": csrf},
            json={
                "bureau": "equifax",
                "creditor_name": "ALLY AUTO FINANCE",
                "account_type": "auto_loan",
                "last4": "9876",
                "reported_balance_minor": 1_800_000,
                "credit_limit_minor": 0,
            },
        ).json()

        assert tl1["suggested_account_id"] == cc_id
        assert tl1["match_confidence"] == "high"

        summ = c.get("/api/v1/credit/summary?scope=household").json()
        assert summ["composite_score"] == 793
        assert len(summ["latest_by_bureau"]) == 3
        assert summ["unlinked_count"] == 2

        # 1-click link tl1 -> cc_id
        lnk = c.post(
            f"/api/v1/credit/accounts/{tl1['id']}/link",
            headers={"X-CSRF-Token": csrf},
            json={"account_id": cc_id},
        )
        assert lnk.status_code == 200
        assert lnk.json()["linked_account_id"] == cc_id

        # 1-click create-account for tl2
        cr = c.post(
            f"/api/v1/credit/accounts/{tl2['id']}/create-account",
            headers={"X-CSRF-Token": csrf},
        )
        assert cr.status_code == 201, cr.text
        created_acc = cr.json()["account"]
        assert created_acc["account_class"] == "loan"
        assert created_acc["is_liability"] is True
        assert created_acc["current_balance_minor"] == 1_800_000

        summ2 = c.get("/api/v1/credit/summary?scope=household").json()
        assert summ2["unlinked_count"] == 0


def test_hnw_advisor_positioning_ladder_recommendations_and_learning_modules(tmp_path: Path) -> None:
    """Advisor returns HNW positioning ladder (Top 0.5%, 0.1%, 0.01%), HNW strategy recs, and learning modules."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 1_500_000_000,  # $15M (VHNW, Top 0.5% for 35-44)
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            alex.birth_year = 1988
            sec = Security(symbol="GOOG", name="Alphabet Inc", asset_class="us_equities")
            db.add(sec)
            db.flush()
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec.id,
                    quantity_decimal="50000.0000",
                    unit_price_decimal="300.0000",
                    market_value_minor=1_500_000_000,
                    quote_source="manual",
                )
            )
            db.commit()

        adv = c.get("/api/v1/advisor/recommendations?scope=household").json()
        pos = adv["hnw_positioning"]
        assert pos["top_pct_label"] == "Top 0.5%"
        assert pos["hnw_tier"] == "VHNW ($5M+)"
        assert pos["next_tier_label"] == "UHNW ($30M+)"
        assert len(pos["ladder"]) == 7

        rec_ids = {r["id"] for r in adv["recommendations"]}
        assert "hnw-single-stock-goog" in rec_ids
        assert "hnw-daf-appreciated-stock" in rec_ids
        assert "hnw-umbrella-liability" in rec_ids
        assert len(adv["learning_modules"]) >= 4


def test_per_profile_checklist_filtering_status_and_custom_tasks(tmp_path: Path) -> None:
    """Checklist filters by member_id, persists status/decision/note, creates custom tasks, and tracks completion bps."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            alex_id = alex.id
            jordan = User(
                household_id=alex.household_id,
                email="jordan@example.com",
                display_name="Jordan",
                role="partner",
                password_hash=alex.password_hash,
            )
            db.add(jordan)
            db.commit()
            jordan_id = jordan.id

        chk_alex = c.get(f"/api/v1/checklist?member_id={alex_id}").json()
        assert chk_alex["items"] == chk_alex["tasks"]
        assert chk_alex["pending_count"] == sum(1 for t in chk_alex["tasks"] if t["status"] == "pending")
        assert all(t["owner_name"] == t["owner_display_name"] and t["owner_name"] for t in chk_alex["tasks"])
        assert len(chk_alex["members"]) == 2
        alex_keys = [t["task_key"] for t in chk_alex["tasks"]]
        assert f"profile-birth-year-{alex_id}" in alex_keys
        assert f"profile-birth-year-{jordan_id}" not in alex_keys

        # Mark one task completed with decision_value & user_note
        st_res = c.post(
            f"/api/v1/checklist/profile-birth-year-{alex_id}/status",
            headers={"X-CSRF-Token": csrf},
            json={"status": "completed", "decision_value": "1988", "user_note": "Verified passport"},
        )
        assert st_res.status_code == 200
        assert st_res.json()["status"] == "completed"

        # Create custom task for Jordan
        cust = c.post(
            "/api/v1/checklist/custom",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "Review Jordan 401k Beneficiaries",
                "description": "Confirm primary & contingent beneficiaries",
                "category": "estate",
                "task_type": "verify",
                "owner_user_id": jordan_id,
            },
        )
        assert cust.status_code == 201
        cust_key = cust.json()["task_key"]

        chk_jordan = c.get(f"/api/v1/checklist?member_id={jordan_id}").json()
        assert any(t["task_key"] == cust_key for t in chk_jordan["tasks"])

        chk_alex_after = c.get(f"/api/v1/checklist?member_id={alex_id}").json()
        assert chk_alex_after["completed_count"] == 1
        assert chk_alex_after["completion_bps"] > 0
