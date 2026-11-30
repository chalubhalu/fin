"""v0.11.0 tests: Tabular Workday/Google paystub parser, universal statement scanner, watch-folder inbox, and cashflow modeler."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _build_minimal_pdf(lines: list[str]) -> bytes:
    """Build a valid single-page PDF with Helvetica text lines readable by pdfplumber."""
    text_ops = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            text_ops.append(f"({escaped}) Tj")
        else:
            text_ops.append(f"T* ({escaped}) Tj")
    text_ops.append("ET")
    stream_bytes = "\n".join(text_ops).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1") + stream_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


def test_tabular_workday_google_paystub_preview_and_ingest(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "paystub_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Reject non-PDF magic bytes
        bad = c.post(
            "/api/v1/tax/paystubs/preview",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("fake.pdf", b"NOT_A_PDF", "application/pdf")},
        )
        assert bad.status_code == 422

        paystub_pdf = _build_minimal_pdf(
            [
                "Google LLC",
                "Pay Date: 2026-11-15",
                "Description         Current        YTD",
                "Gross Pay           10,208.33      245,000.00",
                "Federal Withholding  2,000.00       48,000.00",
                "CA State Tax           875.00       21,000.00",
                "Pre-Tax 401(k)         958.33       23,000.00",
                "Pre-Tax HSA            172.92        4,150.00",
            ]
        )

        prev = c.post(
            "/api/v1/tax/paystubs/preview",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("google_paystub.pdf", paystub_pdf, "application/pdf")},
        )
        assert prev.status_code == 200
        body = prev.json()
        assert body["employer_name"] == "Google LLC"
        assert body["pay_date"] == "2026-11-15"
        assert body["ytd_gross_minor"] == 24500000
        assert body["ytd_fed_withheld_minor"] == 4800000
        assert body["ytd_ca_withheld_minor"] == 2100000
        assert body["ytd_pretax_401k_minor"] == 2300000
        assert body["ytd_pretax_hsa_minor"] == 415000
        assert body["raw_line_count"] >= 8
        assert len(body["matched_lines"]) >= 5

        ing = c.post(
            "/api/v1/tax/paystubs/ingest",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("google_paystub.pdf", paystub_pdf, "application/pdf")},
        )
        assert ing.status_code == 201
        ing_body = ing.json()
        assert ing_body["paystub"]["ytd_gross_minor"] == 24500000
        assert len(ing_body["matched_lines"]) >= 5


def test_universal_statement_scanner_credit_card_and_portfolio(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "stmt_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        card_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Chase Sapphire",
                "institution_id": "chase",
                "account_class": "credit_card",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 0,
            },
        ).json()

        chase_pdf = _build_minimal_pdf(
            [
                "Chase Sapphire Preferred Credit Card Statement",
                "Statement Date: 2026-11-25",
                "New Balance: $2,450.00",
                "2026-11-20  WHOLE FOODS MKT       124.50",
                "2026-11-21  STARBUCKS STORE 123    15.75",
            ]
        )

        scan1 = c.post(
            "/api/v1/statements/scan-preview",
            headers={"X-CSRF-Token": csrf},
            data={"account_id": card_acc["id"]},
            files={"file": ("chase_nov.pdf", chase_pdf, "application/pdf")},
        )
        assert scan1.status_code == 200
        p1 = scan1.json()
        assert p1["statement_kind"] == "credit_card"
        assert p1["detected_institution"] == "chase"
        assert p1["ending_balance_minor"] == 245000
        assert len(p1["transactions"]) == 2
        assert p1["transactions"][0]["amount_minor"] == -12450
        assert p1["transactions"][0]["suggested_category"] == "Groceries"

        commit1 = c.post(
            "/api/v1/statements/commit",
            headers={"X-CSRF-Token": csrf},
            json={"preview_token": p1["preview_token"], "account_id": card_acc["id"]},
        )
        assert commit1.status_code == 201
        c1 = commit1.json()
        assert c1["inserted_txns"] == 2
        assert c1["ending_balance_minor"] == 245000

        # Portfolio statement PDF
        brok_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Schwab Brokerage",
                "institution_id": "schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 0,
            },
        ).json()

        schwab_pdf = _build_minimal_pdf(
            [
                "Charles Schwab Brokerage Holdings Statement",
                "As of: 2026-11-25",
                "Ending Account Value: $29,675.00",
                "VFIAX  Vanguard 500 Index   42.5000  510.00  21,675.00  18,000.00",
                "SCHD   Schwab US Dividend   100.0000  80.00   8,000.00   7,200.00",
            ]
        )
        scan2 = c.post(
            "/api/v1/statements/scan-preview",
            headers={"X-CSRF-Token": csrf},
            data={"account_id": brok_acc["id"]},
            files={"file": ("schwab_nov.pdf", schwab_pdf, "application/pdf")},
        )
        assert scan2.status_code == 200
        p2 = scan2.json()
        assert p2["statement_kind"] == "portfolio"
        assert p2["detected_institution"] == "schwab"
        assert len(p2["holdings"]) == 2

        commit2 = c.post(
            "/api/v1/statements/commit",
            headers={"X-CSRF-Token": csrf},
            json={"preview_token": p2["preview_token"], "account_id": brok_acc["id"]},
        )
        assert commit2.status_code == 201
        assert commit2.json()["updated_holdings"] == 2


def test_watch_folder_inbox_security_and_scan_flow(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "inbox_vault", deployment_mode="local")
    app = create_app(settings)
    watch_dir = tmp_path / "FinInbox"
    watch_dir.mkdir()
    outside_file = tmp_path / "secret.pdf"
    outside_file.write_bytes(_build_minimal_pdf(["Bank Statement", "2026-11-10 TEST 10.00"]))

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Reject path traversal & system dirs
        for bad_dir in ("../etc", "/etc", "/System", "/usr/bin"):
            r_bad = c.put(
                "/api/v1/inbox/config",
                headers={"X-CSRF-Token": csrf},
                json={"enabled": True, "watch_dir": bad_dir},
            )
            assert r_bad.status_code == 422

        # Configure valid watch_dir
        r_ok = c.put(
            "/api/v1/inbox/config",
            headers={"X-CSRF-Token": csrf},
            json={"enabled": True, "watch_dir": str(watch_dir)},
        )
        assert r_ok.status_code == 200

        # Drop a symlink escaping watch_dir (must be ignored) and a valid statement PDF
        (watch_dir / "escape.pdf").symlink_to(outside_file)
        (watch_dir / "bank_nov.pdf").write_bytes(
            _build_minimal_pdf(["Stanford Federal Credit Union", "Ending Balance: $5,000.00", "2026-11-18 PAYROLL 3500.00"])
        )

        scan = c.post("/api/v1/inbox/scan", headers={"X-CSRF-Token": csrf})
        assert scan.status_code == 200
        assert scan.json()["new_items"] == 1

        # Second scan dedupes by SHA-256
        scan2 = c.post("/api/v1/inbox/scan", headers={"X-CSRF-Token": csrf})
        assert scan2.status_code == 200
        assert scan2.json()["new_items"] == 0

        pending = c.get("/api/v1/inbox/pending").json()["items"]
        assert len(pending) == 1
        assert pending[0]["filename"] == "bank_nov.pdf"
        assert pending[0]["detected_institution"] == "stanford_fcu"

        dismiss = c.delete(f"/api/v1/inbox/pending/{pending[0]['id']}", headers={"X-CSRF-Token": csrf})
        assert dismiss.status_code == 200
        assert c.get("/api/v1/inbox/pending").json()["items"] == []


def test_structured_cashflow_modeler_exact_math(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "cf_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        initial = c.get("/api/v1/cashflow/model?scope=household")
        assert initial.status_code == 200

        updated = c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {"name": "Alex W-2", "cadence": "monthly", "amount_minor": 1200000, "is_pretax": False},
                    {"name": "Sam W-2", "cadence": "annual", "amount_minor": 7200000, "is_pretax": False},
                ],
                "fixed_expenses": [
                    {"name": "Mortgage", "category": "Housing", "monthly_amount_minor": 450000},
                ],
                "everyday_expenses": {
                    "low_minor": 200000,
                    "typical_minor": 250000,
                    "high_minor": 320000,
                    "categories": [
                        {"name": "Groceries & Dining", "low_minor": 120000, "typical_minor": 150000, "high_minor": 190000},
                    ],
                },
                "sporadic_buckets": [
                    {"name": "Travel", "annual_amount_minor": 960000},
                    {"name": "Home Maintenance", "annual_amount_minor": 360000},
                ],
            },
        )
        assert updated.status_code == 200
        s = updated.json()["summary"]
        assert s["monthly_income_minor"] == 1800000
        assert s["monthly_fixed_minor"] == 450000
        assert s["monthly_sporadic_minor"] == 110000
        assert s["projected_monthly_savings_low_minor"] == 920000
        assert s["projected_monthly_savings_typical_minor"] == 990000
        assert s["projected_monthly_savings_high_minor"] == 1040000
        assert s["savings_rate_typical_bps"] == 5500
