"""v2.27.0 tests: Multi-form Tax Packet parser, sub-document citations, and Tax 2025 linking (SEC-01 synthetic)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import TaxProfile, User
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _build_multipage_pdf(pages_lines: list[list[str]]) -> bytes:
    """Build a minimal synthetic multi-page PDF with distinct text per page in memory (SEC-01)."""
    # 1: Catalog, 2: Pages, 3: Font
    # For each page i: content obj = 4 + 2*i, page obj = 5 + 2*i
    page_ids = [5 + 2 * i for i in range(len(pages_lines))]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)

    objs: list[bytes] = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        f"2 0 obj << /Type /Pages /Kids [{kids_str}] /Count {len(pages_lines)} >> endobj\n".encode("latin-1"),
        b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    for idx, lines in enumerate(pages_lines):
        text_ops = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
        for l_idx, line in enumerate(lines):
            esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            text_ops.append(f"({esc}) Tj" if l_idx == 0 else f"T* ({esc}) Tj")
        text_ops.append("ET")
        stream_bytes = "\n".join(text_ops).encode("latin-1")
        content_id = 4 + 2 * idx
        page_id = 5 + 2 * idx
        objs.append(
            f"{content_id} 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream endobj\n"
        )
        objs.append(
            f"{page_id} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >> endobj\n".encode("latin-1")
        )

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(pdf)


def test_tax_packet_subdocuments_citations_and_2025_linking(tmp_path: Path) -> None:
    """Uploading a 2025 tax packet extracts sub-docs, boosts citations, serves /sub-documents, and links Tax 2025/2026."""
    app = create_app(Settings(data_dir=tmp_path / "vault", deployment_mode="local", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        pdf_bytes = _build_multipage_pdf(
            [
                # Page 1-2: Form 1040
                [
                    "Form 1040 U.S. Individual Income Tax Return 2025",
                    "Wages, salaries, tips: $240,000.00",
                    "Adjusted Gross Income: $255,000.00",
                ],
                [
                    "Form 1040 U.S. Individual Income Tax Return 2025 (Page 2)",
                    "Federal Taxable Income: $215,000.00",
                    "Total Tax: $38,500.00",
                    "Federal Income Tax Withheld: $40,200.00",
                    "Federal Refund: $1,700.00",
                ],
                # Page 3: CA Form 540
                [
                    "CA Form 540 California Resident Income Tax Return 2025",
                    "CA Adjusted Gross Income: $255,000.00",
                    "CA Taxable Income: $238,000.00",
                    "CA Total Tax: $16,200.00",
                    "CA Income Tax Withheld: $15,900.00",
                ],
                # Page 4: Schedule A
                [
                    "Schedule A (Form 1040) Itemized Deductions 2025",
                    "Total Itemized Deductions: $40,000.00",
                ],
                # Page 5: Schedule D
                [
                    "Schedule D (Form 1040) Capital Gains and Losses 2025",
                    "Net Capital Gain: $11,500.00",
                ],
                # Page 6: Form W-2
                [
                    "Form W-2 Wage and Tax Statement 2025",
                    "Employer's name: Synthetic Cloud Corp",
                    "Box 1 Wages, tips, other comp: $240,000.00",
                    "Box 2 Federal income tax withheld: $40,200.00",
                ],
                # Page 7: Form 1099-DIV
                [
                    "Form 1099-DIV Dividends and Distributions 2025",
                    "Charles Schwab",
                    "Total Ordinary Dividends: $4,500.00",
                    "Qualified Dividends: $3,800.00",
                ],
                # Page 8: Form 1099-B
                [
                    "Form 1099-B Proceeds From Broker Transactions 2025",
                    "Fidelity",
                    "Realized Gain: $11,500.00",
                ],
                # Page 9: Form 1098
                [
                    "Form 1098 Mortgage Interest Statement 2025",
                    "Wells Fargo",
                    "Mortgage Interest Received: $28,400.00",
                ],
            ]
        )

        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "tax_returns", "title": "2025 Joint Tax Return Packet", "document_date": "2026-04-10"},
            files={"file": ("2025_tax_packet.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]

        # 1) GET /api/v1/documents/{doc_id}/sub-documents
        sd_res = c.get(f"/api/v1/documents/{doc_id}/sub-documents")
        assert sd_res.status_code == 200, sd_res.text
        sd_data = sd_res.json()
        assert sd_data["tax_year"] == 2025
        assert sd_data["page_count"] == 9
        subs = sd_data["sub_documents"]
        forms = [s["form_type"] for s in subs]
        assert forms == [
            "Form 1040",
            "CA Form 540",
            "Schedule A",
            "Schedule D",
            "Form W-2",
            "Form 1099-DIV",
            "Form 1099-B",
            "Form 1098",
        ]
        # Contiguous Form 1040 pages grouped into pp. 1–2
        assert subs[0]["page_start"] == 1
        assert subs[0]["page_end"] == 2
        assert subs[0]["citation_label"] == "Form 1040 · pp. 1–2"
        assert subs[1]["citation_label"] == "CA Form 540 · p. 3"
        assert sd_data["actuals"]["fed_total_tax_minor"] == 3_850_000
        assert sd_data["actuals"]["ca_total_tax_minor"] == 1_620_000
        assert sd_data["actuals"]["safe_harbor_fed_110_minor"] == 4_235_000
        assert sd_data["actuals"]["safe_harbor_ca_110_minor"] == 1_782_000
        assert sd_data["actuals"]["mortgage_interest_minor"] == 2_840_000
        assert len(sd_data["insights"]) >= 3

        # Verify full_text is NOT stored in structured_summary_json
        struct_sum = up.json()["structured_summary"]
        for s in struct_sum["tax_packet"]["sub_documents"]:
            assert "full_text" not in s

        # 2) Search & Ask citations include citation_label and page_start from sub_document chunks
        srch = c.get("/api/v1/documents/search", params={"q": "Wells Fargo Mortgage Interest 28400"})
        assert srch.status_code == 200
        cits = srch.json()["citations"]
        assert any(cit.get("page_start") == 9 and "Form 1098 · p. 9" in (cit.get("citation_label") or "") for cit in cits)

        ask = c.post("/api/v1/documents/ask", headers={"X-CSRF-Token": csrf}, json={"query": "California 540 total tax"})
        assert ask.status_code == 200
        ask_cits = ask.json()["citations"]
        assert any(cit.get("page_start") == 3 and "CA Form 540 · p. 3" in (cit.get("citation_label") or "") for cit in ask_cits)

        # 3) GET /api/v1/tax/estimate?tax_year=2025 returns filed_return AND populates dues/status='ready' with zero 2025 paystubs
        est_2025 = c.get("/api/v1/tax/estimate", params={"tax_year": 2025})
        assert est_2025.status_code == 200, est_2025.text
        est_data = est_2025.json()
        assert est_data["status"] == "ready"
        assert est_data["missing"] == []
        assert est_data["data_source"] == "filed_return"
        assert est_data["fed_liability_minor"] == 3_850_000
        assert est_data["ca_liability_minor"] == 1_620_000
        assert est_data["total_liability_minor"] == 5_470_000
        assert est_data["projected_fed_withheld_minor"] == 4_020_000
        assert est_data["projected_ca_withheld_minor"] == 1_590_000
        filed = est_data["filed_return"]
        assert filed is not None
        assert filed["document_id"] == doc_id
        assert filed["tax_year"] == 2025
        assert filed["actuals"]["fed_agi_minor"] == 25_500_000
        assert len(filed["sub_documents"]) == 8

        # Unfiled 2026 still shows needs_setup when no 2026 paystubs exist, and checklist suppresses 2025 paystub prompt
        est_2026 = c.get("/api/v1/tax/estimate", params={"tax_year": 2026})
        assert est_2026.status_code == 200
        assert est_2026.json()["status"] == "needs_setup"

        chk_2025 = c.get("/api/v1/checklist", params={"tax_year": 2025})
        assert chk_2025.status_code == 200
        tasks_2025 = chk_2025.json().get("tasks") or chk_2025.json().get("items") or []
        assert not any("upload-ytd-paystub-2025-" in t["task_key"] for t in tasks_2025)

        chk_2026 = c.get("/api/v1/checklist", params={"tax_year": 2026})
        assert chk_2026.status_code == 200
        tasks_2026 = chk_2026.json().get("tasks") or chk_2026.json().get("items") or []
        assert any("upload-ytd-paystub-2026-" in t["task_key"] for t in tasks_2026)

        # 4) TaxProfile(tax_year=2025) itemized deductions and TaxProfile(tax_year=2026) prior-year safe harbor linked
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            prof_2025 = db.scalar(
                select(TaxProfile).where(TaxProfile.household_id == user.household_id, TaxProfile.tax_year == 2025)
            )
            prof_2026 = db.scalar(
                select(TaxProfile).where(TaxProfile.household_id == user.household_id, TaxProfile.tax_year == 2026)
            )
            assert prof_2025 is not None
            assert prof_2025.itemized_deductions_minor == 4_000_000
            assert prof_2026 is not None
            assert prof_2026.prior_year_fed_tax_minor == 3_850_000
            assert prof_2026.prior_year_ca_tax_minor == 1_620_000


def test_tax_packet_header_priority_and_filing_date_filename_guard() -> None:
    """Form 1040 lines referencing Schedule A/2 must not misclassify the page, and PDF tax year beats 2026 filename date."""
    from app.services.tax_packet_parser import parse_tax_packet

    p1 = "\n".join(
        [
            "Form 1040 Department of the Treasury — Internal Revenue Service 2025",
            "U.S. Individual Income Tax Return",
            "Line 12 Standard deduction or itemized deductions: $40,000.00",
            "Line 23 Additional taxes from Schedule 2: $0.00",
            "Adjusted Gross Income: $250,000.00",
        ]
    )
    p2 = "\n".join(
        [
            "Schedule A (Form 1040) Itemized Deductions 2025",
            "Total Itemized Deductions: $40,000.00",
        ]
    )
    pkt = parse_tax_packet(
        "filed_2026-04-10_return.pdf",
        None,
        f"{p1}\f{p2}",
        document_title="Joint Return Filed April 2026",
    )
    assert pkt["tax_year"] == 2025
    assert [s["form_type"] for s in pkt["sub_documents"]] == ["Form 1040", "Schedule A"]


def test_whole_dollar_irs_1040_ca_540_cover_letter_and_v1_cache_upgrade(tmp_path: Path) -> None:
    """Whole-dollar IRS 1040 / CA 540 with CPA cover letter (April 2026) extracts 2025 actuals and auto-upgrades v1 cache."""
    import json
    from app.db.models import VaultDocument

    app = create_app(Settings(data_dir=tmp_path / "vault", deployment_mode="local", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        pdf_bytes = _build_multipage_pdf(
            [
                # Page 1: CPA cover letter dated April 14, 2026
                [
                    "Synthetic CPA LLP - Client Filing Instructions",
                    "Date: April 14, 2026",
                    "Please retain this copy for your records.",
                ],
                # Page 2: Form 1040 whole dollars with dot leaders and line numbers (NO .00)
                [
                    "Form 1040 U.S. Individual Income Tax Return 2025",
                    "1z Wages, salaries, tips .............................................. 410,000",
                    "11 Adjusted gross income .............................................. 425,180",
                    "15 Taxable income ..................................................... 395,180",
                    "24 Total tax .......................................................... 86,420",
                    "25d Federal income tax withheld ....................................... 92,100",
                    "34 Overpaid ........................................................... 5,680",
                    "37 Amount you owe .....................................................",
                    "38 Estimated tax penalty .............................................. $1,200",
                ],
                # Page 3: CA Form 540 whole dollars with dot leaders and line numbers (NO .00)
                [
                    "2025 Form 540 California Resident Income Tax Return",
                    "17 CA adjusted gross income ........................................... 425,180",
                    "19 Taxable income ..................................................... 414,100",
                    "64 Total tax .......................................................... 34,200",
                    "71 CA income tax withheld ............................................. 35,000",
                    "97 Overpaid tax ....................................................... 800",
                    "111 Amount you owe .................................................... 1,450",
                ],
            ]
        )

        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "tax_returns", "title": "2025 Joint Return", "document_date": "2026-04-14"},
            files={"file": ("client_copy_april_2026.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]

        est = c.get("/api/v1/tax/estimate", params={"tax_year": 2025})
        assert est.status_code == 200, est.text
        edata = est.json()
        assert edata["status"] == "ready"
        assert edata["data_source"] == "filed_return"
        assert edata["agi_minor"] == 42_518_000
        assert edata["fed_liability_minor"] == 8_642_000
        assert edata["ca_liability_minor"] == 3_420_000
        assert edata["projected_fed_withheld_minor"] == 9_210_000
        assert edata["projected_ca_withheld_minor"] == 3_500_000
        assert edata["filed_return"]["tax_year"] == 2025
        assert edata["filed_return"]["actuals"]["fed_refund_minor"] == 568_000
        assert edata["filed_return"]["actuals"]["fed_owed_minor"] == 0
        assert edata["filed_return"]["actuals"]["ca_owed_minor"] == 145_000

        # Simulate pre-existing v1 cached packet tagged 2026 with zeroed actuals -> must auto-upgrade to v2 on read!
        with Session(app.state.vault_runtime.engine) as db:
            doc = db.get(VaultDocument, doc_id)
            assert doc is not None
            doc.structured_summary_json = json.dumps(
                {
                    "tax_year": 2026,
                    "tax_packet": {
                        "parser_version": 1,
                        "tax_year": 2026,
                        "page_count": 3,
                        "actuals": {"fed_total_tax_minor": 0, "ca_total_tax_minor": 0},
                        "sub_documents": [{"sub_doc_id": "1-old", "form_type": "Tax Return Summary"}],
                        "insights": [],
                    },
                }
            )
            db.commit()

        est_upgraded = c.get("/api/v1/tax/estimate", params={"tax_year": 2025})
        assert est_upgraded.status_code == 200
        u_data = est_upgraded.json()
        assert u_data["status"] == "ready"
        assert u_data["fed_liability_minor"] == 8_642_000
        assert u_data["ca_liability_minor"] == 3_420_000
        assert u_data["filed_return"]["tax_year"] == 2025
