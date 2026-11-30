"""Tests for exact financial arithmetic, Net Worth identity, and couple isolation."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from app.db.models import Account, AccountOwner, User, new_uuid
from app.security.crypto import hash_passphrase
from app.services.portfolio_math import compute_market_value_minor
from tests.conftest import init_and_get_csrf


def test_market_value_decimal_rounding() -> None:
    # 0.000125 * 95432.10 = 11.9290125 -> 1192.90125 cents -> 1193 cents
    assert compute_market_value_minor("0.000125", "95432.10") == 1193
    # Banker's rounding (ROUND_HALF_EVEN): 1.005 -> 100 cents, 1.015 -> 102 cents
    assert compute_market_value_minor("1", "1.005") == 100
    assert compute_market_value_minor("1", "1.015") == 102


def test_net_worth_identity_and_couple_isolation(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)

    # Create Partner A's Stanford FCU checking ($10,000.00) and Chase card ($1,250.00 liability)
    r1 = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "stanford_fcu",
            "name": "Stanford FCU Checking",
            "mask_last4": "1234",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 1000000,
            "visibility": "household",
        },
    )
    assert r1.status_code == 201
    sfcu_id = r1.json()["id"]

    r2 = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Chase Freedom",
            "mask_last4": "5678",
            "account_class": "credit",
            "account_subtype": "credit_card",
            "is_liability": True,
            "current_balance_minor": 125000,
            "visibility": "private",
        },
    )
    assert r2.status_code == 201

    # Add snapshot with holdings to Schwab account
    r3 = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "schwab",
            "name": "Schwab Brokerage",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 500000,
            "visibility": "household",
        },
    )
    assert r3.status_code == 201
    schwab_id = r3.json()["id"]

    snap_res = client.post(
        f"/api/v1/accounts/{schwab_id}/snapshots",
        headers={"X-CSRF-Token": csrf},
        json={
            "snapshot_date": date.today().isoformat(),
            "balance_minor": 500000,
            "holdings": [
                {
                    "symbol": "VTI",
                    "name": "Vanguard Total Stock Market ETF",
                    "asset_class": "us_equity",
                    "quantity_decimal": "20.0",
                    "unit_price_decimal": "250.00",
                    "cost_basis_minor": 400000,
                }
            ],
        },
    )
    assert snap_res.status_code == 201

    # Verify Net Worth Identity: (1,000,000 + 500,000) - 125,000 = 1,375,000
    nw = client.get("/api/v1/net-worth/summary?scope=household").json()
    assert nw["assets_minor"] == 1500000
    assert nw["liabilities_minor"] == 125000
    assert nw["net_worth_minor"] == 1375000

    # Verify portfolio totals reconcile with holdings
    port = client.get("/api/v1/portfolio/summary?scope=household").json()
    assert port["total_value_minor"] == 500000
    assert port["unrealized_gain_minor"] == 100000

    # Seed Partner B with a private account + a suppressed duplicate of sfcu_id
    runtime = client.app.state.vault_runtime
    with runtime.session_factory() as db:
        partner_id = new_uuid()
        household_id = r1.json()["owner_user_id"]  # lookup household from existing account
        acc_row = db.get(Account, sfcu_id)
        household_id = acc_row.household_id
        partner = User(
            id=partner_id,
            household_id=household_id,
            email="sam@example.com",
            display_name="Sam",
            password_hash=hash_passphrase("partner-passphrase-123"),
            role="partner",
        )
        db.add(partner)
        db.flush()

        partner_private = Account(
            id=new_uuid(),
            household_id=household_id,
            owner_user_id=partner_id,
            institution_id="vanguard",
            name="Sam Private IRA",
            account_class="retirement",
            account_subtype="roth_ira",
            is_liability=False,
            ownership_scope="individual",
            visibility="private",
            current_balance_minor=9999900,
        )
        suppressed_dup = Account(
            id=new_uuid(),
            household_id=household_id,
            owner_user_id=partner_id,
            institution_id="stanford_fcu",
            name="Stanford FCU Checking (Dup)",
            account_class="depository",
            account_subtype="checking",
            is_liability=False,
            ownership_scope="shared",
            visibility="household",
            merged_into_account_id=sfcu_id,
            is_suppressed=True,
            current_balance_minor=1000000,
        )
        db.add(partner_private)
        db.add(suppressed_dup)
        db.flush()
        db.add(AccountOwner(account_id=partner_private.id, user_id=partner_id, split_bps=10000))
        db.commit()
        partner_private_id = partner_private.id

    # Partner A MUST NOT see Partner B's private account in ANY scope or total
    nw_after = client.get("/api/v1/net-worth/summary?scope=household").json()
    assert nw_after["net_worth_minor"] == 1375000
    partner_view = client.get("/api/v1/accounts?scope=partner").json()
    assert partner_view["accounts"] == []

    # Cross-user IDOR on Partner B's private account must return uniform 404
    idor = client.patch(
        f"/api/v1/accounts/{partner_private_id}",
        headers={"X-CSRF-Token": csrf},
        json={"visibility": "household"},
    )
    assert idor.status_code == 404
