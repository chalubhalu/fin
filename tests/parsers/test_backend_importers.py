"""Independent QA tests for 8-institution CSV/OFX importers, idempotency, undo, and transfer netting."""

from __future__ import annotations

from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PARSERS_DIR = REPO_ROOT / "tests" / "fixtures" / "parsers"


def _init_client(tmp_path: Path) -> tuple[TestClient, str]:
    if not (BACKEND_DIR / "app" / "main.py").is_file():
        pytest.skip("backend/app/main.py not yet implemented")
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_imports", deployment_mode="local"))
    client = TestClient(app, base_url="http://127.0.0.1:8420")
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "QA Import Household",
            "display_name": "Alice",
            "email": "alice@example.com",
            "passphrase": "qa-correct-horse-battery-staple",
        },
    )
    assert res.status_code == 201
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, csrf


@pytest.mark.parametrize(
    ("institution_id", "preset_id", "fixture_name", "expected_min_rows"),
    [
        ("stanford_fcu", "ofx_qfx", "stanford_fcu.ofx", 3),
        ("stanford_fcu", "stanford_fcu", "stanford_fcu.csv", 3),
        ("robinhood_banking", "robinhood_banking", "robinhood_banking.csv", 3),
        ("robinhood_brokerage", "robinhood_brokerage", "robinhood_brokerage.csv", 3),
        ("schwab", "schwab", "schwab.csv", 3),
        ("vanguard", "vanguard", "vanguard_dual.csv", 2),
        ("my529", "my529", "my529.csv", 2),
        ("healthequity", "healthequity", "healthequity.csv", 4),
        ("chase", "chase", "chase_checking.csv", 3),
        ("chase", "chase", "chase_credit.csv", 4),
    ],
)
def test_eight_institution_golden_import_idempotency_and_undo(
    tmp_path: Path,
    institution_id: str,
    preset_id: str,
    fixture_name: str,
    expected_min_rows: int,
) -> None:
    client, csrf = _init_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    acct_res = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": institution_id,
            "name": f"QA {institution_id}",
            "mask_last4": "0001",
            "account_class": "bank",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 0,
        },
    )
    assert acct_res.status_code == 201, acct_res.text
    account_id = acct_res.json()["id"]

    payload = (PARSERS_DIR / fixture_name).read_bytes()

    # 1. Preview
    prev1 = client.post(
        "/api/v1/imports/preview",
        headers=headers,
        data={"account_id": account_id, "preset_id": preset_id},
        files={"file": (fixture_name, payload, "application/octet-stream")},
    )
    assert prev1.status_code == 200, prev1.text
    p1 = prev1.json()
    assert p1["new_count"] >= expected_min_rows, f"{fixture_name}: {p1}"

    # 2. Commit
    commit1 = client.post(
        "/api/v1/imports/commit",
        headers=headers,
        json={"preview_token": p1["preview_token"]},
    )
    assert commit1.status_code == 201, commit1.text
    c1 = commit1.json()
    assert c1["inserted_count"] == p1["new_count"]

    # 3. Re-import exact same file -> 0 new, all skipped as duplicates (idempotency)
    prev2 = client.post(
        "/api/v1/imports/preview",
        headers=headers,
        data={"account_id": account_id, "preset_id": preset_id},
        files={"file": (fixture_name, payload, "application/octet-stream")},
    )
    assert prev2.status_code == 200, prev2.text
    p2 = prev2.json()
    assert p2["new_count"] == 0, f"Expected 0 new rows on replay for {fixture_name}, got {p2}"
    assert p2["duplicate_count"] == p1["new_count"]

    # 4. Undo batch cleanly reverts inserted rows
    undo = client.delete(f"/api/v1/imports/batches/{c1['batch_id']}", headers=headers)
    assert undo.status_code == 200, undo.text
    assert undo.json()["reverted_count"] == c1["inserted_count"]


def test_cross_institution_transfer_matching_nets_cashflow(tmp_path: Path) -> None:
    client, csrf = _init_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    chk = client.post(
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
    ).json()["id"]

    cc = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "chase",
            "name": "Chase Credit Card",
            "mask_last4": "8888",
            "account_class": "credit",
            "account_subtype": "credit_card",
            "is_liability": True,
            "current_balance_minor": 150_000,
        },
    ).json()["id"]

    for acct_id, preset, fname in [
        (chk, "ofx_qfx", "stanford_fcu.ofx"),
        (cc, "chase", "chase_credit.csv"),
    ]:
        prev = client.post(
            "/api/v1/imports/preview",
            headers=headers,
            data={"account_id": acct_id, "preset_id": preset},
            files={"file": (fname, (PARSERS_DIR / fname).read_bytes(), "application/octet-stream")},
        ).json()
        client.post("/api/v1/imports/commit", headers=headers, json={"preview_token": prev["preview_token"]})

    match_res = client.post("/api/v1/transactions/match-transfers", headers=headers)
    assert match_res.status_code == 200, match_res.text
    assert match_res.json()["matched_pairs"] >= 1

    # Cashflow for 2026-01: Income = $4,250.00 (425000), Expenses = $125.43 + $142.87 + $85.00 - $25.00 = $328.30 (32830)
    # The $1,500.00 credit card autopay MUST NOT inflate income or expenses!
    cf = client.get("/api/v1/cashflow/summary?scope=household&month=2026-01").json()
    assert cf["income_minor"] == 425_000
    assert cf["expense_minor"] == 32_830
    assert cf["net_cashflow_minor"] == 425_000 - 32_830
