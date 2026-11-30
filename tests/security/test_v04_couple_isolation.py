"""Independent QA & Security verification for v0.4 Couple / Household Mode (SEC-23..SEC-26, ADR-003 v2)."""

from __future__ import annotations

from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _make_v04_app(tmp_path: Path):
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v04", deployment_mode="local"))
    return app


def test_v04_multi_user_slots_idor_joint_dedup_and_aggregate_isolation(tmp_path: Path) -> None:
    app = _make_v04_app(tmp_path)

    with TestClient(app, base_url="http://127.0.0.1:8420") as client_a:
        # 1. Partner A initializes vault
        r_init = client_a.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Alex & Sam",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "alex-strong-passphrase-123",
            },
        )
        assert r_init.status_code == 201, r_init.text
        csrf_a = client_a.get("/api/v1/auth/csrf").json()["csrf_token"]
        h_a = {"X-CSRF-Token": csrf_a, "Origin": "http://127.0.0.1:8420"}

        # 2. Partner A enrolls Partner B with independent passphrase (SEC-23)
        r_mem = client_a.post(
            "/api/v1/household/members",
            headers=h_a,
            json={
                "display_name": "Sam",
                "email": "sam@example.com",
                "passphrase": "sam-independent-passphrase-456",
                "role": "partner",
            },
        )
        assert r_mem.status_code == 201, r_mem.text

        # Minimal /vault/users selector exposes no emails or financial data
        users_res = client_a.get("/api/v1/vault/users")
        assert users_res.status_code == 200
        users_text = users_res.text
        assert "alex@example.com" not in users_text and "sam@example.com" not in users_text

        # Partner A accounts: $10k Private, $20k Household, $50k Joint Primary
        a_priv = client_a.post(
            "/api/v1/accounts/manual",
            headers=h_a,
            json={
                "institution_id": "schwab",
                "name": "Alex Private",
                "mask_last4": "1111",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
                "visibility": "private",
            },
        ).json()["id"]
        client_a.post(
            "/api/v1/accounts/manual",
            headers=h_a,
            json={
                "institution_id": "vanguard",
                "name": "Alex Household",
                "mask_last4": "2222",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        )
        a_joint = client_a.post(
            "/api/v1/accounts/manual",
            headers=h_a,
            json={
                "institution_id": "stanford_fcu",
                "name": "Stanford FCU Joint Checking",
                "mask_last4": "4321",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

    # 3. Separate browser session for Partner B (unlocking with Partner B's OWN passphrase!)
    with TestClient(app, base_url="http://127.0.0.1:8420") as client_b:
        # Wrong passphrase (Partner A's passphrase for Partner B) MUST fail
        bad = client_b.post(
            "/api/v1/vault/unlock",
            json={"email": "sam@example.com", "passphrase": "alex-strong-passphrase-123"},
        )
        assert bad.status_code == 401

        ok_b = client_b.post(
            "/api/v1/vault/unlock",
            json={"email": "sam@example.com", "passphrase": "sam-independent-passphrase-456"},
        )
        assert ok_b.status_code == 200, ok_b.text
        csrf_b = client_b.get("/api/v1/auth/csrf").json()["csrf_token"]
        h_b = {"X-CSRF-Token": csrf_b, "Origin": "http://127.0.0.1:8420"}

        # Partner B creates $70k Private (same institution + mask_last4="4321"!) and $50k Household duplicate
        b_priv = client_b.post(
            "/api/v1/accounts/manual",
            headers=h_b,
            json={
                "institution_id": "stanford_fcu",
                "name": "Sam Private Secret",
                "mask_last4": "4321",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 7_000_000,
                "visibility": "private",
            },
        ).json()["id"]
        b_dup = client_b.post(
            "/api/v1/accounts/manual",
            headers=h_b,
            json={
                "institution_id": "stanford_fcu",
                "name": "Stanford FCU Joint Checking",
                "mask_last4": "4321",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # SEC-24: Partner B probing Partner A's private account -> uniform 404
        assert client_b.patch(f"/api/v1/accounts/{a_priv}", headers=h_b, json={"name": "hacked"}).status_code == 404
        assert client_b.post(
            f"/api/v1/accounts/{a_priv}/snapshots",
            headers=h_b,
            json={"snapshot_date": "2026-01-01", "balance_minor": 0},
        ).status_code == 404

        # SEC-26: Partner B attempting to mutate Partner A's household account -> 403
        assert client_b.patch(
            f"/api/v1/accounts/{a_joint}",
            headers=h_b,
            json={"visibility": "private"},
        ).status_code == 403

        # Joint candidates: MUST match (a_joint, b_dup) and MUST NEVER expose b_priv or a_priv
        cands = client_b.get("/api/v1/accounts/joint-candidates").json()["candidates"]
        cand_ids = {(c["primary_account"]["id"], c["duplicate_account"]["id"]) for c in cands}
        assert (a_joint, b_dup) in cand_ids or (b_dup, a_joint) in cand_ids
        assert all(b_priv not in pair and a_priv not in pair for pair in cand_ids)

        # Merge joint duplicate -> Household Net Worth for Partner B = $20k (A_HH) + $50k (Joint once!) + $70k (B_Priv) = $140k
        # NEVER $190k (2x Joint) and NEVER $150k (A_Priv leaked)!
        merge_res = client_b.post(
            "/api/v1/accounts/merge-joint",
            headers=h_b,
            json={"primary_account_id": a_joint, "duplicate_account_id": b_dup},
        )
        assert merge_res.status_code == 200, merge_res.text

        nw_b_hh = client_b.get("/api/v1/net-worth/summary?scope=household").json()["net_worth_minor"]
        assert nw_b_hh == 14_000_000

        # Partner B Mine = $70k (Joint $50k excluded!), Partner = $20k (A_HH only, A_Priv excluded!)
        nw_b_mine = client_b.get("/api/v1/net-worth/summary?scope=mine").json()["net_worth_minor"]
        nw_b_partner = client_b.get("/api/v1/net-worth/summary?scope=partner").json()["net_worth_minor"]
        assert nw_b_mine == 7_000_000
        assert nw_b_partner == 2_000_000

        # Unmerge restores duplicate account cleanly
        unmerge_res = client_b.post(f"/api/v1/accounts/{b_dup}/unmerge-joint", headers=h_b)
        assert unmerge_res.status_code == 200, unmerge_res.text
