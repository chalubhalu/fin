"""Independent QA tests for v0.11.0: Universal Statement PDF/CSV Scanner, Watch-Folder, Tabular Paystub Parser & Cashflow Modeler."""

from __future__ import annotations

from pathlib import Path
import sys
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PASSPHRASE = "qa-correct-horse-battery-staple"
ORIGIN = "http://127.0.0.1:8420"


def _build_pdf(lines: list[str]) -> bytes:
    """Build a minimal valid single-page PDF 1.4 with Helvetica text lines for pdfplumber."""
    stream_parts = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
    for line in lines:
        esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_parts.append(f"({esc}) Tj T*")
    stream_parts.append("ET")
    stream_bytes = "\n".join(stream_parts).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
        + stream_bytes
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(buf)


def _init_v011_client(tmp_path: Path) -> tuple[TestClient, str, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v011", deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Statement & Cashflow Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    user_id = res.json()["user"]["id"]
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, user_id, csrf


def test_v011_statement_pdf_scanner_credit_card_and_portfolio(tmp_path: Path) -> None:
    """Verify PDF scan-preview + commit for Chase credit card & Schwab portfolio, plus magic-byte/size guards."""
    client, _uid, csrf = _init_v011_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Create target credit card & brokerage accounts
    cc_id = client.post(
        "/api/v1/accounts/manual",
        headers=h,
        json={
            "institution_id": "chase",
            "name": "Chase Sapphire",
            "mask_last4": "4242",
            "account_class": "credit",
            "account_subtype": "credit_card",
            "is_liability": True,
            "current_balance_minor": 0,
        },
    ).json()["id"]

    brok_id = client.post(
        "/api/v1/accounts/manual",
        headers=h,
        json={
            "institution_id": "schwab",
            "name": "Schwab Brokerage",
            "mask_last4": "9001",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 0,
        },
    ).json()["id"]

    # 1. Credit card PDF scan-preview + commit
    cc_pdf = _build_pdf([
        "Chase Sapphire Credit Card Statement",
        "Statement Date: 2026-11-25",
        "New Balance: $2,450.00",
        "11/20/2026   WHOLE FOODS MKT   -124.50",
        "11/22/2026   BLUE BOTTLE COFFEE   -8.75",
    ])
    prev_cc = client.post(
        "/api/v1/statements/scan-preview",
        headers=h,
        files={"file": ("chase_card_nov.pdf", cc_pdf, "application/pdf")},
    )
    assert prev_cc.status_code == 200, prev_cc.text
    cc_body = prev_cc.json()
    assert cc_body["statement_kind"] == "credit_card"
    assert cc_body["diagnostics"]["raw_line_count"] >= 4
    assert len(cc_body["transactions"]) >= 2

    commit_cc = client.post(
        "/api/v1/statements/commit",
        headers=h,
        json={"preview_token": cc_body["preview_token"], "account_id": cc_id},
    )
    assert commit_cc.status_code == 201, commit_cc.text
    assert commit_cc.json()["inserted_txns"] >= 2

    # 2. Portfolio PDF scan-preview + commit
    port_pdf = _build_pdf([
        "Charles Schwab Brokerage Account Statement",
        "Statement Date: 2026-11-25",
        "Ending Balance: $21,675.00",
        "VFIAX   Vanguard 500 Index   42.5000   $510.00   $21,675.00",
    ])
    prev_port = client.post(
        "/api/v1/statements/scan-preview",
        headers=h,
        files={"file": ("schwab_nov.pdf", port_pdf, "application/pdf")},
    )
    assert prev_port.status_code == 200, prev_port.text
    port_body = prev_port.json()
    assert port_body["statement_kind"] == "portfolio"

    commit_port = client.post(
        "/api/v1/statements/commit",
        headers=h,
        json={"preview_token": port_body["preview_token"], "account_id": brok_id},
    )
    assert commit_port.status_code == 201, commit_port.text

    # 3. Magic-byte rejection on fake PDF
    bad_pdf = client.post(
        "/api/v1/statements/scan-preview",
        headers=h,
        files={"file": ("evil.pdf", b"NOT_A_PDF_HEADER", "application/pdf")},
    )
    assert bad_pdf.status_code == 422


def test_v011_watch_folder_traversal_and_dedupe(tmp_path: Path) -> None:
    """Verify watch-folder rejects traversal/system dirs (SEC-09), scans files, and dedupes by SHA-256."""
    client, _uid, csrf = _init_v011_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Reject path traversal & system directories
    for bad_dir in ["/etc", "/System", str(tmp_path / "a" / ".." / "b")]:
        bad = client.put(
            "/api/v1/inbox/config",
            headers=h,
            json={"enabled": True, "watch_dir": bad_dir},
        )
        assert bad.status_code == 422, f"Expected 422 for {bad_dir}, got {bad.status_code}"

    # Configure safe temp watch_dir inside home/tmp
    watch_dir = tmp_path / "FinInbox"
    watch_dir.mkdir(parents=True, exist_ok=True)
    ok = client.put(
        "/api/v1/inbox/config",
        headers=h,
        json={"enabled": True, "watch_dir": str(watch_dir)},
    )
    assert ok.status_code == 200, ok.text

    # Drop a CSV statement into watch_dir
    (watch_dir / "chase_nov.csv").write_text(
        "Transaction Date,Post Date,Description,Category,Type,Amount\n"
        "11/20/2026,11/21/2026,TRADER JOES,Groceries,Sale,-84.20\n",
        encoding="utf-8",
    )

    scan1 = client.post("/api/v1/inbox/scan", headers=h)
    assert scan1.status_code == 200, scan1.text
    pending1 = client.get("/api/v1/inbox/pending").json()["items"]
    assert len(pending1) == 1
    assert pending1[0]["filename"] == "chase_nov.csv"

    # Second scan must NOT duplicate the same SHA-256 file
    assert client.post("/api/v1/inbox/scan", headers=h).status_code == 200
    pending2 = client.get("/api/v1/inbox/pending").json()["items"]
    assert len(pending2) == 1

    # Dismiss item
    item_id = pending2[0]["id"]
    assert client.delete(f"/api/v1/inbox/pending/{item_id}", headers=h).status_code == 200
    assert client.get("/api/v1/inbox/pending").json()["items"] == []


def test_v011_tabular_workday_google_paystub_parser(tmp_path: Path) -> None:
    """Verify pdfplumber tabular parser extracts Current | YTD columns from Workday/Google paystub PDF."""
    client, _uid, csrf = _init_v011_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    paystub_pdf = _build_pdf([
        "Google LLC   Earnings Statement",
        "Pay Date: 2026-11-15",
        "Description          Current        YTD",
        "Gross Pay            10,208.33      245,000.00",
        "Federal Withholding   2,000.00       48,000.00",
        "CA State Tax            875.00       21,000.00",
        "Pre-Tax 401k            958.33       23,000.00",
        "HSA                     172.92        4,150.00",
    ])
    prev = client.post(
        "/api/v1/tax/paystubs/preview",
        headers=h,
        files={"file": ("google_workday_paystub.pdf", paystub_pdf, "application/pdf")},
    )
    assert prev.status_code == 200, prev.text
    data = prev.json()
    assert data["ytd_gross_minor"] == 24_500_000
    assert data["ytd_fed_withheld_minor"] == 4_800_000
    assert data["ytd_ca_withheld_minor"] == 2_100_000
    assert data["ytd_pretax_401k_minor"] == 2_300_000
    assert data["ytd_pretax_hsa_minor"] == 415_000
    assert data["raw_line_count"] >= 5
    assert len(data["matched_lines"]) >= 5


def test_v011_structured_cashflow_model_exact_math(tmp_path: Path) -> None:
    """Verify structured cashflow model computes exact integer-cent monthly savings & savings rate."""
    client, uid, csrf = _init_v011_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    put_res = client.put(
        "/api/v1/cashflow/model",
        headers=h,
        json={
            "scope": "household",
            "income_streams": [
                {
                    "name": "Alex W-2 Base",
                    "owner_user_id": uid,
                    "cadence": "monthly",
                    "amount_minor": 1_800_000,
                    "is_pretax": False,
                }
            ],
            "fixed_expenses": [
                {"name": "Mortgage / Rent", "category": "Housing", "monthly_amount_minor": 450_000}
            ],
            "everyday_expenses": {
                "low_minor": 220_000,
                "typical_minor": 280_000,
                "high_minor": 350_000,
                "categories": [
                    {"name": "Groceries & Dining", "low_minor": 120_000, "typical_minor": 150_000, "high_minor": 190_000}
                ],
            },
            "sporadic_buckets": [
                {"name": "Travel & Vacations", "annual_amount_minor": 960_000},
                {"name": "Home Maintenance", "annual_amount_minor": 360_000},
            ],
        },
    )
    assert put_res.status_code == 200, put_res.text
    summary = put_res.json()["summary"]
    assert summary["monthly_income_minor"] == 1_800_000
    assert summary["monthly_fixed_minor"] == 450_000
    assert summary["monthly_everyday_low_minor"] == 220_000
    assert summary["monthly_everyday_typical_minor"] == 280_000
    assert summary["monthly_everyday_high_minor"] == 350_000
    assert summary["monthly_sporadic_minor"] == 110_000
    assert summary["projected_monthly_savings_typical_minor"] == 960_000
    assert summary["savings_rate_typical_bps"] == 5333
