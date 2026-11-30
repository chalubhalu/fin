"""v0.4 tests: Multi-slot partner onboarding, independent unlock, owner-only PATCH, and safe joint dedup."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_partner_enrollment_independent_key_slot_and_joint_dedup(test_settings: Settings) -> None:
    app = create_app(test_settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Owner creates household-visible Chase checking ending in 4321 ($5,000.00)
        a_chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "chase",
                "name": "Chase Joint Checking (Alex)",
                "mask_last4": "4321",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 500000,
                "visibility": "household",
            },
        ).json()

        # Enroll Partner Sam with independent Argon2id passphrase
        m_res = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "display_name": "Sam",
                "email": "sam@example.com",
                "passphrase": "sam-passphrase-456",
                "role": "partner",
            },
        )
        assert m_res.status_code == 201, m_res.text
        sam_id = m_res.json()["member"]["id"]

        hh_sum = c.get("/api/v1/household/summary").json()
        assert len(hh_sum["members"]) == 2

        # Lock vault and verify /vault/users returns minimal selector (no email/balances)
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        users_res = c.get("/api/v1/vault/users").json()["users"]
        assert len(users_res) == 2
        assert all("email" not in u for u in users_res)

        # Sam unlocks vault using Sam's own passphrase & user_id
        unlock_sam = c.post(
            "/api/v1/vault/unlock",
            json={"user_id": sam_id, "passphrase": "sam-passphrase-456"},
        )
        assert unlock_sam.status_code == 200, unlock_sam.text
        assert unlock_sam.json()["user"]["email"] == "sam@example.com"
        csrf_b = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # Sam cannot mutate Alex's household-visible account (403 SEC-26)
        forbid = c.patch(
            f"/api/v1/accounts/{a_chk['id']}",
            headers={"X-CSRF-Token": csrf_b},
            json={"name": "Hijacked"},
        )
        assert forbid.status_code == 403

        # Sam adds a PRIVATE account ending in 4321 ($9,999.00) -> MUST NOT appear in joint-candidates
        sam_priv = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_b},
            json={
                "institution_id": "chase",
                "name": "Sam Private Checking",
                "mask_last4": "4321",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 999900,
                "visibility": "private",
            },
        ).json()
        assert len(c.get("/api/v1/accounts/joint-candidates").json()["candidates"]) == 0

        # Sam adds a HOUSEHOLD-visible feed for the same joint Chase checking ($5,000.00)
        sam_joint = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_b},
            json={
                "institution_id": "chase",
                "name": "Chase Joint Checking (Sam)",
                "mask_last4": "4321",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 500000,
                "visibility": "household",
            },
        ).json()

        cands = c.get("/api/v1/accounts/joint-candidates").json()["candidates"]
        assert len(cands) == 1

        # Before merge, Net Worth double-counts $5,000 + $5,000 (+ Sam's $9,999 private)
        assert c.get("/api/v1/net-worth/summary?scope=household").json()["net_worth_minor"] == 1999900

        # Merge joint -> primary promoted to shared, duplicate suppressed, Net Worth = $5,000 + $9,999
        merged = c.post(
            "/api/v1/accounts/merge-joint",
            headers={"X-CSRF-Token": csrf_b},
            json={"primary_account_id": a_chk["id"], "duplicate_account_id": sam_joint["id"]},
        )
        assert merged.status_code == 200
        assert merged.json()["primary_account"]["ownership_scope"] == "shared"
        assert c.get("/api/v1/net-worth/summary?scope=household").json()["net_worth_minor"] == 1499900

        # Joint account is EXCLUDED from Sam's Mine view ($9,999 only)
        assert c.get("/api/v1/net-worth/summary?scope=mine").json()["net_worth_minor"] == 999900

        # Unmerge restores duplicate
        unmerged = c.post(
            f"/api/v1/accounts/{sam_joint['id']}/unmerge-joint",
            headers={"X-CSRF-Token": csrf_b},
        )
        assert unmerged.status_code == 200
        assert c.get("/api/v1/net-worth/summary?scope=household").json()["net_worth_minor"] == 1999900

        # Switch back to Alex and verify Alex gets 404 on Sam's private account
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_b})
        c.post("/api/v1/vault/unlock", json={"email": "alex@example.com", "passphrase": "alex-passphrase-123"})
        csrf_a2 = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        assert c.patch(
            f"/api/v1/accounts/{sam_priv['id']}",
            headers={"X-CSRF-Token": csrf_a2},
            json={"visibility": "household"},
        ).status_code == 404
