"""Independent API-level financial math, precision, and scope reconciliation tests."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _make_client(tmp_path: Path) -> tuple[TestClient, str]:
    if not (BACKEND_DIR / "app" / "main.py").is_file():
        pytest.skip("backend/app/main.py not yet implemented")
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_vault", deployment_mode="local"))
    client = TestClient(app, base_url="http://127.0.0.1:8420")
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "QA Household",
            "display_name": "Alice",
            "email": "alice@example.com",
            "passphrase": "qa-correct-horse-battery-staple",
        },
    )
    assert res.status_code == 201, res.text
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, csrf


def test_net_worth_and_portfolio_exact_math(tmp_path: Path) -> None:
    client, csrf = _make_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    # 1. Create Checking Asset ($12,624.57) - defaults to 'household' (ADR-003 v2)
    r_chk = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "stanford_fcu",
            "name": "Stanford FCU Checking",
            "mask_last4": "4321",
            "account_class": "bank",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 1_262_457,
        },
    )
    assert r_chk.status_code == 201, r_chk.text
    assert r_chk.json()["visibility"] == "household"  # ADR-003 v2 default

    # 2. Create Credit Card Liability ($1,500.00)
    r_cc = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "chase",
            "name": "Chase Sapphire",
            "mask_last4": "8888",
            "account_class": "credit",
            "account_subtype": "credit_card",
            "is_liability": True,
            "current_balance_minor": 150_000,
        },
    )
    assert r_cc.status_code == 201, r_cc.text

    # 3. Create Brokerage Account ($22,835.35) + Holdings Snapshot
    r_brok = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "vanguard",
            "name": "Vanguard Brokerage",
            "mask_last4": "0001",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 2_283_535,
            "visibility": "household",
        },
    )
    assert r_brok.status_code == 201, r_brok.text
    brok_id = r_brok.json()["id"]

    r_snap = client.post(
        f"/api/v1/accounts/{brok_id}/snapshots",
        headers=headers,
        json={
            "snapshot_date": "2026-01-31",
            "balance_minor": 2_283_535,
            "holdings": [
                {
                    "symbol": "VMFXX",
                    "name": "Vanguard Federal Money Market Fund",
                    "asset_class": "cash",
                    "quantity_decimal": "1250.50",
                    "unit_price_decimal": "1.00",
                    "cost_basis_minor": 125_050,
                },
                {
                    "symbol": "VFIAX",
                    "name": "Vanguard 500 Index Fund Admiral",
                    "asset_class": "equity",
                    "quantity_decimal": "42.1250",
                    "unit_price_decimal": "512.40",
                    "cost_basis_minor": 1_900_000,
                },
            ],
        },
    )
    assert r_snap.status_code == 201, r_snap.text

    # Verify Net Worth Identity: Assets = 1262457 + 2283535 = 3545992; Liab = 150000; NW = 3395992
    nw = client.get("/api/v1/net-worth/summary?scope=household").json()
    assert isinstance(nw["assets_minor"], int)
    assert isinstance(nw["liabilities_minor"], int)
    assert isinstance(nw["net_worth_minor"], int)
    assert nw["assets_minor"] == 3_545_992
    assert nw["liabilities_minor"] == 150_000
    assert nw["net_worth_minor"] == nw["assets_minor"] - nw["liabilities_minor"]

    # Verify Portfolio Market Value == Sum(Holdings) using ROUND_HALF_EVEN
    port = client.get("/api/v1/portfolio/summary?scope=household").json()
    holdings = client.get("/api/v1/portfolio/holdings?scope=household").json()["holdings"]
    expected_sum = sum(
        int((Decimal(h["quantity_decimal"]) * Decimal(h["unit_price_decimal"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN) * 100)
        for h in holdings
    )
    assert port["total_value_minor"] == expected_sum == 2_283_535
    for h in holdings:
        assert isinstance(h["quantity_decimal"], str)
        assert isinstance(h["unit_price_decimal"], str)
        assert isinstance(h["market_value_minor"], int)
