"""Tests for v3.21.1 P0 Hotfix: Process-Isolated & Thread-Serialized PDFium Rendering.

100% synthetic data per SEC-01.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services import rag_preview
from app.services.rag_preview import get_pdf_page_count, render_document_thumbnail, render_pdf_page
from tests.conftest import init_and_get_csrf

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _make_synthetic_multipage_pdf(pages: int = 2) -> bytes:
    """Generate a minimal valid multi-page PDF entirely in memory using stdlib."""
    objects: list[bytes] = []
    # 1: Catalog, 2: Pages
    page_obj_nums = [3 + i * 2 for i in range(pages)]
    kids_str = " ".join(f"{n} 0 R" for n in page_obj_nums)
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {pages} >>\nendobj\n".encode("ascii"))
    for idx in range(pages):
        p_num = 3 + idx * 2
        c_num = p_num + 1
        stream = f"BT /F1 14 Tf 72 720 Td (Synthetic Page {idx + 1}) Tj ET\n".encode("ascii")
        objects.append(
            f"{p_num} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {c_num} 0 R >>\nendobj\n".encode("ascii")
        )
        objects.append(
            f"{c_num} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream\nendobj\n"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def test_pdfium_page_count_isolated_and_corrupt_fallback() -> None:
    """get_pdf_page_count runs via isolated worker and returns 0 on corrupt bytes without crashing."""
    pdf_bytes = _make_synthetic_multipage_pdf(pages=2)
    assert get_pdf_page_count(pdf_bytes) == 2
    assert get_pdf_page_count(b"not-a-valid-pdf-at-all") == 0


def test_pdfium_concurrent_stress_12_parallel_renders(tmp_path: Path) -> None:
    """12 simultaneous thumbnail + page renders via ThreadPoolExecutor all return valid PNGs with zero crashes."""
    pdf_bytes = _make_synthetic_multipage_pdf(pages=2)
    app = create_app(Settings(data_dir=tmp_path / "vault_pdf_stress", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("synthetic_statement.pdf", pdf_bytes, "application/pdf")},
            data={"category": "other"},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-pdf-stress")

        def _worker(i: int) -> bytes:
            with Session(app.state.vault_runtime.engine) as tdb:
                if i % 2 == 0:
                    png, mime = render_document_thumbnail(tdb, ctx, doc_id, max_width=240 + (i * 10))
                else:
                    png, mime = render_pdf_page(tdb, ctx, doc_id, page_num=(1 if i % 3 else 2), scale=1.0 + (i * 0.05))
                assert mime == "image/png"
                return png

        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(_worker, range(12)))

        assert len(results) == 12
        for png in results:
            assert png.startswith(PNG_MAGIC)
            assert len(png) > 100


def test_pdfium_broken_process_pool_returns_404_and_auto_respawns(tmp_path: Path) -> None:
    """Simulated BrokenProcessPool (worker SIGSEGV) returns clean 404 and auto-respawns for next valid request."""
    pdf_bytes = _make_synthetic_multipage_pdf(pages=2)
    app = create_app(Settings(data_dir=tmp_path / "vault_pdf_crash", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("recover.pdf", pdf_bytes, "application/pdf")},
            data={"category": "other"},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]

        # Inject a mock executor whose future raises BrokenProcessPool (simulating C-level SIGSEGV in worker)
        broken_fut = MagicMock()
        broken_fut.result.side_effect = BrokenProcessPool("Simulated worker SIGSEGV")
        fake_exec = MagicMock()
        fake_exec.submit.return_value = broken_fut

        with rag_preview._PDFIUM_LOCK:
            rag_preview._discard_pdfium_executor_unlocked()
            rag_preview._PDFIUM_EXECUTOR = fake_exec

        # Clear caches so request hits worker
        with rag_preview._CACHE_LOCK:
            rag_preview._THUMBNAIL_CACHE.clear()
            rag_preview._PDF_PAGE_CACHE.clear()

        res_crash = c.get(f"/api/v1/documents/{doc_id}/thumbnail?max_width=320")
        assert res_crash.status_code == 404
        assert fake_exec.shutdown.called

        # Subsequent valid request auto-respawns a fresh worker and succeeds with PNG bytes!
        res_ok = c.get(f"/api/v1/documents/{doc_id}/thumbnail?max_width=320")
        assert res_ok.status_code == 200
        assert res_ok.content.startswith(PNG_MAGIC)
