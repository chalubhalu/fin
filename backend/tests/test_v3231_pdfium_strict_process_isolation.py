"""Permanent QA Guardrail for v3.23.1 P0 Hotfix: Complete libpdfium.dylib Process Isolation.

100% synthetic data per SEC-01.
"""

from __future__ import annotations

import ast
import json
import sys
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import User, VaultDocument
from app.main import create_app
from app.services import ocr_service, rag_preview
from app.services.ocr_service import ocr_pdf_bytes
from app.services.rag_preview import ensure_tax_packet_parsed, get_pdf_page_count
from app.services.tax_packet_parser import TAX_PACKET_PARSER_VERSION
from tests.conftest import init_and_get_csrf

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _make_blank_scanned_pdf(pages: int = 1) -> bytes:
    """Minimal valid 0-text PDF (simulating a scanned document) built in memory."""
    objects: list[bytes] = []
    page_obj_nums = [3 + i * 2 for i in range(pages)]
    kids_str = " ".join(f"{n} 0 R" for n in page_obj_nums)
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {pages} >>\nendobj\n".encode("ascii"))
    for idx in range(pages):
        p_num = 3 + idx * 2
        c_num = p_num + 1
        objects.append(
            f"{p_num} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {c_num} 0 R >>\nendobj\n".encode("ascii")
        )
        objects.append(f"{c_num} 0 obj\n<< /Length 0 >>\nstream\n\nendstream\nendobj\n".encode("ascii"))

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


def test_static_ast_guardrail_zero_in_process_pdfium_or_to_image() -> None:
    """Permanent static guardrail: ZERO .to_image() anywhere in app/, ZERO pypdfium2 outside pdf_render_worker.py, ZERO top-level pypdfium2 in worker."""
    app_dir = Path(__file__).resolve().parents[1] / "app"
    worker_path = (app_dir / "services" / "pdf_render_worker.py").resolve()

    for py_file in sorted(app_dir.rglob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        assert ".to_image(" not in src, f"Forbidden pdfplumber .to_image() call found in {py_file}"

        tree = ast.parse(src, filename=str(py_file))
        resolved = py_file.resolve()

        if resolved != worker_path:
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith("pypdfium2"), f"Forbidden pypdfium2 import in {py_file}"
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert not mod.startswith("pypdfium2"), f"Forbidden pypdfium2 import in {py_file}"
        else:
            # Even inside pdf_render_worker.py, top-level module body MUST NOT import pypdfium2 or PIL
            for stmt in tree.body:
                if isinstance(stmt, ast.Import):
                    for alias in stmt.names:
                        assert not alias.name.startswith("pypdfium2"), "Top-level pypdfium2 import in pdf_render_worker.py"
                elif isinstance(stmt, ast.ImportFrom):
                    mod = stmt.module or ""
                    assert not mod.startswith("pypdfium2"), "Top-level pypdfium2 import in pdf_render_worker.py"
                    assert not mod.startswith("PIL"), "Top-level PIL import in pdf_render_worker.py"


def test_runtime_parent_process_never_loads_pypdfium2(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Running get_pdf_page_count, ocr_pdf_bytes, and ensure_tax_packet_parsed NEVER imports pypdfium2 into the parent process."""
    pdf_bytes = _make_blank_scanned_pdf(pages=1)
    monkeypatch.setattr(ocr_service, "ocr_image_bytes", lambda content, ext=".png": ("Synthetic OCR text", "mock"))

    assert get_pdf_page_count(pdf_bytes) == 1
    txt, eng = ocr_pdf_bytes(pdf_bytes, max_pages=1)
    assert txt == "Synthetic OCR text"
    assert eng == "mock"

    app = create_app(Settings(data_dir=tmp_path / "vault_iso", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com")
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            doc = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="scanned-tax",
                version_number=1,
                category="tax_returns",
                title="2025 Scanned Tax Return",
                document_date="2026-04-01",
                filename="2025_scanned.pdf",
                file_ext=".pdf",
                sha256="1" * 64,
                byte_size=len(pdf_bytes),
                visibility="household",
                structured_summary_json="{}",
                raw_text_char_count=0,
                raw_content=pdf_bytes,
            )
            db.add(doc)
            db.commit()
            pkt = ensure_tax_packet_parsed(db, doc, commit=True)
            assert pkt["parser_version"] == TAX_PACKET_PARSER_VERSION

    assert "pypdfium2" not in sys.modules


def test_broken_process_pool_resilience_for_ocr_and_thumbnails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Simulated worker SIGSEGV (BrokenProcessPool) degrades cleanly for ocr_pdf_bytes & thumbnails, then auto-recovers."""
    pdf_bytes = _make_blank_scanned_pdf(pages=1)
    monkeypatch.setattr(ocr_service, "ocr_image_bytes", lambda content, ext=".png": ("Recovered OCR", "mock"))

    def _inject_broken_pool() -> MagicMock:
        broken_fut = MagicMock()
        broken_fut.result.side_effect = BrokenProcessPool("Simulated child SIGSEGV")
        fake_exec = MagicMock()
        fake_exec.submit.return_value = broken_fut
        with rag_preview._PDFIUM_LOCK:
            rag_preview._discard_pdfium_executor_unlocked()
            rag_preview._PDFIUM_EXECUTOR = fake_exec
        return fake_exec

    # 1. ocr_pdf_bytes degrades cleanly to ("", "unavailable") and auto-recovers on next call
    fake_exec_1 = _inject_broken_pool()
    assert ocr_pdf_bytes(pdf_bytes, max_pages=1) == ("", "unavailable")
    assert fake_exec_1.shutdown.called
    assert ocr_pdf_bytes(pdf_bytes, max_pages=1) == ("Recovered OCR", "mock")

    # 2. render_document_thumbnail returns clean 404 on BrokenProcessPool and auto-recovers
    app = create_app(Settings(data_dir=tmp_path / "vault_recover", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("recover_iso.pdf", pdf_bytes, "application/pdf")},
            data={"category": "other"},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]

        with rag_preview._CACHE_LOCK:
            rag_preview._THUMBNAIL_CACHE.clear()
        fake_exec_2 = _inject_broken_pool()
        res_404 = c.get(f"/api/v1/documents/{doc_id}/thumbnail?max_width=320")
        assert res_404.status_code == 404
        assert fake_exec_2.shutdown.called

        res_ok = c.get(f"/api/v1/documents/{doc_id}/thumbnail?max_width=320")
        assert res_ok.status_code == 200
        assert res_ok.content.startswith(PNG_MAGIC)


def test_ensure_tax_packet_parsed_cache_idempotency_empty_subdocs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ensure_tax_packet_parsed respects cached parser_version >= current even when sub_documents == [] without re-extracting."""
    app = create_app(Settings(data_dir=tmp_path / "vault_cache_idem", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com")
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            cached_summary = {
                "tax_year": 2025,
                "tax_packet": {
                    "parser_version": TAX_PACKET_PARSER_VERSION,
                    "tax_year": 2025,
                    "page_count": 1,
                    "actuals": {},
                    "sub_documents": [],
                    "insights": [],
                },
            }
            doc = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="empty-subdocs-tax",
                version_number=1,
                category="tax_returns",
                title="2025 Empty Subdocs Tax",
                document_date="2026-04-01",
                filename="2025_empty.pdf",
                file_ext=".pdf",
                sha256="2" * 64,
                byte_size=100,
                visibility="household",
                structured_summary_json=json.dumps(cached_summary),
                raw_text_char_count=0,
                raw_content=_make_blank_scanned_pdf(pages=1),
            )
            db.add(doc)
            db.commit()

            def _should_not_run(*args, **kwargs):
                raise AssertionError("extract_document_text should NOT be called on cached v4 packet!")

            monkeypatch.setattr(rag_preview, "extract_document_text", _should_not_run)
            out = ensure_tax_packet_parsed(db, doc, commit=True)
            assert out["parser_version"] == TAX_PACKET_PARSER_VERSION
            assert out["sub_documents"] == []


def test_watchdog_endpoint_and_rsi_check_27(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """GET /api/v1/system/watchdog and RSI Check #27 verify live PDFium isolation, crash-loop warn, and telemetry."""
    from datetime import datetime, UTC
    from app.db.repository import ViewerContext
    from app.services.finance_audit_service import run_first_principles_audit

    missing_state = tmp_path / "missing_watchdog.json"
    monkeypatch.setenv("FIN_WATCHDOG_STATE_PATH", str(missing_state))
    monkeypatch.setenv("FIN_ACCOUNT_QA_STATE_PATH", str(tmp_path / "missing_account_qa.json"))

    app = create_app(Settings(data_dir=tmp_path / "vault_wd", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com")

        # 1. Unsupervised default
        r1 = c.get("/api/v1/system/watchdog")
        assert r1.status_code == 200
        assert r1.json() == {"supervised": False, "in_process_pdfium_loaded": False, "last_account_qa": None}

        # 2. Mocked healthy supervised telemetry
        state_file = tmp_path / "watchdog.json"
        state_file.write_text(
            json.dumps(
                {
                    "supervised": True,
                    "watchdog_pid": 12345,
                    "server_pid": 12346,
                    "host": "0.0.0.0",
                    "port": 8420,
                    "started_at": datetime.now(UTC).isoformat(),
                    "last_heartbeat_at": datetime.now(UTC).isoformat(),
                    "healthy": True,
                    "last_probe_ms": 4,
                    "restart_count": 1,
                    "restarts_last_hour": 1,
                    "last_exit_code": 139,
                    "ollama_healthy": True,
                    "recent_events": [],
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("FIN_WATCHDOG_STATE_PATH", str(state_file))
        r2 = c.get("/api/v1/system/watchdog")
        assert r2.status_code == 200
        body2 = r2.json()
        assert body2["supervised"] is True
        assert body2["in_process_pdfium_loaded"] is False
        assert isinstance(body2["heartbeat_age_seconds"], float)

        # 3. RSI Check #27 passes on clean runtime, warns on crash loop, fails on in-process pypdfium2
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-wd")

            audit_ok = run_first_principles_audit(db, ctx, scope="household")
            assert audit_ok["total_checks"] == 27
            chk27 = next(ch for ch in audit_ok["checks"] if ch["id"] == "process_isolation_and_watchdog_invariants")
            assert chk27["status"] == "pass"

            # Crash loop warning (> 3 restarts in last hour)
            state_file.write_text(
                json.dumps(
                    {
                        "supervised": True,
                        "last_heartbeat_at": datetime.now(UTC).isoformat(),
                        "restarts_last_hour": 5,
                    }
                ),
                encoding="utf-8",
            )
            audit_warn = run_first_principles_audit(db, ctx, scope="household")
            chk27_warn = next(ch for ch in audit_warn["checks"] if ch["id"] == "process_isolation_and_watchdog_invariants")
            assert chk27_warn["status"] == "warn"
            assert "WATCHDOG_CRASH_LOOP" in chk27_warn["detail"]

            # Simulated in-process pypdfium2 -> FAIL
            monkeypatch.setitem(sys.modules, "pypdfium2", MagicMock())
            audit_fail = run_first_principles_audit(db, ctx, scope="household")
            chk27_fail = next(ch for ch in audit_fail["checks"] if ch["id"] == "process_isolation_and_watchdog_invariants")
            assert chk27_fail["status"] == "fail"
            assert "IN_PROCESS_PDFIUM_LOADED" in chk27_fail["detail"]


def test_fin_watchdog_script_backoff_atomic_write_and_crash_recovery(tmp_path: Path) -> None:
    """Unit tests for scripts/fin_watchdog.py backoff schedule, atomic JSON write, 1h restart window, and crash recovery."""
    import importlib.util

    script_path = Path(__file__).resolve().parents[2] / "scripts" / "fin_watchdog.py"
    spec = importlib.util.spec_from_file_location("fin_watchdog", script_path)
    assert spec is not None and spec.loader is not None
    wd_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wd_mod)

    # Exponential backoff: 1 -> 2 -> 5 -> 10 -> 30 (capped at 30)
    assert [wd_mod.compute_backoff_seconds(i) for i in (1, 2, 3, 4, 5, 6)] == [1, 2, 5, 10, 30, 30]

    # 1-hour restart window
    now_ts = 10_000.0
    assert wd_mod.count_restarts_last_hour([now_ts - 4000.0, now_ts - 120.0, now_ts - 5.0], now_ts) == 2

    # Atomic state write + crash recovery tracking
    state_path = tmp_path / "wd_state.json"
    wd = wd_mod.FinWatchdog(
        host="127.0.0.1",
        port=8420,
        interval=15.0,
        watch_ollama=False,
        state_path=state_path,
    )
    d1 = wd.handle_child_exit(139, now_ts=now_ts)
    d2 = wd.handle_child_exit(139, now_ts=now_ts + 2.0)
    assert d1 == 1
    assert d2 == 2
    assert wd.restart_count == 2
    assert wd.last_exit_code == 139
    assert state_path.exists()
    persisted = json.loads(state_path.read_text(encoding="utf-8"))
    assert persisted["supervised"] is True
    assert persisted["restart_count"] == 2
    assert persisted["last_exit_code"] == 139
    assert len(persisted["recent_events"]) == 2
