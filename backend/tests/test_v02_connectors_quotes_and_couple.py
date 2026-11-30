"""v0.2 tests: Couple defaults, SSRF, AAD tamper, LocalSessionSync, SimpleFIN, and live MarketDataService."""

from __future__ import annotations

import base64
from datetime import date
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag
from fastapi.testclient import TestClient

from app.db.models import Account, AccountOwner, User, new_uuid
from app.errors import ApiError
from app.security.crypto import decrypt_connection_secret, encrypt_connection_secret, hash_passphrase
from app.security.ssrf import validate_https_url_and_resolve
from app.services.connectors import validate_allowed_domain, validate_readonly_scopes
from tests.conftest import init_and_get_csrf


class _FakeTransport:
    def __init__(self, *, fail_sync_401: bool = False) -> None:
        self.fail_sync_401 = fail_sync_401
        self.last_ephemeral_dir: Path | None = None

    def claim_simplefin_token(self, claim_url: str) -> str:
        return "https://bridge.simplefin.org/simplefin/abc123"

    def fetch_simplefin_accounts(self, access_url: str) -> dict:
        return {
            "accounts": [
                {
                    "id": "sf-vanguard-1",
                    "name": "Vanguard Brokerage",
                    "account_class": "retirement",
                    "account_subtype": "roth_ira",
                    "balance": "15000.00",
                    "currency": "USD",
                    "transactions": [
                        {
                            "id": "tx-recent-1",
                            "posted_date": date.today().isoformat(),
                            "amount": "500.00",
                            "description": "Monthly Contribution",
                        },
                        {
                            "id": "tx-backdate-1",
                            "posted_date": "2018-01-01",
                            "amount": "-999.00",
                            "description": "Bogus Historical Backdate",
                        },
                    ],
                }
            ]
        }

    def run_local_session_login(self, institution_id: str, allowed_domains: list[str], ephemeral_dir: Path) -> dict:
        self.last_ephemeral_dir = ephemeral_dir
        (ephemeral_dir / "Cookies").write_text("sensitive-cookie", encoding="utf-8")
        return {"login_url": f"https://{allowed_domains[0]}/login", "cookies": {"sid": "synth-cookie-val"}}

    def fetch_local_session_data(self, institution_id: str, allowed_domains: list[str], cookies: dict) -> dict:
        if self.fail_sync_401:
            raise ApiError("UNAUTHORIZED", "MFA required", status_code=401)
        return {
            "accounts": [
                {
                    "id": "ls-my529-1",
                    "name": "my529 College",
                    "account_class": "529",
                    "account_subtype": "529",
                    "balance": "12550.00",
                    "currency": "USD",
                    "transactions": [],
                }
            ]
        }


def test_ssrf_aad_and_readonly_scope_guards() -> None:
    for bad in ("http://bridge.simplefin.org/claim", "https://127.0.0.1/x", "https://169.254.169.254/latest", "https://10.0.0.5/x"):
        with pytest.raises(ApiError):
            validate_https_url_and_resolve(bad)

    with pytest.raises(ApiError):
        validate_allowed_domain("https://evil.com/login", ["my529.org"])

    with pytest.raises(ApiError):
        validate_readonly_scopes({"scopes": ["read", "trade"]})

    dek = b"0" * 32
    ct, nonce = encrypt_connection_secret(dek, "conn-1", "simplefin", "user-1", {"access_url": "https://x"})
    assert decrypt_connection_secret(dek, "conn-1", "simplefin", "user-1", ct, nonce)["access_url"] == "https://x"
    with pytest.raises(InvalidTag):
        decrypt_connection_secret(dek, "conn-1", "simplefin", "user-2", ct, nonce)


def test_adr003_v2_household_default_and_joint_excluded_from_mine_partner(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    # Default visibility is now "household"
    r1 = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Individual Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 200000,
        },
    )
    assert r1.status_code == 201
    assert r1.json()["visibility"] == "household"
    owner_id = r1.json()["owner_user_id"]

    # Add a Joint (shared) account directly in DB
    runtime = client.app.state.vault_runtime
    with runtime.session_factory() as db:
        acc_row = db.get(Account, r1.json()["id"])
        joint = Account(
            id=new_uuid(),
            household_id=acc_row.household_id,
            owner_user_id=owner_id,
            institution_id="stanford_fcu",
            name="Joint Checking",
            account_class="depository",
            account_subtype="checking",
            is_liability=False,
            ownership_scope="shared",
            visibility="household",
            current_balance_minor=500000,
        )
        db.add(joint)
        db.flush()
        db.add(AccountOwner(account_id=joint.id, user_id=owner_id, split_bps=5000))
        db.commit()

    # Household view includes both ($2,000 + $5,000 = $7,000)
    hh = client.get("/api/v1/net-worth/summary?scope=household").json()
    assert hh["net_worth_minor"] == 700000

    # Mine view EXCLUDES Joint (shared) account ($2,000 only)
    mine = client.get("/api/v1/net-worth/summary?scope=mine").json()
    assert mine["net_worth_minor"] == 200000


def test_local_session_ephemeral_wipe_circuit_breaker_and_simplefin_backdate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    csrf = init_and_get_csrf(client)
    transport = _FakeTransport(fail_sync_401=False)
    client.app.state.connector_transport = transport

    # Stub DNS resolution for synthetic simplefin URL
    monkeypatch.setattr("app.services.connectors.validate_https_url_and_resolve", lambda u: u)

    # 1. LocalSessionSync (Tier A $0) wipes ephemeral dir and syncs
    ls_res = client.post(
        "/api/v1/connections",
        headers={"X-CSRF-Token": csrf},
        json={"institution_id": "my529", "connector_type": "local_session"},
    )
    assert ls_res.status_code == 201, ls_res.text
    ls_id = ls_res.json()["connection"]["id"]
    assert transport.last_ephemeral_dir is not None
    assert not transport.last_ephemeral_dir.exists()  # SEC-15: zero plaintext profile left on disk

    sync1 = client.post(f"/api/v1/connections/{ls_id}/sync", headers={"X-CSRF-Token": csrf})
    assert sync1.status_code == 200
    assert sync1.json()["status"] == "success"
    assert sync1.json()["accounts_updated"] == 1

    # Circuit breaker trips to needs_reauth on 401
    transport.fail_sync_401 = True
    sync_mfa = client.post(f"/api/v1/connections/{ls_id}/sync", headers={"X-CSRF-Token": csrf})
    assert sync_mfa.json()["status"] == "needs_reauth"

    # 2. SimpleFIN (Tier B) quarantines back-dated Vanguard transactions
    token = base64.b64encode(b"https://bridge.simplefin.org/simplefin/claim/xyz").decode("ascii")
    sf_res = client.post(
        "/api/v1/connections",
        headers={"X-CSRF-Token": csrf},
        json={"institution_id": "vanguard", "connector_type": "simplefin", "setup_token": token},
    )
    assert sf_res.status_code == 201
    sf_id = sf_res.json()["connection"]["id"]
    sf_sync = client.post(f"/api/v1/connections/{sf_id}/sync", headers={"X-CSRF-Token": csrf}).json()
    assert sf_sync["txns_added"] == 2
    assert sf_sync["quarantined_txns"] == 1


def test_quotes_refresh_and_offline_fallback(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "schwab",
            "name": "Schwab Brokerage",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 200000,
        },
    ).json()
    client.post(
        f"/api/v1/accounts/{acc['id']}/snapshots",
        headers={"X-CSRF-Token": csrf},
        json={
            "snapshot_date": date.today().isoformat(),
            "balance_minor": 200000,
            "holdings": [
                {
                    "symbol": "VTI",
                    "name": "Vanguard Total Stock Market",
                    "asset_class": "us_equity",
                    "quantity_decimal": "10",
                    "unit_price_decimal": "200.00",
                    "cost_basis_minor": 180000,
                }
            ],
        },
    )

    # Refresh quotes with live mock price $250.00 -> MV $2,500.00, UG +$700.00 (+3889 bps)
    client.app.state.quote_fetcher = lambda syms: {s: ("250.0000", "yfinance") for s in syms}
    q_res = client.post("/api/v1/quotes/refresh", headers={"X-CSRF-Token": csrf}).json()
    assert q_res["updated_count"] == 1
    assert q_res["stale_count"] == 0

    summary = client.get("/api/v1/portfolio/summary?scope=household").json()
    assert summary["total_value_minor"] == 250000
    assert summary["unrealized_gain_minor"] == 70000
    assert summary["unrealized_gain_bps"] == 3889
    assert summary["has_stale_quotes"] is False

    # Offline fallback retains $250.00 and marks stale
    client.app.state.quote_fetcher = lambda syms: {}
    q_off = client.post("/api/v1/quotes/refresh", headers={"X-CSRF-Token": csrf}).json()
    assert q_off["updated_count"] == 0
    assert q_off["stale_count"] == 1
    summary_stale = client.get("/api/v1/portfolio/summary?scope=household").json()
    assert summary_stale["total_value_minor"] == 250000
    assert summary_stale["has_stale_quotes"] is True


def test_default_connector_transport_headless_and_cookie_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.connectors import DefaultConnectorTransport

    transport = DefaultConnectorTransport(login_timeout_seconds=1)
    # Linux container without DISPLAY fails cleanly with actionable message
    monkeypatch.setattr("app.services.connectors.sys.platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with pytest.raises(ApiError) as exc_info:
        transport.run_local_session_login("robinhood_banking", ["robinhood.com"], tmp_path)
    assert exc_info.value.status_code == 422

    # Missing cookies in fetch_local_session_data -> 401 UNAUTHORIZED (trips circuit breaker)
    with pytest.raises(ApiError) as exc2:
        transport.fetch_local_session_data("robinhood_banking", ["robinhood.com"], {})
    assert exc2.value.status_code == 401
