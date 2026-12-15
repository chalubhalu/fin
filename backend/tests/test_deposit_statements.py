"""Synthetic golden statements only. No account data or network access."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.services.import_service import _parse_csv_bytes, _parse_ofx_bytes
from app.services.ingestion.extractors import infer_account_from_document
from app.services.statement_scanner import scan_statement_bytes
from tests.conftest import init_and_get_csrf

SOFI = (
    "\ufeffDate,Description,Type,Amount,Current balance,Status,Transaction ID\r\n"
    '01/05/2026,"Demo, transfer out",Debit,"$1,234.56",9999.99,Posted,demo-out\r\n'
    "01/06/2026,Demo interest,Credit,0.125,9999.99,Posted,demo-interest\r\n"
    "01/07/2026,Demo withdrawal,Withdrawal,-2.015,9999.99,Posted,demo-debit\r\n"
).encode()
MARCUS = (
    b"Marcus by Goldman Sachs - High-Yield Savings\n"
    b"Transaction Date,Date Posted,Transaction Details,Withdrawals,Deposits,Reference Number\n"
    b"2026-01-05,2026-01-06,Demo transfer in,,1234.56,demo-in\n"
    b"2026-01-06,2026-01-07,Demo transfer out,(0.03),,demo-out-small\n"
)

# A signed XFER with a date suffix, a stable FITID and only a memo for display.
OFX = """<OFX><SIGNONMSGSRSV1><SONRS><FI><ORG>{org}</ORG></FI></SONRS></SIGNONMSGSRSV1>
<BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKACCTFROM><ACCTTYPE>{kind}</ACCTTYPE></BANKACCTFROM>
<BANKTRANLIST><STMTTRN><TRNTYPE>XFER</TRNTYPE><DTPOSTED>20260106120000[-5:EST]</DTPOSTED>
<TRNAMT>{amount}</TRNAMT><FITID>demo-in</FITID><NAME> </NAME><MEMO>Demo transfer in</MEMO>
</STMTTRN></BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""


@pytest.mark.parametrize(
    ("bank", "data", "expected"),
    [
        ("sofi", SOFI, [(5, "Demo, transfer out", -123456), (6, "Demo interest", 12), (7, "Demo withdrawal", -202)]),
        ("marcus", MARCUS, [(6, "Demo transfer in", 123456), (7, "Demo transfer out", -3)]),
    ],
)
def test_deposit_csv(bank, data, expected):
    for preset in (bank, "generic_csv"):
        rows, warnings = _parse_csv_bytes(data, "demo", preset, None)
        assert not warnings
        assert [(r.posted_date, r.description_raw, r.amount_minor) for r in rows] == [
            (date(2026, 1, day), description, cents) for day, description, cents in expected
        ]
    preview = scan_statement_bytes(None, "demo.csv", data)
    assert preview["detected_institution"] == bank
    assert [tx["amount_minor"] for tx in preview["transactions"]] == [item[2] for item in expected]


@pytest.mark.parametrize(
    ("org", "kind", "bank", "amount", "cents"),
    [
        ("SoFi Bank", "CHECKING", "sofi", "-0.035", -4),
        ("SoFi Bank", "SAVINGS", "sofi", "0.025", 2),
        ("Marcus by Goldman Sachs", "SAVINGS", "marcus", "1234.56", 123456),
    ],
)
def test_deposit_ofx(org, kind, bank, amount, cents):
    text = OFX.format(org=org, kind=kind, amount=amount)
    rows, warnings = _parse_ofx_bytes(text.encode(), "demo")
    assert not warnings
    assert len(rows) == 1
    row = rows[0]
    assert (row.posted_date, row.amount_minor, row.external_tx_id) == (date(2026, 1, 6), cents, "demo-in")
    assert row.description_raw == "Demo transfer in"
    assert scan_statement_bytes(None, "demo.ofx", text.encode())["detected_institution"] == bank
    account = infer_account_from_document("demo.ofx", text, "bank_credit_statements")
    assert (account["institution_id"], account["account_type"]) == (bank, kind.lower())


def test_generic_csv_keeps_signed_amount_and_merchant_text():
    data = b"Date,Description,Type,Amount\n01/05/2026,Transfer to Marcus,Debit,3.54\n"
    preview = scan_statement_bytes(None, "demo.csv", data)
    assert preview["detected_institution"] is None
    assert preview["transactions"][0]["amount_minor"] == 354


def test_split_amounts_and_reference_numbers():
    data = (
        b"Date Posted,Transaction Details,Withdrawals,Deposits,Reference Number\n"
        b"01/07/2026,Demo,0.00,10.05,synthetic-a\n"
        b"01/08/2026,Ambiguous,2.50,3.00,synthetic-b\n"
        b"01/09/2026,Empty,,,synthetic-c\n"
    )
    rows, warnings = _parse_csv_bytes(data, "demo", "marcus", None)
    assert [(r.amount_minor, r.external_tx_id) for r in rows] == [(1005, "synthetic-a")]
    assert len(warnings) == 2
    assert "ambiguous" in warnings[0] and "missing" in warnings[1]


def test_sofi_account_type_ignores_transfer_destination():
    text = "Date,Description,Amount\n01/07/2026,Transfer to Savings,-1.00"
    account = infer_account_from_document("sofi-checking.csv", text, "bank_credit_statements")
    assert account["account_type"] == "checking"


def test_transfer_pair_and_repeat_import(client: TestClient):
    headers = {"X-CSRF-Token": init_and_get_csrf(client)}

    def account(bank, kind):
        response = client.post(
            "/api/v1/accounts/manual",
            headers=headers,
            json={
                "institution_id": bank,
                "name": f"Demo {kind}",
                "account_class": "depository",
                "account_subtype": kind,
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        )
        assert response.is_success, response.text
        return response.json()["id"]

    def preview(account_id, preset, data):
        filename = "demo.ofx" if preset == "ofx_qfx" else "demo.csv"
        response = client.post(
            "/api/v1/imports/preview",
            headers=headers,
            files={"file": (filename, data)},
            data={"account_id": account_id, "preset_id": preset},
        )
        assert response.is_success, response.text
        return response.json()

    checking, savings = account("sofi", "checking"), account("marcus", "savings")
    repeated = SOFI + SOFI.splitlines(keepends=True)[1]
    same_file = preview(checking, "sofi", repeated)
    assert (same_file["new_count"], same_file["duplicate_count"]) == (3, 1)
    distinct = SOFI + SOFI.splitlines(keepends=True)[1].replace(b"demo-out", b"demo-other")
    assert preview(checking, "sofi", distinct)["new_count"] == 4

    for account_id, preset, data, count in [(checking, "sofi", SOFI, 3), (savings, "marcus", MARCUS, 2)]:
        first = preview(account_id, preset, data)
        assert first["new_count"] == count
        response = client.post("/api/v1/imports/commit", headers=headers, json={"preview_token": first["preview_token"]})
        assert response.json()["inserted_count"] == count
        repeat = preview(account_id, preset, data)
        assert (repeat["new_count"], repeat["duplicate_count"]) == (0, count)

    # The same incoming leg in another format must not become a second deposit.
    ofx = OFX.format(org="Marcus", kind="SAVINGS", amount="1234.56").replace("Demo transfer in", "Demo OFX memo").encode()
    repeat = preview(savings, "ofx_qfx", ofx)
    assert (repeat["new_count"], repeat["duplicate_count"]) == (0, 1)
    assert preview(checking, "ofx_qfx", ofx)["new_count"] == 1
    for expected in (1, 0):
        match = client.post("/api/v1/transactions/match-transfers", headers=headers)
        assert match.json()["matched_pairs"] == expected
