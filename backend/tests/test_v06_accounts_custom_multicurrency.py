"""v0.6 tests: Account edit/delete, custom providers, multi-currency, and owner-only authorization."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_custom_provider_multicurrency_edit_and_delete(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)

    # 1. Create USD account ($1,000.00) + EUR custom account (€2,500.00) + JPY account (¥150,000)
    usd_acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Chase Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "currency": "USD",
            "current_balance_minor": 100000,
        },
    ).json()
    assert usd_acc["currency_exponent"] == 2

    eur_acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "custom",
            "custom_institution_name": "N26 Europe",
            "name": "N26 Euro Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "currency": "EUR",
            "current_balance_minor": 250000,
        },
    )
    assert eur_acc.status_code == 201, eur_acc.text
    eur_data = eur_acc.json()
    assert eur_data["institution_display_name"] == "N26 Europe"
    assert eur_data["currency"] == "EUR"
    assert eur_data["currency_exponent"] == 2

    jpy_acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "custom",
            "custom_institution_name": "MUFG Bank",
            "name": "Tokyo Yen",
            "account_class": "depository",
            "account_subtype": "savings",
            "is_liability": False,
            "currency": "JPY",
            "current_balance_minor": 150000,
        },
    ).json()
    assert jpy_acc["currency_exponent"] == 0

    # Net Worth summary must NOT blindly add EUR/JPY 1:1 into USD net_worth_minor
    nw = client.get("/api/v1/net-worth/summary?scope=household").json()
    assert nw["net_worth_minor"] == 100000
    assert nw["has_multi_currency"] is True
    ccys = {b["currency"]: b for b in nw["currency_breakdowns"]}
    assert ccys["USD"]["net_worth_minor"] == 100000
    assert ccys["EUR"]["net_worth_minor"] == 250000
    assert ccys["JPY"]["net_worth_minor"] == 150000

    # Edit EUR account balance & custom name
    patched = client.patch(
        f"/api/v1/accounts/{eur_data['id']}",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "N26 Updated",
            "custom_institution_name": "N26 Bank",
            "current_balance_minor": 300000,
        },
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "N26 Updated"
    assert patched.json()["institution_display_name"] == "N26 Bank"
    assert patched.json()["current_balance_minor"] == 300000

    # Delete JPY account
    deleted = client.delete(f"/api/v1/accounts/{jpy_acc['id']}", headers={"X-CSRF-Token": csrf})
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "account_id": jpy_acc["id"]}

    nw2 = client.get("/api/v1/net-worth/summary?scope=household").json()
    assert len(nw2["currency_breakdowns"]) == 2


def test_delete_account_owner_only_isolation(test_settings: Settings) -> None:
    app = create_app(test_settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        hh_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "chase",
                "name": "Alex Household",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 50000,
                "visibility": "household",
            },
        ).json()
        priv_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "chase",
                "name": "Alex Private",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 50000,
                "visibility": "private",
            },
        ).json()

        sam = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={"display_name": "Sam", "email": "sam@example.com", "passphrase": "sam-passphrase-456"},
        ).json()["member"]

        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        c.post("/api/v1/vault/unlock", json={"user_id": sam["id"], "passphrase": "sam-passphrase-456"})
        csrf_b = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        assert c.delete(f"/api/v1/accounts/{hh_acc['id']}", headers={"X-CSRF-Token": csrf_b}).status_code == 403
        assert c.delete(f"/api/v1/accounts/{priv_acc['id']}", headers={"X-CSRF-Token": csrf_b}).status_code == 404
