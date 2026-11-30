"""v1.1.0 tests: Batch Document Upload, Auto-Classification, Per-File Fault Isolation, Versioning, and Local RAG."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.pdf_parser import MAX_PDF_BYTES
from tests.conftest import init_and_get_csrf


def _build_pdf(lines: list[str]) -> bytes:
    text_ops = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
    for idx, line in enumerate(lines):
        esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_ops.append(f"({esc}) Tj" if idx == 0 else f"T* ({esc}) Tj")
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
    pdf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(pdf)


def test_batch_upload_auto_classification_fault_isolation_and_rag(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "batch_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # 1. Batch > 20 files rejected with 422
        too_many = [("files", (f"doc_{i}.txt", b"hello world", "text/plain")) for i in range(21)]
        r_cap = c.post("/api/v1/documents/upload-batch", headers={"X-CSRF-Token": csrf}, files=too_many)
        assert r_cap.status_code == 422

        # 2. Mixed batch: 3 valid (paystub PDF, portfolio TXT, bank CSV) + 3 invalid (bad magic PDF, exe, oversized)
        mixed_files = [
            ("files", ("acme-paystub-oct.pdf", _build_pdf(["Acme Corp Paystub", "YTD Gross 180000"]), "application/pdf")),
            ("files", ("schwab-q3-brokerage.txt", b"Schwab Brokerage Holdings VTI Market Value 250000", "text/plain")),
            ("files", ("chase-checking-oct.csv", b"Date,Description,Amount\n2026-10-01,Chase Checking,-50.00", "text/csv")),
            ("files", ("corrupt.pdf", b"NOT_A_PDF", "application/pdf")),
            ("files", ("malware.exe", b"MZ...", "application/octet-stream")),
            ("files", ("too-big.txt", b"x" * (MAX_PDF_BYTES + 5), "text/plain")),
        ]
        res = c.post(
            "/api/v1/documents/upload-batch",
            headers={"X-CSRF-Token": csrf},
            data={
                "category": "auto",
                "visibility": "household",
                "document_date": "2026-10-31",
                "note_text": "Q4 batch review: verify non-recurring bonus.",
                "directive_tag": "tax_hint",
            },
            files=mixed_files,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["total"] == 6
        assert body["succeeded"] == 3
        assert body["failed"] == 3

        by_name = {r["filename"]: r for r in body["results"]}
        assert by_name["acme-paystub-oct.pdf"]["status"] == "uploaded"
        assert by_name["acme-paystub-oct.pdf"]["detected_category"] == "paystubs_w2"
        assert by_name["acme-paystub-oct.pdf"]["document"]["version_number"] == 1
        assert by_name["schwab-q3-brokerage.txt"]["status"] == "uploaded"
        assert by_name["schwab-q3-brokerage.txt"]["detected_category"] == "portfolio_statements"
        assert by_name["chase-checking-oct.csv"]["status"] == "uploaded"
        assert by_name["chase-checking-oct.csv"]["detected_category"] == "bank_credit_statements"
        assert by_name["corrupt.pdf"]["status"] == "error" and by_name["corrupt.pdf"]["error"]
        assert by_name["malware.exe"]["status"] == "error" and by_name["malware.exe"]["error"]
        assert by_name["too-big.txt"]["status"] == "error" and by_name["too-big.txt"]["error"]

        # 3. Re-uploading same filename in a second batch increments version_number monotonically
        res2 = c.post(
            "/api/v1/documents/upload-batch",
            headers={"X-CSRF-Token": csrf},
            data={"category": "auto", "allow_new_version": "true"},
            files=[("files", ("schwab-q3-brokerage.txt", b"Schwab Brokerage Holdings VTI Market Value 260000", "text/plain"))],
        )
        assert res2.status_code == 200
        assert res2.json()["results"][0]["document"]["version_number"] == 2

        # 4. Local BM25 RAG immediately finds both document content and boosted user note
        ask = c.post(
            "/api/v1/documents/ask",
            headers={"X-CSRF-Token": csrf},
            json={"query": "non-recurring bonus Q4 batch review", "scope": "household"},
        ).json()
        assert len(ask["citations"]) >= 1
        assert ask["citations"][0]["is_user_note"] is True


def test_batch_upload_private_isolation(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "batch_iso", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        m_res = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={"display_name": "Sam", "email": "sam@example.com", "passphrase": "sam-passphrase-456", "role": "partner"},
        )
        sam_id = m_res.json()["member"]["id"]

        res = c.post(
            "/api/v1/documents/upload-batch",
            headers={"X-CSRF-Token": csrf_a},
            data={"category": "auto", "visibility": "private"},
            files=[("files", ("alex-private-tax-1040.txt", b"Form 1040 private unicorn withholding 99999", "text/plain"))],
        )
        assert res.status_code == 200
        assert res.json()["succeeded"] == 1

        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        c.post("/api/v1/vault/unlock", json={"user_id": sam_id, "passphrase": "sam-passphrase-456"})
        csrf_b = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        assert c.get("/api/v1/documents?scope=household").json()["documents"] == []
        ask_sam = c.post(
            "/api/v1/documents/ask",
            headers={"X-CSRF-Token": csrf_b},
            json={"query": "unicorn withholding", "scope": "household"},
        ).json()
        assert ask_sam["citations"] == []
