"""v0.7 tests: Household demographics, hardened pypdf ingestion, CA MFJ tax estimator, and capital inflows vs growth."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import init_and_get_csrf


def _make_minimal_pdf(text: str) -> bytes:
    """Build a valid minimal single-page %PDF-1.4 document with embedded text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(len(buf))
        buf.extend(o)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.extend(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(buf)


def test_household_demographics_and_ca_mfj_tax_estimator(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    me = client.get("/api/v1/auth/me").json()["user"]

    demo = client.put(
        "/api/v1/household/demographics",
        headers={"X-CSRF-Token": csrf},
        json={
            "partner_ages": [{"user_id": me["id"], "birth_year": 1990}],
            "dependents": [{"name": "Maya", "birth_year": 2022, "relationship": "child"}],
        },
    )
    assert demo.status_code == 200, demo.text
    assert demo.json()["partner_ages"][0]["birth_year"] == 1990
    assert len(demo.json()["dependents"]) == 1

    # Non-PDF bytes rejected with 422 PARSE_ERROR
    bad_pdf = client.post(
        "/api/v1/tax/paystubs/ingest",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("fake.pdf", b"not-a-pdf", "application/pdf")},
        data={"partner_user_id": me["id"], "pay_date": "2026-06-15"},
    )
    assert bad_pdf.status_code == 422

    # Valid synthetic PDF paystub parsed by pypdf
    pdf_bytes = _make_minimal_pdf(
        "Employer: Acme Tech  YTD Gross: $150,000.00  YTD Fed Tax: $22,000.00  YTD CA Tax: $10,500.00  YTD 401(k): $11,500.00  YTD HSA: $2,000.00"
    )
    ok_pdf = client.post(
        "/api/v1/tax/paystubs/ingest",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("paystub.pdf", pdf_bytes, "application/pdf")},
        data={
            "partner_user_id": me["id"],
            "pay_date": "2026-06-30",
            "pay_periods_per_year": "24",
            "periods_elapsed": "12",
        },
    )
    assert ok_pdf.status_code == 201, ok_pdf.text
    stub = ok_pdf.json()["paystub"]
    assert stub["ytd_gross_minor"] == 15_000_000
    assert stub["ytd_fed_withheld_minor"] == 2_200_000
    assert stub["ytd_ca_withheld_minor"] == 1_050_000
    assert stub["ytd_pretax_401k_minor"] == 1_150_000
    assert stub["ytd_pretax_hsa_minor"] == 200_000

    # Update tax profile with 1 dependent + $20k other income
    client.put(
        "/api/v1/tax/profile",
        headers={"X-CSRF-Token": csrf},
        json={
            "tax_year": 2026,
            "filing_status": "mfj",
            "state": "CA",
            "dependents_count": 1,
            "other_income_minor": 2_000_000,
            "itemized_deductions_minor": 0,
            "prior_year_fed_tax_minor": 4_000_000,
            "prior_year_ca_tax_minor": 2_000_000,
            "quarterly_payments_made_minor": 0,
        },
    )

    est = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    assert est["annualized_gross_minor"] == 32_000_000
    assert est["pretax_deductions_minor"] == 2_700_000
    assert est["agi_minor"] == 29_300_000
    assert est["total_liability_minor"] == est["fed_liability_minor"] + est["ca_liability_minor"]
    assert len(est["quarterly_schedule"]) == 4


def test_portfolio_document_ingest_and_growth_inflows(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "schwab",
            "name": "Schwab Taxable",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 13_950_000,
        },
    ).json()

    pdf_bytes = _make_minimal_pdf(
        "Beginning Value: $100,000.00  Net Contributions: $25,000.00  Dividends: $1,800.00  Ending Value: $139,500.00"
    )
    res = client.post(
        "/api/v1/portfolio/documents/ingest",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("schwab_q1.pdf", pdf_bytes, "application/pdf")},
        data={
            "account_id": acc["id"],
            "period_start": "2026-01-01",
            "period_end": "2026-03-31",
        },
    )
    assert res.status_code == 201, res.text
    stmt = res.json()["statement"]
    # organic_growth = 139,500 - 100,000 - 25,000 = 14,500 (1,450,000 minor)
    assert stmt["organic_growth_minor"] == 1_450_000
    assert stmt["growth_bps"] == 1289

    gi = client.get("/api/v1/portfolio/growth-inflows?scope=household").json()
    assert gi["total_net_contributions_minor"] == 2_500_000
    assert gi["total_organic_growth_minor"] == 1_450_000
    assert gi["weighted_growth_bps"] == 1289
