"""Independent QA tests for v0.14.0: Encrypted Document Vault, Dated Versions, User Notes/Directives, Local BM25 RAG & Log Hygiene."""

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


def _init_v014_client(tmp_path: Path) -> tuple[TestClient, str, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v014", deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Document Vault Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    uid = res.json()["user"]["id"]
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, uid, csrf


def test_v014_versioned_documents_notes_rag_and_advisor(tmp_path: Path) -> None:
    """Verify dated document versioning, note-boosted BM25 RAG, upload magic-byte check, and Advisor directives."""
    client, uid, csrf = _init_v014_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # 1. Upload v1 and v2 in same series_key
    pdf_v1 = _build_pdf(["Google LLC Paystub", "YTD Gross Pay: 180,000.00", "401K Pretax: 18,000.00"])
    pdf_v2 = _build_pdf(["Google LLC Paystub", "YTD Gross Pay: 220,000.00", "401K Pretax: 23,500.00"])

    r1 = client.post(
        "/api/v1/documents/upload",
        headers=h,
        files={"file": ("paystub-sep.pdf", pdf_v1, "application/pdf")},
        data={
            "title": "Google Paystub",
            "category": "paystubs_w2",
            "document_date": "2026-09-30",
            "series_key": "2026-google-paystub",
            "visibility": "household",
        },
    )
    assert r1.status_code == 201, r1.text
    assert r1.json()["version_number"] == 1

    r2 = client.post(
        "/api/v1/documents/upload",
        headers=h,
        files={"file": ("paystub-oct.pdf", pdf_v2, "application/pdf")},
        data={
            "title": "Google Paystub",
            "category": "paystubs_w2",
            "document_date": "2026-10-31",
            "series_key": "2026-google-paystub",
            "visibility": "household",
        },
    )
    assert r2.status_code == 201, r2.text
    doc_v2_id = r2.json()["id"]
    assert r2.json()["version_number"] == 2

    # 2. Reject fake PDF magic bytes
    bad = client.post(
        "/api/v1/documents/upload",
        headers=h,
        files={"file": ("evil.pdf", b"NOT_PDF", "application/pdf")},
        data={"title": "Evil", "category": "other"},
    )
    assert bad.status_code == 422

    # 3. Add tax_hint note to v2 and query local BM25 RAG
    note_res = client.post(
        f"/api/v1/documents/{doc_v2_id}/notes",
        headers=h,
        json={"note_text": "Includes annual GSU vest; treat as non-recurring.", "directive_tag": "tax_hint"},
    )
    assert note_res.status_code == 201, note_res.text

    ask_res = client.post(
        "/api/v1/documents/ask",
        headers=h,
        json={"query": "GSU vest non-recurring 401k", "scope": "household", "top_k": 5},
    )
    assert ask_res.status_code == 200, ask_res.text
    ask_body = ask_res.json()
    assert ask_body["answer"]
    assert len(ask_body["citations"]) >= 1
    assert any(c["is_user_note"] is True for c in ask_body["citations"])

    # 4. Tax paystub PDF ingest auto-registers into vault_documents & Advisor surfaces tax_hint
    pdf_v3 = _build_pdf(["Google LLC Paystub", "Pay Date: 2026-11-15", "Gross Pay   10,000.00   240,000.00"])
    ing = client.post(
        "/api/v1/tax/paystubs/ingest",
        headers=h,
        files={"file": ("paystub-nov.pdf", pdf_v3, "application/pdf")},
        data={
            "user_id": uid,
            "employer_name": "Google LLC",
            "pay_date": "2026-11-15",
            "pay_periods_per_year": "24",
            "periods_elapsed": "21",
        },
    )
    assert ing.status_code == 201, ing.text

    docs = client.get("/api/v1/documents?scope=household&category=paystubs_w2").json()["documents"]
    assert len(docs) >= 3

    import json as _json

    adv = client.get("/api/v1/advisor/recommendations?scope=household").json()
    assert any("GSU" in _json.dumps(r) for r in adv["recommendations"])


def test_v014_private_isolation_and_log_hygiene(tmp_path: Path) -> None:
    """Verify private documents are isolated from partner RAG/search/delete and log-hygiene fixes work."""
    client, _uid, csrf = _init_v014_client(tmp_path)
    h_alex = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Enroll partner Sam
    enroll = client.post(
        "/api/v1/household/members",
        headers=h_alex,
        json={"display_name": "Sam", "email": "sam@example.com", "passphrase": "sam-correct-horse-battery-staple"},
    )
    assert enroll.status_code == 201
    sam_id = (enroll.json().get("user") or enroll.json().get("member") or enroll.json())["id"]

    # Alex uploads a private document and a household document
    priv_doc = client.post(
        "/api/v1/documents/upload",
        headers=h_alex,
        files={"file": ("secret.txt", b"unicorn_private_secret bonus memo", "text/plain")},
        data={"title": "Alex Private Memo", "category": "other", "visibility": "private"},
    )
    assert priv_doc.status_code == 201
    priv_id = priv_doc.json()["id"]

    hh_doc = client.post(
        "/api/v1/documents/upload",
        headers=h_alex,
        files={"file": ("shared.txt", b"shared household insurance policy", "text/plain")},
        data={"title": "Shared Insurance", "category": "insurance_benefits", "visibility": "household"},
    )
    assert hh_doc.status_code == 201
    hh_id = hh_doc.json()["id"]

    # Switch to Sam
    assert client.post("/api/v1/vault/lock", headers=h_alex).status_code == 200
    assert client.post(
        "/api/v1/vault/unlock",
        json={"user_id": sam_id, "passphrase": "sam-correct-horse-battery-staple"},
    ).status_code == 200
    h_sam = {"X-CSRF-Token": client.get("/api/v1/auth/csrf").json()["csrf_token"], "Origin": ORIGIN}

    # Sam must NOT see Alex's private document in list, search, or ask
    sam_docs = client.get("/api/v1/documents?scope=household").json()["documents"]
    assert all(d["id"] != priv_id for d in sam_docs)
    sam_search = client.get("/api/v1/documents/search?q=unicorn_private_secret&scope=household").json()["citations"]
    assert sam_search == []
    sam_ask = client.post(
        "/api/v1/documents/ask",
        headers=h_sam,
        json={"query": "unicorn_private_secret", "scope": "household"},
    ).json()
    assert sam_ask["citations"] == []

    # Sam cannot delete Alex's household document (403) or private document (404/403)
    assert client.delete(f"/api/v1/documents/{hh_id}", headers=h_sam).status_code == 403
    assert client.delete(f"/api/v1/documents/{priv_id}", headers=h_sam).status_code in (403, 404)

    # Log-hygiene fixes (#290):
    # 1. Unknown /api/* route returns JSON 404, not SPA HTML 200
    missing_api = client.get("/api/v1/does-not-exist")
    assert missing_api.status_code == 404
    assert missing_api.headers["content-type"].startswith("application/json")

    # 2. Idempotent POST /api/v1/vault/lock when already locked returns 200 {"locked": true}
    assert client.post("/api/v1/vault/lock", headers=h_sam).status_code == 200
    lock_again = client.post("/api/v1/vault/lock", headers={"Origin": ORIGIN})
    assert lock_again.status_code == 200
    assert lock_again.json()["locked"] is True
