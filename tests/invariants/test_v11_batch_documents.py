"""Independent QA tests for v1.1.0: Batch Document Upload, Auto-Classification & Per-File Fault Isolation."""

from __future__ import annotations

from pathlib import Path
import sys
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PASSPHRASE = "qa-correct-horse-battery-staple"
ORIGIN = "http://127.0.0.1:8420"


def _build_pdf(lines: list[str]) -> bytes:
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
    buf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(buf)


def _init_v110_client(tmp_path: Path) -> tuple[TestClient, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v110", deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Batch Docs Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, csrf


def test_v110_batch_upload_auto_classify_fault_isolation_and_cap(tmp_path: Path) -> None:
    """Verify batch upload auto-classifies valid files, isolates invalid magic bytes, indexes RAG, and enforces <=20 cap."""
    client, csrf = _init_v110_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    paystub_pdf = _build_pdf(["Google LLC Paystub", "YTD Gross Pay: 210,000.00", "401K Pretax: 23,500.00"])
    chase_csv = (
        b"Transaction Date,Post Date,Description,Category,Type,Amount\n"
        b"11/20/2026,11/21/2026,WHOLE FOODS MKT,Groceries,Sale,-124.50\n"
    )

    # 1. Mixed batch: 2 valid + 1 invalid PDF magic bytes
    res = client.post(
        "/api/v1/documents/upload-batch",
        headers=h,
        files=[
            ("files", ("google_paystub_2026.pdf", paystub_pdf, "application/pdf")),
            ("files", ("chase_sapphire_nov.csv", chase_csv, "text/csv")),
            ("files", ("evil_fake.pdf", b"NOT_A_PDF", "application/pdf")),
        ],
        data={"category": "auto", "visibility": "household"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == 3
    assert body["succeeded"] == 2
    assert body["failed"] == 1

    by_name = {r["filename"]: r for r in body["results"]}
    assert by_name["google_paystub_2026.pdf"]["status"] == "uploaded"
    assert by_name["google_paystub_2026.pdf"]["detected_category"] == "paystubs_w2"
    assert by_name["chase_sapphire_nov.csv"]["status"] == "uploaded"
    assert by_name["chase_sapphire_nov.csv"]["detected_category"] == "bank_credit_statements"
    assert by_name["evil_fake.pdf"]["status"] == "error"

    # 2. Batch-uploaded documents are immediately searchable via local BM25 RAG
    ask = client.post(
        "/api/v1/documents/ask",
        headers=h,
        json={"query": "WHOLE FOODS MKT 401K", "scope": "household"},
    )
    assert ask.status_code == 200
    assert len(ask.json()["citations"]) >= 1

    # 3. > 20 files rejected with 422
    too_many = [("files", (f"note_{i}.txt", b"hello", "text/plain")) for i in range(21)]
    cap_res = client.post(
        "/api/v1/documents/upload-batch",
        headers=h,
        files=too_many,
        data={"category": "auto"},
    )
    assert cap_res.status_code == 422
