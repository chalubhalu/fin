"""Independent QA tests for v0.6.0: Account Edit/Delete, Custom Providers, and Multi-Currency."""

from __future__ import annotations

from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _make_v06_app(tmp_path: Path):
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v06", deployment_mode="local"))
    return app


def test_v06_custom_provider_and_multi_currency_net_worth(tmp_path: Path) -> None:
    """Verify custom provider catalog, JPY exponent=0, EUR exponent=2, and separate currency_breakdowns."""
    app = _make_v06_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8420") as client:
        r_init = client.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Global Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "correct-horse-battery-staple",
            },
        )
        assert r_init.status_code == 201
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        h = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

        catalog = client.get("/api/v1/connectors/catalog").json()
        insts = catalog.get("institutions", catalog)
        if not any(i["institution_id"] == "custom" for i in insts):
            pytest.skip("v0.6.0 custom provider not yet implemented")

        # Create USD ($1,000), EUR (€2,500), and JPY (¥50,000 -> exponent 0)
        r_usd = client.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "chase",
                "name": "Chase USD",
                "mask_last4": "1111",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "currency": "USD",
                "current_balance_minor": 100_000,
            },
        )
        assert r_usd.status_code == 201
        assert r_usd.json()["currency_exponent"] == 2

        r_eur = client.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "custom",
                "custom_institution_name": "N26 Europe",
                "name": "N26 Euro",
                "mask_last4": "2222",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "currency": "EUR",
                "current_balance_minor": 250_000,
            },
        )
        assert r_eur.status_code == 201, r_eur.text
        eur_dto = r_eur.json()
        assert eur_dto["currency"] == "EUR"
        assert eur_dto["currency_exponent"] == 2
        assert eur_dto["institution_display_name"] == "N26 Europe"

        r_jpy = client.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "custom",
                "custom_institution_name": "Sony Bank",
                "name": "Tokyo Yen",
                "mask_last4": "3333",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "currency": "JPY",
                "current_balance_minor": 50_000,
            },
        )
        assert r_jpy.status_code == 201, r_jpy.text
        assert r_jpy.json()["currency_exponent"] == 0

        nw = client.get("/api/v1/net-worth/summary?scope=household").json()
        assert nw["has_multi_currency"] is True
        # Base currency USD net worth must NOT blindly add 250,000 EUR + 50,000 JPY!
        assert nw["net_worth_minor"] == 100_000
        by_ccy = {b["currency"]: b for b in nw["currency_breakdowns"]}
        assert by_ccy["USD"]["net_worth_minor"] == 100_000
        assert by_ccy["EUR"]["net_worth_minor"] == 250_000
        assert by_ccy["JPY"]["net_worth_minor"] == 50_000


def test_v06_edit_and_delete_account_owner_only(tmp_path: Path) -> None:
    """Verify PATCH extended fields, DELETE cascade, and SEC-24/SEC-26 owner-only isolation."""
    app = _make_v06_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8420") as client_a:
        client_a.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Edit Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "alex-strong-passphrase-123",
            },
        )
        csrf_a = client_a.get("/api/v1/auth/csrf").json()["csrf_token"]
        h_a = {"X-CSRF-Token": csrf_a, "Origin": "http://127.0.0.1:8420"}

        catalog = client_a.get("/api/v1/connectors/catalog").json()
        if not any(i["institution_id"] == "custom" for i in catalog.get("institutions", catalog)):
            pytest.skip("v0.6.0 not yet implemented")

        client_a.post(
            "/api/v1/household/members",
            headers=h_a,
            json={
                "display_name": "Sam",
                "email": "sam@example.com",
                "passphrase": "sam-independent-passphrase-456",
                "role": "partner",
            },
        )

        acc_priv = client_a.post(
            "/api/v1/accounts/manual",
            headers=h_a,
            json={
                "institution_id": "chase",
                "name": "Alex Priv",
                "mask_last4": "4444",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 100_000,
                "visibility": "private",
            },
        ).json()["id"]

        acc_hh = client_a.post(
            "/api/v1/accounts/manual",
            headers=h_a,
            json={
                "institution_id": "chase",
                "name": "Alex HH",
                "mask_last4": "5555",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 200_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Owner edits acc_hh -> custom N26 EUR
        patched = client_a.patch(
            f"/api/v1/accounts/{acc_hh}",
            headers=h_a,
            json={
                "name": "My Euro Checking",
                "institution_id": "custom",
                "custom_institution_name": "N26 Europe",
                "currency": "EUR",
                "current_balance_minor": 300_000,
            },
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["name"] == "My Euro Checking"
        assert patched.json()["currency"] == "EUR"
        assert patched.json()["current_balance_minor"] == 300_000

    # Partner B cannot delete Alex's private (404) or household (403) accounts
    with TestClient(app, base_url="http://127.0.0.1:8420") as client_b:
        client_b.post(
            "/api/v1/vault/unlock",
            json={"email": "sam@example.com", "passphrase": "sam-independent-passphrase-456"},
        )
        csrf_b = client_b.get("/api/v1/auth/csrf").json()["csrf_token"]
        h_b = {"X-CSRF-Token": csrf_b, "Origin": "http://127.0.0.1:8420"}

        assert client_b.delete(f"/api/v1/accounts/{acc_priv}", headers=h_b).status_code == 404
        assert client_b.delete(f"/api/v1/accounts/{acc_hh}", headers=h_b).status_code == 403

    # Owner deletes acc_hh cleanly
    with TestClient(app, base_url="http://127.0.0.1:8420") as client_a:
        client_a.post(
            "/api/v1/vault/unlock",
            json={"email": "alex@example.com", "passphrase": "alex-strong-passphrase-123"},
        )
        csrf_a = client_a.get("/api/v1/auth/csrf").json()["csrf_token"]
        h_a = {"X-CSRF-Token": csrf_a, "Origin": "http://127.0.0.1:8420"}
        del_res = client_a.delete(f"/api/v1/accounts/{acc_hh}", headers=h_a)
        assert del_res.status_code == 200, del_res.text
        assert del_res.json()["deleted"] is True
        accts = client_a.get("/api/v1/accounts?scope=household").json()["accounts"]
        assert not any(a["id"] == acc_hh for a in accts)
