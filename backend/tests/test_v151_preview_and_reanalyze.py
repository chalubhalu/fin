"""v1.5.1 tests: Flattened /preview response shape and idempotent Re-analyze pipeline for legacy & raw VaultDocuments."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v151_flattened_preview_and_idempotent_reanalyze(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v151_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Create investment account for portfolio statement matching
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        )

        # Upload a W-2 text doc, a Google UKG paystub text doc, and a portfolio statement
        w2_txt = (
            b"Form W-2 2025\nEmployer: Acme Corp\n"
            b"Box 1 Wages, tips, other comp: $150,000.00\n"
            b"Box 2 Federal income tax withheld: $28,000.00\n"
            b"Box 12 Code D: $23,000.00\n"
            b"Box 17 State income tax: $11,000.00\n"
        )
        ukg_txt = (
            b"Acme Corp Earnings Statement\nPay Date: 2026-10-31\n"
            b"Regular Pay 10,000.00 200,000.00\n"
            b"Gross Pay 10,000.00 220,000.00\n"
            b"401K Pretax 950.00 19,000.00\n"
            b"Federal Income Tax 2,000.00 42,000.00\n"
            b"CA State Income Tax 900.00 18,000.00\n"
        )
        port_txt = (
            b"Schwab Brokerage Statement\n"
            b"Beginning Value: $100,000.00\n"
            b"Ending Value: $115,000.00\n"
            b"Net Contributions: $5,000.00\n"
        )

        d_w2 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "2025 W2", "document_date": "2026-01-31"},
            files={"file": ("alex-w2-2025.txt", w2_txt, "text/plain")},
        ).json()
        d_ukg = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "Oct 2026 Paystub", "document_date": "2026-10-31"},
            files={"file": ("alex-paystub-oct-2026.txt", ukg_txt, "text/plain")},
        ).json()
        d_port = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "Schwab Q3", "document_date": "2026-09-30"},
            files={"file": ("schwab-q3.txt", port_txt, "text/plain")},
        ).json()

        # Simulate legacy pre-v1.4.0 docs with raw_content=None and unrouted structured_summary_json=None
        engine = app.state.vault_runtime.engine
        with engine.begin() as conn:
            conn.exec_driver_sql("UPDATE vault_documents SET raw_content = NULL, structured_summary_json = NULL")

        # 1. Verify /preview returns flattened top-level fields even for legacy raw_content=None docs
        prev = c.get(f"/api/v1/documents/{d_ukg['id']}/preview")
        assert prev.status_code == 200
        pj = prev.json()
        for key in ("id", "title", "category", "document_date", "version_number", "filename", "file_ext", "byte_size", "visibility", "has_raw_file", "mime_type", "structured_summary", "notes", "chunks", "document"):
            assert key in pj
        assert pj["has_raw_file"] is False
        assert len(pj["chunks"]) >= 1

        # 2. Re-analyze all documents -> classifies 'other' docs & routes into Tax, Cashflow, Portfolio, Forecast
        re1 = c.post("/api/v1/documents/reanalyze?scope=household", headers={"X-CSRF-Token": csrf})
        assert re1.status_code == 200, re1.text
        body1 = re1.json()
        assert body1["scanned"] == 3
        assert body1["updated"] == 3
        assert body1["routed_counts"]["tax"] == 2
        assert body1["routed_counts"]["cashflow"] == 2
        assert body1["routed_counts"]["portfolio"] == 1

        # Newer 2026 paystub ($240,000 annualized) must win over 2025 W-2 ($150,000) in Cashflow
        cf = c.get("/api/v1/cashflow/model?scope=household").json()
        assert cf["income_streams"][0]["amount_minor"] == 24_000_000

        # 3. Calling re-analyze a second time is 100% idempotent (no duplicate PortfolioStatements)
        re2 = c.post("/api/v1/documents/reanalyze?scope=household", headers={"X-CSRF-Token": csrf})
        assert re2.status_code == 200
        growth = c.get("/api/v1/portfolio/growth-inflows?scope=household").json()
        assert len(growth["statements"]) == 1
        assert growth["statements"][0]["ending_value_minor"] == 11_500_000

        # 4. Single-document re-analyze endpoint works
        re_one = c.post(f"/api/v1/documents/{d_w2['id']}/reanalyze", headers={"X-CSRF-Token": csrf})
        assert re_one.status_code == 200
        assert re_one.json()["scanned"] == 1


def test_v154_same_origin_framing_headers_for_document_content(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v154_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "Framing Memo"},
            files={"file": ("memo.txt", b"Same-origin iframe test content", "text/plain")},
        )
        assert up.status_code == 201
        doc_id = up.json()["id"]

        content_res = c.get(f"/api/v1/documents/{doc_id}/content")
        assert content_res.status_code == 200
        assert content_res.headers["x-frame-options"] == "SAMEORIGIN"
        assert "frame-ancestors 'self'" in content_res.headers["content-security-policy"]
        assert "script-src 'none'" in content_res.headers["content-security-policy"]

        health_res = c.get("/api/v1/health")
        assert health_res.headers["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in health_res.headers["content-security-policy"]
