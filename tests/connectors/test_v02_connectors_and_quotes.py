"""Independent QA tests for v0.2 connectors, SSRF, circuit breakers, quotes, and couple defaults."""

from __future__ import annotations

import base64
from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _init_v02_client(tmp_path: Path) -> tuple[TestClient, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v02", deployment_mode="local"))
    client = TestClient(app, base_url="http://127.0.0.1:8420")
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "QA v0.2 Household",
            "display_name": "Alice",
            "email": "alice@example.com",
            "passphrase": "qa-correct-horse-battery-staple",
        },
    )
    assert res.status_code == 201, res.text
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, csrf


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://bridge.simplefin.org/claim/abc",
        "https://127.0.0.1/claim/abc",
        "https://10.0.0.1/claim/abc",
        "https://172.16.0.5/claim/abc",
        "https://192.168.1.10/claim/abc",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/claim/abc",
    ],
)
def test_sec17_simplefin_ssrf_blocked(tmp_path: Path, bad_url: str) -> None:
    """SEC-17: SimpleFIN Setup Token pointing to http:// or loopback/RFC1918/metadata IPs MUST fail closed."""
    client, csrf = _init_v02_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}
    setup_token = base64.b64encode(bad_url.encode("utf-8")).decode("ascii")
    res = client.post(
        "/api/v1/connections",
        headers=headers,
        json={
            "institution_id": "chase",
            "connector_type": "simplefin",
            "setup_token": setup_token,
        },
    )
    assert res.status_code in (400, 403, 422), f"SSRF URL {bad_url} was not rejected: {res.status_code} {res.text}"
    assert bad_url not in res.text


def test_v02_couple_default_household_and_joint_exclusion(tmp_path: Path) -> None:
    """ADR-003 v2: New accounts default to 'household', and shared/joint accounts are excluded from Mine/Partner."""
    client, csrf = _init_v02_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    # 1. Default visibility must be 'household'
    r_ind = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "stanford_fcu",
            "name": "Alice Checking",
            "mask_last4": "1111",
            "account_class": "bank",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 100_000,
        },
    )
    assert r_ind.status_code == 201
    assert r_ind.json()["visibility"] == "household"

    # 2. Explicit private opt-out works
    r_priv = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "schwab",
            "name": "Alice Private",
            "mask_last4": "3333",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 200_000,
            "visibility": "private",
        },
    )
    assert r_priv.status_code == 201
    assert r_priv.json()["visibility"] == "private"

    # 3. Shared/Joint account (mark ownership_scope='shared' via DB if manual endpoint doesn't expose it yet)
    r_joint = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "chase",
            "name": "Joint Checking",
            "mask_last4": "2222",
            "account_class": "bank",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 500_000,
        },
    )
    assert r_joint.status_code == 201
    joint_id = r_joint.json()["id"]
    from app.db.models import Account  # type: ignore[import-not-found]
    with client.app.state.vault_runtime.session_factory() as db:
        acc = db.get(Account, joint_id)
        assert acc is not None
        acc.ownership_scope = "shared"
        db.commit()

    # Household includes all 3 ($8,000.00), Mine excludes Joint ($3,000.00), Partner excludes all ($0.00)
    nw_hh = client.get("/api/v1/net-worth/summary?scope=household").json()
    nw_mine = client.get("/api/v1/net-worth/summary?scope=mine").json()
    nw_partner = client.get("/api/v1/net-worth/summary?scope=partner").json()
    assert nw_hh["net_worth_minor"] == 800_000
    assert nw_mine["net_worth_minor"] == 300_000
    assert nw_partner["net_worth_minor"] == 0


def test_v02_quotes_refresh_and_unrealized_gain_loss_fields(tmp_path: Path) -> None:
    """Verify /api/v1/quotes/refresh and portfolio unrealized_gain_minor / unrealized_gain_bps wire fields."""
    client, csrf = _init_v02_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    acct = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "vanguard",
            "name": "Vanguard Brokerage",
            "mask_last4": "0001",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 2_158_485,
        },
    ).json()

    snap = client.post(
        f"/api/v1/accounts/{acct['id']}/snapshots",
        headers=headers,
        json={
            "snapshot_date": "2026-01-31",
            "balance_minor": 2_158_485,
            "holdings": [
                {
                    "symbol": "VFIAX",
                    "name": "Vanguard 500 Index",
                    "asset_class": "equity",
                    "quantity_decimal": "42.1250",
                    "unit_price_decimal": "512.40",
                    "cost_basis_minor": 1_900_000,
                }
            ],
        },
    )
    assert snap.status_code == 201

    ref = client.post("/api/v1/quotes/refresh", headers=headers)
    assert ref.status_code == 200, ref.text
    ref_data = ref.json()
    assert "updated_count" in ref_data
    assert "stale_count" in ref_data
    assert "as_of" in ref_data

    summary = client.get("/api/v1/portfolio/summary?scope=household").json()
    assert isinstance(summary["unrealized_gain_minor"], int)
    assert isinstance(summary["unrealized_gain_bps"], int)
    assert "has_stale_quotes" in summary

    holdings = client.get("/api/v1/portfolio/holdings?scope=household").json()["holdings"]
    assert len(holdings) == 1
    h = holdings[0]
    assert h["account_class"] == "investment"
    assert isinstance(h["unrealized_gain_minor"], int)
    assert isinstance(h["unrealized_gain_bps"], int)
    assert "price_is_stale" in h
    assert "quote_source" in h


def test_v02_local_session_connection_lifecycle(tmp_path: Path) -> None:
    """Verify Tier A local_session connect, catalog allowed_domains, ephemeral wipe, sync, and clean disconnect."""
    client, csrf = _init_v02_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    catalog = client.get("/api/v1/connectors/catalog").json()
    insts = catalog.get("institutions", catalog)
    assert len(insts) >= 8
    for inst in insts:
        assert "allowed_domains" in inst
        if "local_session" in inst.get("tier_a_modes", []):
            assert len(inst["allowed_domains"]) >= 1
        assert all("://" not in d and "/" not in d for d in inst["allowed_domains"])

    captured_ephemeral_dirs: list[Path] = []

    class FakeTransport:
        def run_local_session_login(self, institution_id: str, allowed_domains: list[str], ephemeral_dir: Path) -> dict:
            assert institution_id == "stanford_fcu"
            assert "sfcu.org" in allowed_domains
            (ephemeral_dir / "Cookies").write_text("plaintext-cookie-canary")
            captured_ephemeral_dirs.append(ephemeral_dir)
            return {"cookies": {"sfcu_synth": "ok"}}

        def fetch_local_session_data(self, institution_id: str, allowed_domains: list[str], cookies: dict) -> dict:
            return {
                "accounts": [
                    {
                        "id": "sfcu-chk-01",
                        "name": "Stanford FCU Checking",
                        "balance": "12624.57",
                        "account_class": "depository",
                        "account_subtype": "checking",
                        "is_liability": False,
                        "transactions": [
                            {
                                "id": "tx-001",
                                "posted": 1768435200,
                                "amount": "4250.00",
                                "description": "ACME PAYROLL",
                            }
                        ],
                    }
                ],
            }

    client.app.state.connector_transport = FakeTransport()

    conn_res = client.post(
        "/api/v1/connections",
        headers=headers,
        json={"institution_id": "stanford_fcu", "connector_type": "local_session"},
    )
    assert conn_res.status_code == 201, conn_res.text
    conn = conn_res.json()["connection"]
    assert conn["institution_id"] == "stanford_fcu"
    assert conn["connector_type"] == "local_session"
    assert len(captured_ephemeral_dirs) == 1
    assert not captured_ephemeral_dirs[0].exists(), "SEC-15: ephemeral browser dir MUST be wiped immediately!"

    # Sync twice -> idempotent
    s1 = client.post(f"/api/v1/connections/{conn['id']}/sync", headers=headers)
    assert s1.status_code == 200, s1.text
    assert s1.json()["accounts_updated"] == 1
    assert s1.json()["txns_added"] == 1

    s2 = client.post(f"/api/v1/connections/{conn['id']}/sync", headers=headers)
    assert s2.status_code == 200, s2.text
    assert s2.json()["txns_added"] == 0

    listed = client.get("/api/v1/connections").json()["connections"]
    assert any(c["id"] == conn["id"] for c in listed)

    del_res = client.delete(f"/api/v1/connections/{conn['id']}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True
