"""Encrypted Document Vault preview, raw content, tax-packet sub-docs & re-analysis (v3.7.0)."""
from __future__ import annotations

import atexit
from collections import OrderedDict
from collections.abc import Callable
import concurrent.futures
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
import io
import json
import multiprocessing
import threading
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.db.models import Account, AuditLog, DocumentChunk, DocumentNote, User, VaultDocument
from app.db.repository import ScopeType, ViewerContext
from app.errors import ApiError
from app.services.rag_search import (
    term_freq_json as _term_freq_json,
)

from app.services.rag_documents import (
    _document_dto,
    _scoped_documents_stmt,
    classify_document_category,
    extract_document_text,
    get_visible_document_or_404,
)

def index_tax_packet_subdocs(
    db: Session,
    household_id: str,
    doc_id: str,
    packet: dict[str, Any],
) -> None:
    """Index one BM25 DocumentChunk per sub-document in a tax packet."""
    for old_c in db.scalars(
        select(DocumentChunk).where(
            and_(DocumentChunk.document_id == doc_id, DocumentChunk.source_type == "sub_document")
        )
    ):
        db.delete(old_c)
    db.flush()

    max_idx = db.scalar(select(func.max(DocumentChunk.chunk_index)).where(DocumentChunk.document_id == doc_id)) or 0
    next_idx = int(max_idx) + 1
    for sub in packet.get("sub_documents", []):
        body = sub.get("full_text") or sub.get("excerpt") or ""
        chunk_text = f"{sub.get('title', '')} ({sub.get('citation_label', '')}): {body}".strip()
        tf_json, tok_cnt = _term_freq_json(chunk_text)
        if tok_cnt <= 0:
            continue
        db.add(
            DocumentChunk(
                document_id=doc_id,
                household_id=household_id,
                chunk_index=next_idx,
                source_type="sub_document",
                section_label=str(sub.get("citation_label") or sub.get("form_type") or "Sub-Document")[:120],
                content=chunk_text,
                term_freq_json=tf_json,
                token_count=tok_cnt,
            )
        )
        next_idx += 1


def ensure_tax_packet_parsed(
    db: Session,
    doc: VaultDocument,
    *,
    commit: bool = True,
) -> dict[str, Any]:
    """Return cached tax_packet or lazily parse/upgrade, cache in structured_summary_json, and index sub-docs."""
    from app.db.models import TaxProfile
    from app.services.tax_packet_parser import TAX_PACKET_PARSER_VERSION, parse_tax_packet, strip_subdoc_full_text

    existing = json.loads(doc.structured_summary_json) if doc.structured_summary_json else {}
    if not isinstance(existing, dict):
        existing = {}
    cached = existing.get("tax_packet")
    if (
        isinstance(cached, dict)
        and int(cached.get("parser_version") or 1) >= TAX_PACKET_PARSER_VERSION
        and isinstance(cached.get("sub_documents"), list)
    ):
        return cached

    content_bytes = bytes(doc.raw_content) if doc.raw_content else None
    extracted_text = "\n".join(
        c.content
        for c in db.scalars(
            select(DocumentChunk)
            .where(and_(DocumentChunk.document_id == doc.id, DocumentChunk.source_type == "document_text"))
            .order_by(DocumentChunk.chunk_index.asc())
        )
    )
    if not extracted_text and content_bytes:
        try:
            extracted_text = extract_document_text(doc.filename, content_bytes)
        except Exception:
            extracted_text = ""
    pkt = parse_tax_packet(doc.filename, content_bytes, extracted_text, document_title=doc.title)
    stripped = strip_subdoc_full_text(pkt)
    existing["tax_year"] = pkt["tax_year"]
    existing["tax_packet"] = stripped
    doc.structured_summary_json = json.dumps(existing)
    index_tax_packet_subdocs(db, doc.household_id, doc.id, pkt)

    # Sync TaxProfile(tax_year=filing_year + 1) prior-year safe harbors on parse/upgrade
    actuals = pkt.get("actuals") or {}
    fed_tax = int(actuals.get("fed_total_tax_minor") or 0)
    ca_tax = int(actuals.get("ca_total_tax_minor") or 0)
    if fed_tax > 0 or ca_tax > 0:
        next_yr = int(pkt["tax_year"]) + 1
        prof_next = db.scalar(
            select(TaxProfile).where(and_(TaxProfile.household_id == doc.household_id, TaxProfile.tax_year == next_yr))
        )
        if prof_next is None:
            from app.services.tax_service import get_or_create_tax_profile

            prof_next = get_or_create_tax_profile(db, doc.household_id, next_yr, commit=False)
        if fed_tax > 0:
            prof_next.prior_year_fed_tax_minor = fed_tax
        if ca_tax > 0 and (fed_tax == 0 or ca_tax != fed_tax):
            prof_next.prior_year_ca_tax_minor = ca_tax
        elif ca_tax == 0 and fed_tax > 0 and int(prof_next.prior_year_ca_tax_minor or 0) == fed_tax:
            prof_next.prior_year_ca_tax_minor = 0

    if commit:
        db.commit()
    return stripped


def get_document_sub_documents(db: Session, ctx: ViewerContext, doc_id: str) -> dict[str, Any]:
    """Return identified sub-documents, actuals, and citation-backed insights for a VaultDocument."""
    doc = get_visible_document_or_404(db, ctx, doc_id)
    pkt = ensure_tax_packet_parsed(db, doc, commit=True)
    return {
        "document_id": doc.id,
        "title": doc.title,
        "tax_year": pkt.get("tax_year"),
        "page_count": pkt.get("page_count", 0),
        "actuals": pkt.get("actuals", {}),
        "sub_documents": pkt.get("sub_documents", []),
        "insights": pkt.get("insights", []),
    }


def _mime_type_for_ext(file_ext: str) -> str:
    ext = (file_ext or "").lower()
    if ext == ".pdf":
        return "application/pdf"
    if ext == ".csv":
        return "text/csv; charset=utf-8"
    if ext == ".tsv":
        return "text/tab-separated-values; charset=utf-8"
    if ext == ".xlsx":
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if ext == ".docx":
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if ext == ".json":
        return "application/json"
    if ext in (".html", ".htm"):
        return "text/html; charset=utf-8"
    if ext == ".png":
        return "image/png"
    if ext in (".jpg", ".jpeg"):
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    if ext == ".gif":
        return "image/gif"
    if ext == ".heic":
        return "image/heic"
    if ext == ".tiff":
        return "image/tiff"
    if ext == ".bmp":
        return "image/bmp"
    return "text/plain; charset=utf-8"


_THUMBNAIL_CACHE: OrderedDict[tuple[Any, ...], bytes] = OrderedDict()
_THUMBNAIL_CACHE_MAX = 64
_PDF_PAGE_CACHE: OrderedDict[tuple[Any, ...], bytes] = OrderedDict()
_PDF_PAGE_CACHE_MAX = 48
_CACHE_LOCK = threading.Lock()
_RASTER_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff", ".heic"}

_PDFIUM_LOCK = threading.Lock()
_PDFIUM_EXECUTOR: ProcessPoolExecutor | None = None


def _discard_pdfium_executor_unlocked() -> None:
    global _PDFIUM_EXECUTOR
    ex = _PDFIUM_EXECUTOR
    _PDFIUM_EXECUTOR = None
    if ex is not None:
        try:
            ex.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass


def _shutdown_pdfium_executor() -> None:
    with _PDFIUM_LOCK:
        _discard_pdfium_executor_unlocked()


atexit.register(_shutdown_pdfium_executor)


def _run_pdfium_isolated[T](fn: Callable[..., T], *args: Any, timeout: float = 15.0) -> T:
    """Execute a PDFium worker function in a serialized, spawn-isolated single-worker process."""
    global _PDFIUM_EXECUTOR
    with _PDFIUM_LOCK:
        if _PDFIUM_EXECUTOR is None:
            _PDFIUM_EXECUTOR = ProcessPoolExecutor(
                max_workers=1,
                mp_context=multiprocessing.get_context("spawn"),
            )
        try:
            fut = _PDFIUM_EXECUTOR.submit(fn, *args)
            return fut.result(timeout=timeout)
        except (BrokenProcessPool, concurrent.futures.TimeoutError, TimeoutError):
            _discard_pdfium_executor_unlocked()
            raise
        except Exception:
            if _PDFIUM_EXECUTOR is not None and getattr(_PDFIUM_EXECUTOR, "_broken", False):
                _discard_pdfium_executor_unlocked()
            raise


def _lru_get(cache: OrderedDict[tuple[Any, ...], bytes], key: tuple[Any, ...]) -> bytes | None:
    with _CACHE_LOCK:
        val = cache.get(key)
        if val is not None:
            cache.move_to_end(key)
        return val


def _lru_put(cache: OrderedDict[tuple[Any, ...], bytes], key: tuple[Any, ...], val: bytes, max_size: int) -> None:
    with _CACHE_LOCK:
        cache[key] = val
        cache.move_to_end(key)
        while len(cache) > max_size:
            cache.popitem(last=False)


def get_pdf_page_count(raw_bytes: bytes) -> int:
    """Return 1-based page count for a PDF using the process-isolated PDFium worker (returns 0 on failure)."""
    from app.services.pdf_render_worker import pdfium_page_count

    try:
        return int(_run_pdfium_isolated(pdfium_page_count, raw_bytes))
    except Exception:
        return 0


def render_document_thumbnail(
    db: Session,
    ctx: ViewerContext,
    doc_id: str,
    *,
    max_width: int = 640,
) -> tuple[bytes, str]:
    """Render a local PNG thumbnail for a visible PDF or image VaultDocument."""
    doc = get_visible_document_or_404(db, ctx, doc_id)
    if doc.raw_content is None:
        raise ApiError("NOT_FOUND", "Raw document file not stored for this document.", status_code=404)

    clamped_w = max(160, min(1200, int(max_width)))
    cache_key = (doc.id, doc.byte_size, doc.created_at, clamped_w)
    cached = _lru_get(_THUMBNAIL_CACHE, cache_key)
    if cached is not None:
        return cached, "image/png"

    ext = (doc.file_ext or "").lower()
    raw_bytes = bytes(doc.raw_content)

    try:
        if ext == ".pdf":
            from app.services.pdf_render_worker import pdfium_render_thumbnail

            png_bytes = _run_pdfium_isolated(pdfium_render_thumbnail, raw_bytes, clamped_w)
        elif ext in _RASTER_IMAGE_EXTS:
            from PIL import Image

            pil_img = Image.open(io.BytesIO(raw_bytes))
            if pil_img.mode not in ("RGB", "RGBA"):
                pil_img = pil_img.convert("RGB")
            if pil_img.width > clamped_w:
                ratio = clamped_w / float(pil_img.width)
                pil_img = pil_img.resize(
                    (clamped_w, max(1, int(round(pil_img.height * ratio)))),
                    Image.Resampling.LANCZOS,
                )
            out_buf = io.BytesIO()
            pil_img.save(out_buf, format="PNG", optimize=True)
            png_bytes = out_buf.getvalue()
        else:
            raise ApiError("NOT_FOUND", f"Thumbnail preview unsupported for {ext or 'unknown'}.", status_code=404)
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError("NOT_FOUND", "Unable to render PDF preview.", status_code=404) from exc

    _lru_put(_THUMBNAIL_CACHE, cache_key, png_bytes, _THUMBNAIL_CACHE_MAX)
    return png_bytes, "image/png"


def render_pdf_page(
    db: Session,
    ctx: ViewerContext,
    doc_id: str,
    page_num: int,
    *,
    scale: float = 1.75,
) -> tuple[bytes, str]:
    """Render a 1-indexed PDF page to PNG bytes (clamped scale & <= 1800px width) with bounded LRU caching."""
    doc = get_visible_document_or_404(db, ctx, doc_id)
    if doc.raw_content is None or (doc.file_ext or "").lower() != ".pdf":
        raise ApiError("NOT_FOUND", "PDF raw content not available for this document.", status_code=404)
    if page_num < 1:
        raise ApiError("NOT_FOUND", "Page number must be >= 1.", status_code=404)

    clamped_scale = round(max(0.75, min(2.5, float(scale))), 2)
    cache_key = (doc.id, doc.byte_size, doc.created_at, int(page_num), clamped_scale)
    cached = _lru_get(_PDF_PAGE_CACHE, cache_key)
    if cached is not None:
        return cached, "image/png"

    raw_bytes = bytes(doc.raw_content)
    try:
        from app.services.pdf_render_worker import pdfium_render_page

        png_bytes = _run_pdfium_isolated(pdfium_render_page, raw_bytes, int(page_num), clamped_scale)
        if png_bytes is None:
            raise ApiError("NOT_FOUND", f"Page {page_num} out of range.", status_code=404)
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError("NOT_FOUND", "Unable to render PDF preview.", status_code=404) from exc

    _lru_put(_PDF_PAGE_CACHE, cache_key, png_bytes, _PDF_PAGE_CACHE_MAX)
    return png_bytes, "image/png"


def get_document_preview(db: Session, ctx: ViewerContext, doc_id: str) -> dict[str, Any]:
    """Return scoped document metadata, notes, structured summary, and ordered chunks."""
    doc = get_visible_document_or_404(db, ctx, doc_id)
    notes = list(
        db.scalars(
            select(DocumentNote).where(DocumentNote.document_id == doc.id).order_by(DocumentNote.created_at.desc())
        )
    )
    chunks = list(
        db.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == doc.id).order_by(DocumentChunk.chunk_index.asc())
        )
    )
    users_map = {
        u.id: u.display_name
        for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
    }
    doc_dto = _document_dto(doc, notes, users_map)
    page_count: int | None = None
    if (doc.file_ext or "").lower() == ".pdf" and doc.raw_content is not None:
        try:
            page_count = get_pdf_page_count(bytes(doc.raw_content))
        except Exception:
            page_count = None
    sheets: list[dict[str, Any]] = []
    if (doc.file_ext or "").lower() == ".xlsx" and doc.raw_content is not None:
        try:
            from app.services.xlsx_parser import extract_xlsx_structured_sheets

            structured_sheets = extract_xlsx_structured_sheets(bytes(doc.raw_content))
            sheets = [
                {
                    "name": str(s["name"]),
                    "banners": list(s.get("banners") or []),
                    "rows": list(s.get("rows") or [])[:250],
                    "total_rows": int(s.get("total_rows") or 0),
                    "col_count": int(s.get("col_count") or 0),
                }
                for s in structured_sheets
            ]
        except Exception:
            sheets = []
    return {
        "id": doc_dto["id"],
        "title": doc_dto["title"],
        "category": doc_dto["category"],
        "document_date": doc_dto["document_date"],
        "version_number": doc_dto["version_number"],
        "filename": doc_dto["filename"],
        "file_ext": doc_dto["file_ext"],
        "byte_size": doc_dto["byte_size"],
        "visibility": doc_dto["visibility"],
        "document": doc_dto,
        "has_raw_file": doc.raw_content is not None,
        "page_count": page_count,
        "mime_type": _mime_type_for_ext(doc.file_ext),
        "structured_summary": doc_dto["structured_summary"],
        "notes": doc_dto["notes"],
        "sheets": sheets,
        "chunks": [
            {
                "id": c.id,
                "chunk_index": c.chunk_index,
                "source_type": c.source_type,
                "section_label": c.section_label,
                "content": c.content,
            }
            for c in chunks
        ],
    }


def get_document_content(db: Session, ctx: ViewerContext, doc_id: str) -> tuple[bytes, str, str]:
    """Return (raw_bytes, mime_type, filename) for a visible document, or raise 404."""
    doc = get_visible_document_or_404(db, ctx, doc_id)
    if doc.raw_content is None:
        raise ApiError("NOT_FOUND", "Raw document file not stored for this document.", status_code=404)
    return bytes(doc.raw_content), _mime_type_for_ext(doc.file_ext), doc.filename


def reanalyze_documents(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: ScopeType = "household",
    only_unrouted: bool = False,
    doc_id: str | None = None,
) -> dict[str, Any]:
    """Re-extract and route existing VaultDocuments into Tax, Cashflow, Portfolio, Transactions, and Forecast."""
    from app.services.document_pipeline import route_uploaded_document

    if doc_id is not None:
        docs = [get_visible_document_or_404(db, ctx, doc_id)]
    else:
        docs = list(
            db.scalars(
                _scoped_documents_stmt(ctx, scope).order_by(
                    VaultDocument.document_date.asc(),
                    VaultDocument.version_number.asc(),
                    VaultDocument.created_at.asc(),
                )
            )
        )

    routed_counts = {"tax": 0, "cashflow": 0, "portfolio": 0, "transactions": 0, "forecast": 0}
    results: list[dict[str, Any]] = []
    updated = 0

    for doc in docs:
        existing_summary = json.loads(doc.structured_summary_json) if doc.structured_summary_json else {}
        if not isinstance(existing_summary, dict):
            existing_summary = {}
        existing_pipeline = existing_summary.get("_pipeline") or {}
        existing_targets = existing_pipeline.get("routed_targets", [])
        if only_unrouted and len(existing_targets) > 1:
            continue

        try:
            if doc.raw_content:
                content_bytes = bytes(doc.raw_content)
                try:
                    extracted_text = extract_document_text(doc.filename, content_bytes)
                except Exception:
                    extracted_text = "\n".join(
                        c.content
                        for c in db.scalars(
                            select(DocumentChunk)
                            .where(and_(DocumentChunk.document_id == doc.id, DocumentChunk.source_type == "document_text"))
                            .order_by(DocumentChunk.chunk_index.asc())
                        )
                    )
            else:
                content_bytes = b""
                extracted_text = "\n".join(
                    c.content
                    for c in db.scalars(
                        select(DocumentChunk)
                        .where(and_(DocumentChunk.document_id == doc.id, DocumentChunk.source_type == "document_text"))
                        .order_by(DocumentChunk.chunk_index.asc())
                    )
                )

            if extracted_text:
                detected = classify_document_category(doc.filename, extracted_text)
                if detected == "paystubs_w2" and doc.category != "paystubs_w2":
                    doc.category = "paystubs_w2"
                elif doc.category == "other" and detected != "other":
                    doc.category = detected
                elif doc.category == "bank_credit_statements" and detected == "portfolio_statements":
                    linked_id = existing_summary.get("linked_account_id")
                    linked_acc = db.scalar(select(Account).where(Account.id == linked_id)) if linked_id else None
                    if linked_acc is None or (linked_acc.account_class or "").lower() not in ("depository", "credit", "liability", "credit_card"):
                        doc.category = "portfolio_statements"

            with db.begin_nested():
                routed_targets, clarifications, updated_summary = route_uploaded_document(
                    db,
                    ctx,
                    category=doc.category,
                    filename=doc.filename,
                    content_bytes=content_bytes,
                    extracted_text=extracted_text,
                    document_date=doc.document_date,
                    structured_summary=existing_summary,
                    owner_user_id=doc.owner_user_id,
                    source_document_id=doc.id,
                    source_document_title=doc.title,
                )
                doc.structured_summary_json = json.dumps(updated_summary)

                if doc.category == "tax_returns":
                    from app.services.tax_packet_parser import parse_tax_packet

                    pkt_full = parse_tax_packet(doc.filename, content_bytes, extracted_text, document_title=doc.title)
                    index_tax_packet_subdocs(db, ctx.household_id, doc.id, pkt_full)

                # Upsert structured_summary chunk
                summary_text = f"{doc.title} ({doc.category}, {doc.document_date}): " + ", ".join(
                    f"{k}={v}" for k, v in updated_summary.items() if k != "_pipeline" and v is not None
                )
                tf_json, tok_cnt = _term_freq_json(summary_text)
                if tok_cnt > 0:
                    sum_chunk = db.scalar(
                        select(DocumentChunk).where(
                            and_(DocumentChunk.document_id == doc.id, DocumentChunk.source_type == "structured_summary")
                        )
                    )
                    if sum_chunk is not None:
                        sum_chunk.content = summary_text
                        sum_chunk.term_freq_json = tf_json
                        sum_chunk.token_count = tok_cnt
                    else:
                        max_idx = db.scalar(select(func.max(DocumentChunk.chunk_index)).where(DocumentChunk.document_id == doc.id)) or 0
                        db.add(
                            DocumentChunk(
                                document_id=doc.id,
                                household_id=ctx.household_id,
                                chunk_index=int(max_idx) + 1,
                                source_type="structured_summary",
                                section_label="Structured Summary",
                                content=summary_text,
                                term_freq_json=tf_json,
                                token_count=tok_cnt,
                            )
                        )

            updated += 1
            for t in routed_targets:
                if t in routed_counts:
                    routed_counts[t] += 1
            results.append(
                {
                    "document_id": doc.id,
                    "title": doc.title,
                    "category": doc.category,
                    "routed_targets": routed_targets,
                    "pending_clarifications": clarifications,
                    "status": "ok",
                    "error": None,
                }
            )
        except Exception as exc:
            results.append(
                {
                    "document_id": doc.id,
                    "title": doc.title,
                    "category": doc.category,
                    "routed_targets": existing_targets or ["rag"],
                    "pending_clarifications": [],
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="document.reanalyze",
            target_type="vault_document",
            target_id=doc_id or "batch",
            metadata_json=json.dumps({"scanned": len(docs), "updated": updated, "routed_counts": routed_counts}),
        )
    )
    db.commit()
    from app.services.finance_invariants import log_invariant_violations, validate_vault_document_invariants

    log_invariant_violations("vault", validate_vault_document_invariants(db, ctx, scope=scope))
    return {
        "scanned": len(docs),
        "updated": updated,
        "routed_counts": routed_counts,
        "results": results,
    }


