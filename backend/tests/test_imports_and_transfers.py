"""Tests for CSV/OFX imports, idempotency, formula/XXE protection, undo batch, and transfer matching."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import init_and_get_csrf


def test_csv_import_idempotency_formula_sanitization_and_undo(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "stanford_fcu",
            "name": "Stanford FCU Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 500000,
            "visibility": "household",
        },
    ).json()

    csv_bytes = (
        b"Date,Description,Amount\n"
        b"2026-01-10,Coffee Shop,-5.50\n"
        b"2026-01-10,Coffee Shop,-5.50\n"
        b"2026-01-11,=CMD|' /C calc'!A0,-10.00\n"
        b"2026-01-15,Payroll Deposit,3500.00\n"
    )

    prev = client.post(
        "/api/v1/imports/preview",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("sfcu.csv", csv_bytes, "text/csv")},
        data={"account_id": acc["id"], "preset_id": "stanford_fcu"},
    )
    assert prev.status_code == 200, prev.text
    p_data = prev.json()
    assert p_data["new_count"] == 4
    assert p_data["duplicate_count"] == 0
    # Formula injection neutralized
    assert p_data["sample_rows"][2]["description_raw"].startswith("'=")

    commit = client.post(
        "/api/v1/imports/commit",
        headers={"X-CSRF-Token": csrf},
        json={"preview_token": p_data["preview_token"]},
    )
    assert commit.status_code == 201
    batch_id = commit.json()["batch_id"]
    assert commit.json()["inserted_count"] == 4

    # Re-uploading identical CSV must detect all 4 as duplicates (including both same-day coffees!)
    prev2 = client.post(
        "/api/v1/imports/preview",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("sfcu.csv", csv_bytes, "text/csv")},
        data={"account_id": acc["id"], "preset_id": "stanford_fcu"},
    )
    assert prev2.json()["new_count"] == 0
    assert prev2.json()["duplicate_count"] == 4

    # Undo batch reverts all 4 transactions
    undo = client.delete(f"/api/v1/imports/batches/{batch_id}", headers={"X-CSRF-Token": csrf})
    assert undo.status_code == 200
    assert undo.json()["reverted_count"] == 4


def test_ofx_xxe_rejected_and_valid_ofx_with_transfer_matching(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    checking = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "stanford_fcu",
            "name": "Stanford FCU Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 500000,
            "visibility": "household",
        },
    ).json()
    card = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Chase Sapphire",
            "account_class": "credit",
            "account_subtype": "credit_card",
            "is_liability": True,
            "current_balance_minor": 0,
            "visibility": "household",
        },
    ).json()

    xxe_ofx = b"""<?xml version="1.0"?>
<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST><STMTTRN><DTPOSTED>20260110</DTPOSTED><TRNAMT>-10.00</TRNAMT><NAME>&xxe;</NAME></STMTTRN></BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""

    xxe_res = client.post(
        "/api/v1/imports/preview",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("evil.ofx", xxe_ofx, "application/octet-stream")},
        data={"account_id": checking["id"], "preset_id": "ofx_qfx"},
    )
    assert xxe_res.status_code == 422
    assert xxe_res.json()["error"]["code"] == "PARSE_ERROR"

    # Import checking outflow (-$2,500.00) and Chase card payment (+$2,500.00) + $5000 salary + $100 groceries
    checking_csv = b"Date,Description,Amount\n2026-01-05,Payroll,5000.00\n2026-01-12,Chase Card Payment,-2500.00\n"
    card_csv = b"Date,Description,Amount\n2026-01-13,Payment Thank You,2500.00\n2026-01-14,Whole Foods,-100.00\n"

    p1 = client.post(
        "/api/v1/imports/preview",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("chk.csv", checking_csv, "text/csv")},
        data={"account_id": checking["id"], "preset_id": "stanford_fcu"},
    ).json()
    client.post("/api/v1/imports/commit", headers={"X-CSRF-Token": csrf}, json={"preview_token": p1["preview_token"]})

    p2 = client.post(
        "/api/v1/imports/preview",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("cc.csv", card_csv, "text/csv")},
        data={"account_id": card["id"], "preset_id": "chase"},
    ).json()
    client.post("/api/v1/imports/commit", headers={"X-CSRF-Token": csrf}, json={"preview_token": p2["preview_token"]})

    match_res = client.post("/api/v1/transactions/match-transfers", headers={"X-CSRF-Token": csrf})
    assert match_res.status_code == 200
    assert match_res.json()["matched_pairs"] == 1

    # Cashflow summary must exclude the $2,500 internal transfer!
    cf = client.get("/api/v1/cashflow/summary?scope=household&month=2026-01").json()
    assert cf["income_minor"] == 500000
    assert cf["expense_minor"] == 10000
    assert cf["net_cashflow_minor"] == 490000
