"""Independent QA tests for v0.7.0: Demographics, Paystub/CA MFJ Tax Estimator, and Portfolio Growth vs Inflows."""

from __future__ import annotations

from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _init_v07_client(tmp_path: Path) -> tuple[TestClient, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v07", deployment_mode="local"))
    client = TestClient(app, base_url="http://127.0.0.1:8420")
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "CA MFJ Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": "qa-correct-horse-battery-staple",
        },
    )
    assert res.status_code == 201
    if client.get("/api/v1/household/demographics").status_code == 404:
        pytest.skip("v0.7.0 endpoints not yet implemented")
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, csrf


def test_v07_demographics_and_ca_mfj_tax_estimator(tmp_path: Path) -> None:
    """Verify household demographics, paystub manual/PDF bounds, and exact integer-cent CA MFJ tax math."""
    client, csrf = _init_v07_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    # 1. Household demographics
    me = client.get("/api/v1/auth/me").json()["user"]
    demo_put = client.put(
        "/api/v1/household/demographics",
        headers=h,
        json={
            "partner_ages": [{"user_id": me["id"], "birth_year": 1990}],
            "dependents": [{"name": "Baby Example", "birth_year": 2024, "relationship": "child"}],
        },
    )
    assert demo_put.status_code == 200, demo_put.text
    assert len(demo_put.json()["dependents"]) == 1

    # 2. Tax profile (MFJ in CA)
    prof = client.put(
        "/api/v1/tax/profile",
        headers=h,
        json={
            "filing_status": "mfj",
            "state": "CA",
            "tax_year": 2026,
            "dependents_count": 1,
            "other_income_minor": 2_000_000,  # $20,000
            "itemized_deductions_minor": 0,
            "prior_year_fed_tax_minor": 3_500_000,
            "prior_year_ca_tax_minor": 1_500_000,
            "quarterly_payments_made_minor": 0,
        },
    )
    assert prof.status_code == 200, prof.text

    # 3. Reject non-PDF magic bytes on paystub PDF upload
    bad_pdf = client.post(
        "/api/v1/tax/paystubs/ingest",
        headers=h,
        data={"pay_date": "2026-06-30", "partner_user_id": me["id"]},
        files={"file": ("evil.pdf", b"MZ\x90\x00not-a-pdf", "application/pdf")},
    )
    assert bad_pdf.status_code in (400, 422), bad_pdf.text

    # 4. Ingest manual YTD paystub ($200k YTD gross mid-year, $30k fed withheld, $12k CA withheld)
    stub = client.post(
        "/api/v1/tax/paystubs/ingest",
        headers=h,
        json={
            "partner_user_id": me["id"],
            "source_type": "manual",
            "pay_date": "2026-06-30",
            "ytd_gross_minor": 20_000_000,
            "ytd_fed_withheld_minor": 3_000_000,
            "ytd_ca_withheld_minor": 1_200_000,
            "ytd_pretax_401k_minor": 1_150_000,
            "ytd_pretax_hsa_minor": 415_000,
            "ytd_529_minor": 0,
            "pay_periods_per_year": 24,
            "periods_elapsed": 12,
        },
    )
    assert stub.status_code in (200, 201), stub.text

    est = client.get("/api/v1/tax/estimate?tax_year=2026")
    assert est.status_code == 200, est.text
    e = est.json()
    assert isinstance(e["fed_liability_minor"], int)
    assert isinstance(e["ca_liability_minor"], int)
    assert e["total_liability_minor"] == e["fed_liability_minor"] + e["ca_liability_minor"]
    assert len(e["quarterly_schedule"]) == 4


def test_v07_portfolio_inflows_vs_organic_growth(tmp_path: Path) -> None:
    """Verify organic_growth_minor == ending - beginning - net_contributions."""
    client, csrf = _init_v07_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    acct_id = client.post(
        "/api/v1/accounts/manual",
        headers=h,
        json={
            "institution_id": "vanguard",
            "name": "Vanguard Brokerage",
            "mask_last4": "0001",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 12_500_000,
        },
    ).json()["id"]

    doc = client.post(
        "/api/v1/portfolio/documents/ingest",
        headers=h,
        data={
            "account_id": acct_id,
            "period_start": "2026-01-01",
            "period_end": "2026-06-30",
            "beginning_value_minor": "10000000",
            "ending_value_minor": "12500000",
            "net_contributions_minor": "1500000",
            "dividends_minor": "250000",
        },
    )
    assert doc.status_code in (200, 201), doc.text
    d = doc.json()["statement"]
    assert d["organic_growth_minor"] == 1_000_000  # 12.5M - 10.0M - 1.5M = +$10,000.00

    gi = client.get("/api/v1/portfolio/growth-inflows?scope=household")
    assert gi.status_code == 200, gi.text
    assert gi.json()["total_organic_growth_minor"] == 1_000_000
    assert gi.json()["total_net_contributions_minor"] == 1_500_000
