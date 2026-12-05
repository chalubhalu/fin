"""v0.14.0 tests: Encrypted Document Vault, dated version history, user notes/directives, couple isolation, auto-indexing, local BM25 RAG, and lock/SPA hygiene."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.config import Settings
from app.db.engine import create_sqlcipher_engine
from app.db.migrate import ensure_schema
from app.db.models import Base
from app.main import create_app
from app.services.llm_provider import llm_manager
from app.services.pdf_parser import MAX_PDF_BYTES
from tests.conftest import init_and_get_csrf


@pytest.fixture(autouse=True)
def _disable_live_ollama_for_deterministic_rag(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep v0.14 BM25 RAG tests deterministic even when a live local Ollama server is running."""
    monkeypatch.setattr(llm_manager, "generate_rag_answer", lambda **_kwargs: None)
    monkeypatch.setattr(llm_manager, "generate_chat_answer", lambda **_kwargs: None)


def _build_pdf(lines: list[str], *, pages: int = 1) -> bytes:
    """Build a minimal synthetic multi-page PDF entirely in memory (SEC-01)."""
    text_ops = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
    for idx, line in enumerate(lines):
        esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_ops.append(f"({esc}) Tj" if idx == 0 else f"T* ({esc}) Tj")
    text_ops.append("ET")
    stream_bytes = "\n".join(text_ops).encode("latin-1")

    # Object 1: Catalog, Object 2: Pages, Object 3: Font, Object 4: Content stream
    # Objects 5..(4+pages): Page objects
    page_ids = [5 + i for i in range(pages)]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)

    objs: list[bytes] = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        f"2 0 obj << /Type /Pages /Kids [{kids_str}] /Count {pages} >> endobj\n".encode("latin-1"),
        b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1") + stream_bytes + b"\nendstream endobj\n",
    ]
    for pid in page_ids:
        objs.append(
            f"{pid} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 3 0 R >> >> >> endobj\n".encode("latin-1")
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


def test_document_vault_versions_notes_rag_and_advisor(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "doc_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # 1. Upload hardening: reject invalid PDF magic bytes (422)
        bad_magic = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "tax_returns"},
            files={"file": ("bad.pdf", b"NOT_A_PDF", "application/pdf")},
        )
        assert bad_magic.status_code == 422

        # 2. Multi-page PDFs (> 25 pages) are accepted cleanly
        long_pdf = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "tax_returns", "title": "Long Return 26p"},
            files={"file": ("long.pdf", _build_pdf(["Page content"], pages=26), "application/pdf")},
        )
        assert long_pdf.status_code == 201
        assert c.delete(f"/api/v1/documents/{long_pdf.json()['id']}", headers={"X-CSRF-Token": csrf}).status_code == 200

        # 3. Upload hardening: reject > 10 MB payload (413)
        oversized = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other"},
            files={"file": ("huge.txt", b"a" * (MAX_PDF_BYTES + 10), "text/plain")},
        )
        assert oversized.status_code == 413

        # 4. Upload hardening: reject unsupported extension (422)
        bad_ext = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "other"},
            files={"file": ("script.exe", b"MZ...", "application/octet-stream")},
        )
        assert bad_ext.status_code == 422

        # 5. Upload v1 (with initial note) and v2 in same series -> monotonic version_number
        v1 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={
                "category": "tax_returns",
                "title": "CA 540 Tax Return",
                "series_key": "ca-540-2025",
                "document_date": "2026-04-01",
                "note_text": "Initial filing draft before K-1 arrived.",
                "directive_tag": "general",
            },
            files={"file": ("ca540_v1.txt", b"Federal AGI 250000 CA Tax Paid 18000", "text/plain")},
        )
        assert v1.status_code == 201
        d1 = v1.json()
        assert d1["version_number"] == 1
        assert d1["notes_count"] == 1

        v2 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={
                "category": "tax_returns",
                "title": "CA 540 Tax Return Amended",
                "series_key": "ca-540-2025",
                "document_date": "2026-04-15",
            },
            files={
                "file": (
                    "ca540_v2.pdf",
                    _build_pdf(["CA 540 Amended", "Prior Year Tax Paid 21500", "Safe Harbor Cleared"]),
                    "application/pdf",
                )
            },
        )
        assert v2.status_code == 201
        d2 = v2.json()
        assert d2["version_number"] == 2
        assert d2["raw_text_char_count"] > 0

        # 6. Add user note with tax_hint directive -> immediately indexed in BM25
        note_res = c.post(
            f"/api/v1/documents/{d2['id']}/notes",
            headers={"X-CSRF-Token": csrf},
            json={"note_text": "Includes GSU vest adjustment; use $21,500 for prior year safe harbor.", "directive_tag": "tax_hint"},
        )
        assert note_res.status_code == 201
        note_id = note_res.json()["id"]

        # 7. Local BM25 RAG ask boosts user_note & returns exact citation fields
        ask = c.post(
            "/api/v1/documents/ask",
            headers={"X-CSRF-Token": csrf},
            json={"query": "GSU vest adjustment prior year safe harbor", "scope": "household", "top_k": 5},
        )
        assert ask.status_code == 200
        ask_body = ask.json()
        assert len(ask_body["citations"]) >= 1
        top_cit = ask_body["citations"][0]
        assert top_cit["is_user_note"] is True
        assert top_cit["document_id"] == d2["id"]
        assert top_cit["version_number"] == 2
        assert top_cit["category"] == "tax_returns"
        assert "GSU vest" in ask_body["answer"]

        # 8. Search endpoint
        srch = c.get("/api/v1/documents/search?q=safe+harbor&scope=household")
        assert srch.status_code == 200
        assert len(srch.json()["citations"]) >= 1

        # 9. Advisor surfaces active document directive note with matching pillar
        adv = c.get("/api/v1/advisor/recommendations?scope=household").json()
        doc_rec = next((r for r in adv["recommendations"] if r["id"] == "documents-user-directives"), None)
        assert doc_rec is not None
        assert doc_rec["pillar"] == "tax"

        # 10. Auto-registration from Tax paystub PDF ingest
        ing = c.post(
            "/api/v1/tax/paystubs/ingest",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("synthetic_stub.pdf", _build_pdf(["Acme Corp", "YTD Gross: $245,000.00"]), "application/pdf")},
        )
        assert ing.status_code == 201
        paystub_docs = c.get("/api/v1/documents?scope=household&category=paystubs_w2").json()["documents"]
        assert len(paystub_docs) == 1

        # 11. Auto-registration from Portfolio statement PDF ingest
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Fidelity Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 15000000,
                "visibility": "household",
            },
        ).json()
        port_ing = c.post(
            "/api/v1/portfolio/documents/ingest",
            headers={"X-CSRF-Token": csrf},
            data={
                "account_id": acc["id"],
                "period_start": "2026-09-01",
                "period_end": "2026-09-30",
                "beginning_value_minor": "14000000",
                "ending_value_minor": "15000000",
                "net_contributions_minor": "500000",
            },
            files={
                "file": (
                    "fidelity_sept.pdf",
                    _build_pdf(["Fidelity Statement", "Beginning Value $140,000.00", "Ending Value $150,000.00"]),
                    "application/pdf",
                )
            },
        )
        assert port_ing.status_code == 201
        port_docs = c.get("/api/v1/documents?scope=household&category=portfolio_statements").json()["documents"]
        assert len(port_docs) == 1

        # 12. Delete note removes its user_note chunk; delete document cascades & removes from RAG
        del_n = c.delete(f"/api/v1/documents/{d2['id']}/notes/{note_id}", headers={"X-CSRF-Token": csrf})
        assert del_n.status_code == 200
        after_note_del = c.post(
            "/api/v1/documents/ask",
            headers={"X-CSRF-Token": csrf},
            json={"query": "GSU vest adjustment", "scope": "household"},
        ).json()
        assert after_note_del["citations"] == []

        del_d = c.delete(f"/api/v1/documents/{d2['id']}", headers={"X-CSRF-Token": csrf})
        assert del_d.status_code == 200
        after_doc_del = c.post(
            "/api/v1/documents/ask",
            headers={"X-CSRF-Token": csrf},
            json={"query": "Safe Harbor Cleared", "scope": "household"},
        ).json()
        assert after_doc_del["citations"] == []


def test_private_document_isolation_between_partners(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "iso_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Enroll partner Sam
        m_res = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "display_name": "Sam",
                "email": "sam@example.com",
                "passphrase": "sam-passphrase-123",
                "role": "partner",
            },
        )
        assert m_res.status_code == 201
        sam_id = m_res.json()["member"]["id"]

        # Alex uploads a PRIVATE document (with directive note) and a HOUSEHOLD document
        priv = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf_a},
            data={
                "category": "other",
                "title": "Alex Secret Bonus Memo",
                "visibility": "private",
                "note_text": "Confidential forecast_hint for unicorn liquidity.",
                "directive_tag": "forecast_hint",
            },
            files={"file": ("secret.txt", b"Confidential unicorn equity grant 999000", "text/plain")},
        )
        assert priv.status_code == 201
        priv_id = priv.json()["id"]

        pub = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf_a},
            data={"category": "insurance_benefits", "title": "Family Health Policy", "visibility": "household"},
            files={"file": ("health.txt", b"Family PPO deductible 3000", "text/plain")},
        )
        assert pub.status_code == 201
        pub_id = pub.json()["id"]

        alex_note = c.post(
            f"/api/v1/documents/{pub_id}/notes",
            headers={"X-CSRF-Token": csrf_a},
            json={"note_text": "Alex household note on PPO deductible", "directive_tag": "general"},
        )
        assert alex_note.status_code == 201
        alex_note_id = alex_note.json()["id"]

        # Lock and unlock as Sam
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        sam_unlock = c.post(
            "/api/v1/vault/unlock",
            json={"user_id": sam_id, "passphrase": "sam-passphrase-123"},
        )
        assert sam_unlock.status_code == 200
        csrf_b = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # Sam sees Family Health Policy, NOT Alex Secret Bonus Memo
        sam_docs = c.get("/api/v1/documents?scope=household").json()["documents"]
        assert [d["title"] for d in sam_docs] == ["Family Health Policy"]

        # Sam's RAG search for unicorn returns 0 citations
        sam_ask = c.post(
            "/api/v1/documents/ask",
            headers={"X-CSRF-Token": csrf_b},
            json={"query": "unicorn equity grant", "scope": "household"},
        ).json()
        assert sam_ask["citations"] == []

        # Advisor for Sam MUST NOT leak Alex's private document directive
        sam_adv = c.get("/api/v1/advisor/recommendations?scope=household").json()
        assert not any(r["id"] == "documents-user-directives" for r in sam_adv["recommendations"])

        # Sam gets 404 trying to touch Alex's private doc
        assert c.delete(f"/api/v1/documents/{priv_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 404

        # Sam cannot delete Alex's household document (403 SEC-26)
        assert c.delete(f"/api/v1/documents/{pub_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 403

        # Sam cannot delete Alex's note on Alex's household document (403)
        assert c.delete(f"/api/v1/documents/{pub_id}/notes/{alex_note_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 403

        # Sam CAN add and delete Sam's own note on Alex's household document
        sam_note = c.post(
            f"/api/v1/documents/{pub_id}/notes",
            headers={"X-CSRF-Token": csrf_b},
            json={"note_text": "Sam confirmed dental coverage is included.", "directive_tag": "cashflow_hint"},
        )
        assert sam_note.status_code == 201
        sam_note_id = sam_note.json()["id"]
        assert c.delete(f"/api/v1/documents/{pub_id}/notes/{sam_note_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 200


def test_idempotent_lock_and_v014_schema_migration(tmp_path: Path) -> None:
    # 1. ensure_schema creates vault_documents, document_notes, document_chunks on upgraded vaults
    engine = create_sqlcipher_engine(tmp_path / "upgrade.sqlcipher", b"\x02" * 32)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS document_chunks"))
        conn.execute(text("DROP TABLE IF EXISTS document_notes"))
        conn.execute(text("DROP TABLE IF EXISTS vault_documents"))
    ensure_schema(engine)
    insp = inspect(engine)
    assert insp.has_table("vault_documents")
    assert insp.has_table("document_notes")
    assert insp.has_table("document_chunks")

    # 2. POST /api/v1/vault/lock is idempotent when already locked or session expired
    settings = Settings(data_dir=tmp_path / "lock_hygiene", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        # First lock succeeds
        r1 = c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})
        assert r1.status_code == 200
        assert r1.json() == {"locked": True}
        # Second lock when already locked returns 200 idempotently instead of 401
        r2 = c.post("/api/v1/vault/lock")
        assert r2.status_code == 200
        assert r2.json() == {"locked": True}

        # Unlock, clear cookie (simulating expired/missing session), lock returns 200 idempotently
        c.post("/api/v1/vault/unlock", json={"email": "alex@example.com", "passphrase": "alex-passphrase-123"})
        c.cookies.clear()
        r3 = c.post("/api/v1/vault/lock")
        assert r3.status_code == 200
        assert r3.json() == {"locked": True}

        # Unknown /api/v1/* route returns JSON 404 (never HTML)
        missing = c.get("/api/v1/does-not-exist")
        assert missing.status_code == 404
        assert missing.headers["content-type"].startswith("application/json")
