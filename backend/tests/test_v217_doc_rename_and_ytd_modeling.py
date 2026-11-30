"""v2.17.0 tests: Document rename + paystub title propagation, YTD paystub monthly model breakdown, and cashflow overrides."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _make_client(tmp_path: Path) -> tuple[TestClient, str]:
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    client = TestClient(app)
    csrf = init_and_get_csrf(client, "test-passphrase-123456")
    return client, csrf


def _upload_synthetic_ytd_paystub(client: TestClient, csrf: str, *, title: str = "Synthetic YTD Paystub") -> dict:
    txt_body = "\n".join(
        [
            "Google LLC Earnings Statement",
            "Pay Date: 2026-10-31",
            "Regular Pay: 200,000.00",
            "GOOG Stock Unit: 100,000.00",
            "Gross Pay: 300,000.00",
            "401k PreTax: 23,000.00",
            "401k After-Tax: 12,000.00",
            "401k Employer Match: 11,500.00",
            "HSA Employee: 4,300.00",
            "Federal Income Tax: 60,000.00",
            "CA State Income Tax: 25,000.00",
        ]
    ).encode("utf-8")

    resp = client.post(
        "/api/v1/documents/upload",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": title,
            "category": "paystubs_w2",
            "document_date": "2026-10-31",
            "visibility": "household",
        },
        files={"file": ("synthetic_ytd_2026_10.txt", txt_body, "text/plain")},
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def test_patch_document_rename_propagates_to_paystub_and_ytd_suggestions(tmp_path: Path) -> None:
    client, csrf = _make_client(tmp_path)
    doc = _upload_synthetic_ytd_paystub(client, csrf, title="Initial Paystub Title")
    doc_id = doc["id"]

    patch_resp = client.patch(
        f"/api/v1/documents/{doc_id}",
        headers={"X-CSRF-Token": csrf},
        json={"title": "Renamed Oct 2026 Paystub", "filename": "oct_2026_renamed.txt"},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    updated = patch_resp.json()
    assert updated["title"] == "Renamed Oct 2026 Paystub"
    assert updated["filename"] == "oct_2026_renamed.txt"

    ytd_resp = client.get("/api/v1/cashflow/ytd-model-suggestions?scope=household")
    assert ytd_resp.status_code == 200, ytd_resp.text
    ytd = ytd_resp.json()
    assert len(ytd["sources"]) == 1
    assert ytd["sources"][0]["document_id"] == doc_id
    assert ytd["sources"][0]["title"] == "Renamed Oct 2026 Paystub"
    assert ytd["sources"][0]["source_document_id"] == doc_id
    assert ytd["sources"][0]["source_document_title"] == "Renamed Oct 2026 Paystub"
    for item in ytd["income_items"] + ytd["contribution_items"]:
        assert item["source_document_id"] == doc_id
        assert item["source_document_title"] == "Renamed Oct 2026 Paystub"
        assert item["basis_label"] == "10 mo YTD"
    for item in ytd["income_items"]:
        assert isinstance(item["name"], str) and item["name"]
        assert item["ytd_total_minor"] > 0


def test_ytd_paystub_monthly_breakdown_exact_math_and_citations(tmp_path: Path) -> None:
    client, csrf = _make_client(tmp_path)
    doc = _upload_synthetic_ytd_paystub(client, csrf, title="Google Oct 2026 YTD")
    doc_id = doc["id"]

    resp = client.get("/api/v1/cashflow/ytd-model-suggestions?scope=household")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["scope"] == "household"
    assert len(data["sources"]) == 1
    assert data["sources"][0]["elapsed_months"] == 10

    by_inc = {item["category"]: item for item in data["income_items"]}
    assert by_inc["salary"]["monthly_amount_minor"] == 2_000_000  # $20,000/mo
    assert by_inc["rsu"]["monthly_amount_minor"] == 1_000_000     # $10,000/mo
    assert by_inc["salary"]["source_document_id"] == doc_id
    assert by_inc["salary"]["source_document_title"] == "Google Oct 2026 YTD"

    by_label = {item["label"]: item for item in data["contribution_items"]}
    # Match by substring on label to stay resilient to owner display name prefix
    def _find_contrib(needle: str) -> dict:
        matches = [v for k, v in by_label.items() if needle in k]
        assert len(matches) == 1, f"Expected 1 match for {needle}, got {list(by_label.keys())}"
        return matches[0]

    assert _find_contrib("RSU / GSU")["monthly_amount_minor"] == 1_000_000     # $10,000/mo
    assert _find_contrib("401(k) Pre-Tax")["monthly_amount_minor"] == 230_000  # $2,300/mo
    assert _find_contrib("401(k) After-Tax")["monthly_amount_minor"] == 120_000  # $1,200/mo
    assert _find_contrib("Employer Match")["monthly_amount_minor"] == 115_000  # $1,150/mo
    assert _find_contrib("HSA Employee")["monthly_amount_minor"] == 43_000     # $430/mo
    assert _find_contrib("Employer Match")["source"] == "employer_match"
    assert _find_contrib("Employer Match")["source_document_id"] == doc_id
    assert _find_contrib("Employer Match")["source_document_title"] == "Google Oct 2026 YTD"


def test_cashflow_model_preserves_overrides_and_source_citations(tmp_path: Path) -> None:
    client, csrf = _make_client(tmp_path)
    doc = _upload_synthetic_ytd_paystub(client, csrf, title="Oct 2026 Paystub")
    doc_id = doc["id"]

    payload = {
        "income_streams": [
            {
                "id": "inc-salary",
                "name": "Base Salary",
                "cadence": "monthly",
                "amount_minor": 2_100_000,
                "is_pretax": True,
                "gross_monthly_minor": 2_100_000,
                "effective_tax_bps": 2500,
                "pretax_deductions_monthly_minor": 230_000,
                "source_document_id": doc_id,
                "source_document_title": "Oct 2026 Paystub",
                "is_overridden": True,
            }
        ],
        "fixed_expenses": [],
        "everyday_expenses": {"low_minor": 0, "typical_minor": 0, "high_minor": 0, "categories": []},
        "sporadic_buckets": [],
        "investment_allocations": [
            {
                "id": "alloc-401k",
                "label": "401(k) Pre-Tax",
                "monthly_amount_minor": 230_000,
                "source": "payroll_pretax",
                "source_document_id": doc_id,
                "source_document_title": "Oct 2026 Paystub",
                "is_overridden": True,
            }
        ],
    }

    put_resp = client.put(
        "/api/v1/cashflow/model?scope=household",
        headers={"X-CSRF-Token": csrf},
        json=payload,
    )
    assert put_resp.status_code == 200, put_resp.text
    saved = put_resp.json()
    assert saved["income_streams"][0]["is_overridden"] is True
    assert saved["income_streams"][0]["source_document_id"] == doc_id
    assert saved["income_streams"][0]["source_document_title"] == "Oct 2026 Paystub"
    assert saved["investment_allocations"][0]["is_overridden"] is True
    assert saved["investment_allocations"][0]["source_document_id"] == doc_id
    assert saved["investment_allocations"][0]["source_document_title"] == "Oct 2026 Paystub"

    get_resp = client.get("/api/v1/cashflow/model?scope=household")
    assert get_resp.status_code == 200, get_resp.text
    loaded = get_resp.json()
    assert loaded["income_streams"][0]["is_overridden"] is True
    assert loaded["investment_allocations"][0]["is_overridden"] is True
    assert loaded["investment_allocations"][0]["source_document_title"] == "Oct 2026 Paystub"
