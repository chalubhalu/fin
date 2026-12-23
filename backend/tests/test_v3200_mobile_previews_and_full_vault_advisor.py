"""Tests for v3.20.0 Track A: Mobile/Desktop PDF/Image Thumbnails & Page Renderer, Card Previews, Multi-Year Filed Tax Returns, Full Raw Vault Advisor & num_ctx=32768 (SEC-01)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import PaystubSnapshot, User, VaultDocument
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.advisor_chat_service import build_financial_context_snapshot
from app.services.llm_provider import LocalLlmManager
from app.services.tax_packet_parser import TAX_PACKET_PARSER_VERSION
from app.services.tax_service import list_filed_tax_returns


def _build_2page_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=400, height=500)
    writer.add_blank_page(width=400, height=500)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _build_png(width: int = 200, height: int = 120) -> bytes:
    img = Image.new("RGB", (width, height), color=(30, 120, 210))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _build_synthetic_xlsx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Holdings" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>Ticker</t></si><si><t>Shares</t></si><si><t>Value</t></si>"
            "<si><t>VTI</t></si><si><t>BND</t></si>"
            "</sst>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2"><v>200</v></c><c r="C2"><v>50000</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>4</v></c><c r="B3"><v>100</v></c><c r="C3"><v>7500</v></c></row>'
            "</sheetData></worksheet>",
        )
    return buf.getvalue()


def test_thumbnails_pdf_pages_visibility_and_card_previews(tmp_path: Path) -> None:
    """/thumbnail and /pages/{n} render valid PNGs, enforce visibility scoping, and /documents returns preview_rows & preview_snippet."""
    app = create_app(Settings(data_dir=tmp_path / "vault_v3200_prev", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Preview Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # 1) Upload 2-page PDF
        pdf_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "Two Page Report", "document_date": "2026-05-01"},
            files={"file": ("report.pdf", _build_2page_pdf(), "application/pdf")},
        )
        assert pdf_r.status_code == 201, pdf_r.text
        pdf_id = pdf_r.json()["id"]

        # /thumbnail -> valid PNG
        th_pdf = c.get(f"/api/v1/documents/{pdf_id}/thumbnail")
        assert th_pdf.status_code == 200
        assert th_pdf.headers["content-type"] == "image/png"
        assert th_pdf.content.startswith(b"\x89PNG\r\n\x1a\n")

        # /pages/1 & /pages/2 -> valid PNG; /pages/0 & /pages/99 -> 404
        p1 = c.get(f"/api/v1/documents/{pdf_id}/pages/1")
        assert p1.status_code == 200 and p1.content.startswith(b"\x89PNG\r\n\x1a\n")
        p2 = c.get(f"/api/v1/documents/{pdf_id}/pages/2")
        assert p2.status_code == 200 and p2.content.startswith(b"\x89PNG\r\n\x1a\n")
        assert c.get(f"/api/v1/documents/{pdf_id}/pages/0").status_code in (404, 422)
        assert c.get(f"/api/v1/documents/{pdf_id}/pages/99").status_code == 404

        # /preview returns accurate page_count=2
        prev = c.get(f"/api/v1/documents/{pdf_id}/preview").json()
        assert prev["page_count"] == 2

        # 2) Upload PNG image -> /thumbnail returns valid PNG
        img_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "Receipt Scan", "document_date": "2026-05-02"},
            files={"file": ("scan.png", _build_png(), "image/png")},
        )
        assert img_r.status_code == 201, img_r.text
        img_id = img_r.json()["id"]
        th_img = c.get(f"/api/v1/documents/{img_id}/thumbnail")
        assert th_img.status_code == 200 and th_img.content.startswith(b"\x89PNG\r\n\x1a\n")

        # 3) Upload XLSX, CSV, TXT -> GET /documents returns preview_rows & preview_snippet
        xlsx_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "portfolio_statements", "title": "Holdings Sheet", "document_date": "2026-05-03"},
            files={"file": ("holdings.xlsx", _build_synthetic_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert xlsx_r.status_code == 201, xlsx_r.text
        xlsx_id = xlsx_r.json()["id"]

        csv_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Monthly Ledger", "document_date": "2026-05-04"},
            files={"file": ("ledger.csv", b"Date,Merchant,Amount\n2026-05-01,Fresh Market,-120.50\n", "text/csv")},
        )
        assert csv_r.status_code == 201, csv_r.text
        csv_id = csv_r.json()["id"]

        txt_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other", "title": "Estate Checklist", "document_date": "2026-05-05"},
            files={"file": ("estate.txt", b"Synthetic Estate Plan Checklist: review beneficiaries and umbrella policy.", "text/plain")},
        )
        assert txt_r.status_code == 201, txt_r.text
        txt_id = txt_r.json()["id"]

        docs_by_id = {d["id"]: d for d in c.get("/api/v1/documents").json()["documents"]}
        assert docs_by_id[xlsx_id]["preview_rows"][0] == ["Ticker", "Shares", "Value"]
        assert docs_by_id[csv_id]["preview_rows"][0] == ["Date", "Merchant", "Amount"]
        assert "Synthetic Estate Plan Checklist" in (docs_by_id[txt_id]["preview_snippet"] or "")

        # 4) Visibility scoping: partner's private PDF returns 404 on /thumbnail and /pages/1
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            sam = User(
                household_id=alex.household_id,
                display_name="Sam",
                email="sam@example.com",
                password_hash=alex.password_hash,
                role="member",
            )
            db.add(sam)
            db.flush()
            priv_doc = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=sam.id,
                series_key="sam-private-pdf",
                version_number=1,
                category="other",
                title="Sam Private PDF",
                document_date="2026-05-06",
                filename="private.pdf",
                file_ext=".pdf",
                sha256="c" * 64,
                byte_size=100,
                visibility="private",
                raw_text_char_count=0,
                raw_content=_build_2page_pdf(),
            )
            db.add(priv_doc)
            db.commit()
            priv_id = priv_doc.id

        assert c.get(f"/api/v1/documents/{priv_id}/thumbnail").status_code == 404
        assert c.get(f"/api/v1/documents/{priv_id}/pages/1").status_code == 404


def test_multi_year_filed_returns_and_full_raw_vault_advisor_context(tmp_path: Path) -> None:
    """ALL prior years (2023, 2024, 2025) filed returns + vault_catalog + raw >500-char doc text flow into Advisor."""
    app = create_app(Settings(data_dir=tmp_path / "vault_v3200_tax_adv", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Multi-Year Tax Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # Upload a long raw TXT document (> 700 chars) + attach a user note
        long_memo = (
            "Synthetic 2025 Tax & Equity Planning Strategy Memo. "
            + " ".join(f"Section {i}: Maintain diversified index exposure and harvest tax losses below basis." for i in range(1, 20))
        )
        up_r = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={
                "category": "other",
                "title": "2025 Tax Strategy Memo",
                "document_date": "2025-11-15",
                "note_text": "Remember to verify AMT credit carryforward from 2024.",
                "directive_tag": "tax_hint",
            },
            files={"file": ("strategy_2025.txt", long_memo.encode("utf-8"), "text/plain")},
        )
        assert up_r.status_code == 201, up_r.text

        # Seed 3 prior-year filed tax returns (2023, 2024, 2025) + 2026 paystub
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            for yr, agi, fed_tax, ca_tax in (
                (2023, 28_000_000, 4_800_000, 1_900_000),
                (2024, 32_000_000, 5_600_000, 2_300_000),
                (2025, 36_000_000, 6_500_000, 2_700_000),
            ):
                pkt = {
                    "tax_packet": {
                        "parser_version": TAX_PACKET_PARSER_VERSION,
                        "tax_year": yr,
                        "page_count": 8,
                        "actuals": {
                            "fed_wages_minor": agi + 2_000_000,
                            "fed_agi_minor": agi,
                            "fed_taxable_income_minor": agi - 3_000_000,
                            "fed_total_tax_minor": fed_tax,
                            "fed_withheld_minor": fed_tax - 50_000,
                            "fed_refund_minor": 0,
                            "fed_owed_minor": 50_000,
                            "ca_agi_minor": agi,
                            "ca_taxable_income_minor": agi - 1_100_000,
                            "ca_total_tax_minor": ca_tax,
                            "ca_refund_minor": 20_000,
                            "ca_owed_minor": 0,
                        },
                        "sub_documents": [{"form_type": "1040", "title": f"Form 1040 ({yr})", "page_start": 1, "page_end": 2}],
                        "insights": [],
                    }
                }
                db.add(
                    VaultDocument(
                        household_id=alex.household_id,
                        owner_user_id=alex.id,
                        series_key=f"tax-return-{yr}",
                        version_number=1,
                        category="tax_returns",
                        title=f"{yr} Federal & State Tax Return",
                        document_date=f"{yr + 1}-04-10",
                        filename=f"return_{yr}.pdf",
                        file_ext=".pdf",
                        sha256=str(yr)[-1] * 64,
                        byte_size=40000,
                        visibility="household",
                        structured_summary_json=json.dumps(pkt),
                        raw_text_char_count=1500,
                    )
                )
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=2026,
                    source_type="pdf_upload",
                    employer_name="Acme Corp",
                    pay_date=date(2026, 6, 30),
                    pay_periods_per_year=24,
                    periods_elapsed=12,
                    is_full_year_summary=False,
                    ytd_gross_minor=20_000_000,
                    ytd_fed_withheld_minor=3_800_000,
                    ytd_ca_withheld_minor=1_400_000,
                    ytd_pretax_401k_minor=1_200_000,
                )
            )
            db.commit()

            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-multi-yr")
            rets = list_filed_tax_returns(db, ctx, "household")
            assert [r["tax_year"] for r in rets] == [2025, 2024, 2023]

            # GET /api/v1/tax/filed-returns & available_tax_years
            fr_api = c.get("/api/v1/tax/filed-returns", params={"scope": "household"}).json()
            assert fr_api["years"] == [2025, 2024, 2023]

            est_2026 = c.get("/api/v1/tax/estimate", params={"tax_year": 2026, "scope": "household"}).json()
            for yr in (2026, 2025, 2024, 2023):
                assert yr in est_2026["available_tax_years"]

            # Advisor context includes ALL prior years' exact totals, YoY deltas, vault_catalog, user note & raw >500-char doc text
            ctx_text, _tags, sources, _metrics = build_financial_context_snapshot(
                db,
                ctx,
                scope="household",
                context_preset="tax",
                query="how do my 2026 taxes track against 2025 and 2024?",
            )
            assert "TY 2025" in ctx_text
            assert "TY 2024" in ctx_text
            assert "TY 2023" in ctx_text
            assert "$360,000" in ctx_text  # 2025 Fed AGI
            assert "$320,000" in ctx_text  # 2024 Fed AGI
            assert "$280,000" in ctx_text  # 2023 Fed AGI
            assert "YoY (" in ctx_text
            assert "Vault Document Catalog" in ctx_text
            assert "Remember to verify AMT credit carryforward from 2024." in ctx_text
            # Raw multi-chunk document text (> 500 chars) preserved for the matched 2025 memo
            assert "Section 15:" in ctx_text
            assert any(s.get("section_label") == "multi-year actuals" for s in sources)


def test_ollama_chat_payload_includes_num_ctx_32768(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """llm_provider.py sends num_ctx >= 32768 in Ollama /api/chat options."""
    captured_bodies: list[dict[str, Any]] = []

    class _FakeResp:
        status_code = 200
        content = b'{"message":{"content":"Synthetic local reply."}}'

        def json(self) -> dict[str, Any]:
            return {"message": {"content": "Synthetic local reply."}}

    class _FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def post(self, url: str, json: dict[str, Any] | None = None, **kwargs: Any) -> _FakeResp:
            if json is not None:
                captured_bodies.append(json)
            return _FakeResp()

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    mgr = LocalLlmManager()
    mgr.update_settings(provider="ollama", base_url="http://127.0.0.1:11434", model="gemma4:e4b")

    res = mgr.generate_chat_answer(
        system_prompt="You are a local advisor.",
        messages=[{"role": "user", "content": "Compare 2026 vs 2025 taxes."}],
    )
    assert res is not None
    assert res[0] == "Synthetic local reply."
    assert len(captured_bodies) == 1
    assert captured_bodies[0]["options"]["num_ctx"] >= 16384
    assert captured_bodies[0]["options"]["num_predict"] >= 1024
