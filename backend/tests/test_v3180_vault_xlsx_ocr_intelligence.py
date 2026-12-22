"""Tests for v3.18.0: Interactive Multi-Sheet XLSX Preview, Hardened DOCX, Local OCR, Full Metadata PATCH & Proactive Vault Intelligence (SEC-01)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import User
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.main import create_app
from app.services import ocr_service
from app.services.advisor_chat_service import build_financial_context_snapshot
from app.services.docx_parser import extract_docx_text


def _build_synthetic_multisheet_xlsx() -> bytes:
    """Build a valid minimal 2-sheet .xlsx archive in memory using stdlib zipfile."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            "<sheets>"
            '<sheet name="Holdings" sheetId="1" r:id="rId1"/>'
            '<sheet name="Summary" sheetId="2" r:id="rId2"/>'
            "</sheets></workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>Symbol</t></si><si><t>Value</t></si>"
            "<si><t>VTI</t></si><si><t>BND</t></si>"
            "<si><t>Metric</t></si><si><t>Amount</t></si>"
            "<si><t>Total Portfolio</t></si>"
            "</sst>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>50000</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>25000</v></c></row>'
            "</sheetData></worksheet>",
        )
        zf.writestr(
            "xl/worksheets/sheet2.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>4</v></c><c r="B1" t="s"><v>5</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>6</v></c><c r="B2"><v>75000</v></c></row>'
            "</sheetData></worksheet>",
        )
    return buf.getvalue()


def _build_synthetic_docx(*, inject_xxe: bool = False) -> bytes:
    """Build a valid minimal .docx archive in memory using stdlib zipfile."""
    buf = io.BytesIO()
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        + ('<!DOCTYPE foo [<!ENTITY xxe "bad">]>' if inject_xxe else "")
        + '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        "<w:p><w:r><w:t>Synthetic Financial Plan Memo</w:t></w:r></w:p>"
        "<w:tbl>"
        "<w:tr><w:tc><w:p><w:r><w:t>Goal</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>Target</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>Emergency Fund</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>$40,000</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl>"
        "</w:body></w:document>"
    )
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def test_docx_xxe_rejected() -> None:
    """DOCX parser rejects XML DOCTYPE/ENTITY payloads."""
    with pytest.raises(ApiError) as exc_info:
        extract_docx_text(_build_synthetic_docx(inject_xxe=True))
    assert exc_info.value.status_code == 422


def test_v3180_xlsx_preview_docx_ocr_metadata_patch_and_vault_insights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end test for multi-sheet XLSX preview, DOCX extraction, OCR image indexing, metadata PATCH, and Vault Insights."""
    monkeypatch.setattr(
        ocr_service,
        "ocr_image_bytes",
        lambda content, ext=".png": ("Synthetic Receipt Acme Pharmacy Total $125.50", "apple_vision"),
    )

    app = create_app(Settings(data_dir=tmp_path / "vault_v3180", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_r = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Vault Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert init_r.status_code in (200, 201), init_r.text
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # 1) Upload multi-sheet .xlsx -> verify preview returns 2 sheets with rows/cols
        xlsx_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "portfolio_statements", "title": "Portfolio Snapshot", "document_date": "2026-06-01"},
            files={"file": ("portfolio_snapshot.xlsx", _build_synthetic_multisheet_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert xlsx_r.status_code == 201, xlsx_r.text
        xlsx_id = xlsx_r.json()["id"]

        prev_xlsx = c.get(f"/api/v1/documents/{xlsx_id}/preview").json()
        assert len(prev_xlsx["sheets"]) == 2
        assert prev_xlsx["sheets"][0]["name"] == "Holdings"
        assert prev_xlsx["sheets"][0]["total_rows"] == 3
        assert prev_xlsx["sheets"][0]["col_count"] == 2
        assert prev_xlsx["sheets"][0]["rows"][1] == ["VTI", "50000"]
        assert prev_xlsx["sheets"][1]["name"] == "Summary"
        assert prev_xlsx["sheets"][1]["rows"][1] == ["Total Portfolio", "75000"]

        # 2) Upload .docx -> verify paragraphs + pipe-separated table rows extracted & indexed
        docx_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "Financial Memo", "document_date": "2026-06-02"},
            files={"file": ("memo.docx", _build_synthetic_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert docx_r.status_code == 201, docx_r.text
        docx_id = docx_r.json()["id"]
        prev_docx = c.get(f"/api/v1/documents/{docx_id}/preview").json()
        assert prev_docx["sheets"] == []
        joined_chunks = "\n".join(ch["content"] for ch in prev_docx["chunks"])
        assert "Synthetic Financial Plan Memo" in joined_chunks
        assert "Emergency Fund | $40,000" in joined_chunks

        # 3) PATCH metadata: category, document_date, visibility, series_key (+ invalid rejection)
        patch_ok = c.patch(
            f"/api/v1/documents/{docx_id}",
            headers={"X-CSRF-Token": csrf},
            json={
                "category": "insurance_benefits",
                "document_date": "2026-05-15",
                "visibility": "private",
                "series_key": "plan-memo-2026",
            },
        )
        assert patch_ok.status_code == 200, patch_ok.text
        patched = patch_ok.json()
        assert patched["category"] == "insurance_benefits"
        assert patched["document_date"] == "2026-05-15"
        assert patched["visibility"] == "private"
        assert patched["series_key"] == "plan-memo-2026"

        patch_bad_cat = c.patch(
            f"/api/v1/documents/{docx_id}",
            headers={"X-CSRF-Token": csrf},
            json={"category": "not_a_real_category"},
        )
        assert patch_bad_cat.status_code == 422

        patch_bad_dt = c.patch(
            f"/api/v1/documents/{docx_id}",
            headers={"X-CSRF-Token": csrf},
            json={"document_date": "not-a-date"},
        )
        assert patch_bad_dt.status_code == 422

        # 4) Upload .png image -> monkeypatched local OCR indexes text & sets ocr_applied/ocr_engine
        png_stub = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        img_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "Pharmacy Receipt", "document_date": "2026-06-10"},
            files={"file": ("receipt.png", png_stub, "image/png")},
        )
        assert img_r.status_code == 201, img_r.text
        img_dto = img_r.json()
        assert img_dto["raw_text_char_count"] > 0
        assert img_dto["structured_summary"]["ocr_applied"] is True
        assert img_dto["structured_summary"]["ocr_engine"] == "apple_vision"

        # 5) GET /api/v1/documents/insights returns summary + proactive insights
        ins_r = c.get("/api/v1/documents/insights", params={"scope": "household"})
        assert ins_r.status_code == 200, ins_r.text
        ins = ins_r.json()
        assert ins["summary"]["total_docs"] == 3
        assert ins["summary"]["ocr_count"] == 1
        insight_ids = {i["id"] for i in ins["insights"]}
        assert "vault-missing-paystub" in insight_ids
        assert "vault-ocr-ready" in insight_ids

        # 6) Advisor context snapshot includes vault_intelligence slice
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-vi")
            ctx_text, _tags, sources, _metrics = build_financial_context_snapshot(
                db, ctx, scope="household", query="What documents are missing in my vault?", context_preset="documents"
            )
            vi_slice = next((s for s in sources if s.get("section_label") == "document coverage"), None)
            assert vi_slice is not None
            assert vi_slice["title"] == "Vault Intelligence"
            assert "OCR: 1" in ctx_text
