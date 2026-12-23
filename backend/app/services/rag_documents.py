"""Encrypted Document Vault CRUD, versioning, notes, BM25 search & account linking (v3.7.0)."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AuditLog,
    DocumentChunk,
    DocumentNote,
    PaystubSnapshot,
    User,
    VaultDocument,
    VaultFolder,
)
from app.db.models.base import utc_now_iso
from app.db.repository import ScopeType, ViewerContext
from app.errors import ApiError
from app.services.pdf_parser import MAX_PDF_BYTES, extract_pdf_text
from app.services.rag_search import (
    chunk_text as _chunk_text,
    rank_bm25_chunks,
    term_freq_json as _term_freq_json,
    tokenize,
)


VALID_CATEGORIES = (
    "paystubs_w2",
    "tax_returns",
    "bank_credit_statements",
    "portfolio_statements",
    "insurance_benefits",
    "other",
)
VALID_DIRECTIVE_TAGS = ("general", "tax_hint", "cashflow_hint", "forecast_hint", "ignore_item")
ALLOWED_DOC_EXTS = {
    ".pdf",
    ".txt",
    ".md",
    ".csv",
    ".tsv",
    ".xlsx",
    ".docx",
    ".json",
    ".html",
    ".htm",
    ".ofx",
    ".qfx",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".heic",
    ".tiff",
    ".bmp",
}
_IMAGE_DOC_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".tiff", ".bmp"}
MAX_BATCH_UPLOAD_FILES = 20


def _slugify_series(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return (slug or "document")[:120]


def infer_title_and_series_key(filename: str) -> tuple[str, str]:
    stem = Path(filename or "document").stem
    cleaned = re.sub(r"[_-]+", " ", stem).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if cleaned and (cleaned.islower() or cleaned.isupper()):
        cleaned = cleaned.title()
    title = (cleaned or "Document")[:240]
    series_key = _slugify_series(stem or title)
    return title, series_key


_ESTATE_LEGAL_IDENTITY_KEYWORDS: tuple[str, ...] = (
    "nomination of guardian",
    "last will",
    "living trust",
    "revocable trust",
    "irrevocable trust",
    "power of attorney",
    "advance health care directive",
    "estate plan",
    "guardianship",
    "trust agreement",
    "deed",
    "passport",
    "birth certificate",
    "marriage certificate",
)

_WORD_BOUNDARY_KEYWORDS: frozenset[str] = frozenset({
    "ira",
    "roth",
    "540",
    "1040",
    "w-2",
    "w2",
    "etf",
    "ppo",
    "hmo",
    "irs",
    "ftb",
    "shares",
    "bank",
    "chase",
    "amex",
    "ally",
    "citi",
    "bilt",
    "sofi",
    "ukg",
    "eob",
    "k-1",
    "deed",
    "passport",
})


def _kw_matches(kw: str, haystack: str) -> bool:
    if kw in _WORD_BOUNDARY_KEYWORDS or len(kw) <= 4:
        return re.search(rf"\b{re.escape(kw)}\b", haystack) is not None
    return kw in haystack


def is_estate_or_legal_document(filename: str, title: str = "", text: str = "") -> bool:
    """Return True if filename, title, or text indicates an Estate, Legal, or Identity document."""
    haystack = f"{filename or ''} {title or ''} {(text or '')[:4000]}".lower()
    return any(_kw_matches(kw, haystack) for kw in _ESTATE_LEGAL_IDENTITY_KEYWORDS)


def classify_document_category(filename: str, extracted_text: str) -> str:
    """Deterministically classify a document from its filename and extracted text."""
    ext = Path(filename).suffix.lower()
    if ext in (".ofx", ".qfx"):
        return "bank_credit_statements"
    if is_estate_or_legal_document(filename, "", extracted_text):
        return "other"
    haystack = f"{filename} {extracted_text[:4000]}".lower()
    rules: list[tuple[str, tuple[str, ...]]] = [
        (
            "paystubs_w2",
            (
                "paystub",
                "pay stub",
                "pay summary",
                "ultipro",
                "goog stock unit",
                "401k pretax",
                "401k after-tax",
                "hsa employee",
                "w-2",
                "w2",
                "ytd gross",
                "earnings statement",
                "net pay",
                "pay period",
                "ukg",
            ),
        ),
        ("tax_returns", ("1040", "ca 540", "540", "1099", "k-1", "schedule a", "schedule d", "tax return", "adjusted gross income", "safe harbor", "irs", "ftb")),
        ("portfolio_statements", ("brokerage", "401(k)", "401k", "roth", "ira", "holdings", "unrealized gain", "dividend", "market value", "portfolio", "fidelity", "schwab", "vanguard", "robinhood", "etrade", "e*trade", "morgan stanley", "my529", "healthequity", "positions", "cost basis", "shares", "etf", "mutual fund", "account value", "portfolio value")),
        ("insurance_benefits", ("insurance", "policy", "deductible", "copay", "beneficiary", "explanation of benefits", "eob", "coverage", "premium", "ppo", "hmo")),
        ("bank_credit_statements", ("checking", "savings", "credit card", "statement balance", "minimum payment", "ending balance", "beginning balance", "chase", "amex", "citi", "bilt", "sofi", "bank")),
    ]
    for cat, keywords in rules:
        if any(_kw_matches(kw, haystack) for kw in keywords):
            return cat
    return "other"


def extract_document_text_with_meta(filename: str, content: bytes) -> tuple[str, dict[str, Any]]:
    if len(content) > MAX_PDF_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "Document exceeds 10 MB limit.", status_code=413)
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_DOC_EXTS:
        raise ApiError(
            "VALIDATION_ERROR",
            f"Unsupported file extension {ext!r}. Allowed: {', '.join(sorted(ALLOWED_DOC_EXTS))}",
            status_code=422,
        )
    meta: dict[str, Any] = {}
    if ext == ".pdf":
        text = extract_pdf_text(content)
        if len(text.strip()) < 40:
            from app.services.ocr_service import ocr_pdf_bytes

            ocr_text, engine = ocr_pdf_bytes(content)
            meta["ocr_engine"] = engine
            if ocr_text:
                text = ocr_text
                meta["ocr_applied"] = True
        return text, meta
    if ext == ".xlsx":
        from app.services.xlsx_parser import extract_xlsx_text

        return extract_xlsx_text(content), meta
    if ext == ".docx":
        from app.services.docx_parser import extract_docx_text

        return extract_docx_text(content), meta
    if ext in _IMAGE_DOC_EXTS:
        from app.services.ocr_service import ocr_image_bytes

        ocr_text, engine = ocr_image_bytes(content, ext=ext)
        meta["ocr_engine"] = engine
        if ocr_text:
            meta["ocr_applied"] = True
        return ocr_text, meta
    try:
        return content.decode("utf-8-sig"), meta
    except UnicodeDecodeError:
        return content.decode("latin-1"), meta


def extract_document_text(filename: str, content: bytes) -> str:
    text, _meta = extract_document_text_with_meta(filename, content)
    return text


def _scoped_documents_stmt(ctx: ViewerContext, scope: ScopeType):
    if scope == "mine":
        cond = and_(VaultDocument.household_id == ctx.household_id, VaultDocument.owner_user_id == ctx.user_id)
    elif scope == "partner":
        cond = and_(
            VaultDocument.household_id == ctx.household_id,
            VaultDocument.owner_user_id != ctx.user_id,
            VaultDocument.visibility == "household",
        )
    else:
        cond = and_(
            VaultDocument.household_id == ctx.household_id,
            or_(VaultDocument.visibility == "household", VaultDocument.owner_user_id == ctx.user_id),
        )
    return select(VaultDocument).where(cond)


def get_visible_document_or_404(db: Session, ctx: ViewerContext, doc_id: str) -> VaultDocument:
    doc = db.scalar(
        select(VaultDocument).where(
            and_(
                VaultDocument.id == doc_id,
                VaultDocument.household_id == ctx.household_id,
                or_(VaultDocument.visibility == "household", VaultDocument.owner_user_id == ctx.user_id),
            )
        )
    )
    if doc is None:
        raise ApiError("NOT_FOUND", "Document not found.", status_code=404)
    return doc


def _note_dto(note: DocumentNote, users_map: dict[str, str]) -> dict[str, Any]:
    return {
        "id": note.id,
        "document_id": note.document_id,
        "author_user_id": note.author_user_id,
        "author_display_name": users_map.get(note.author_user_id, "Member"),
        "note_text": note.note_text,
        "directive_tag": note.directive_tag,
        "created_at": note.created_at,
        "updated_at": note.updated_at,
    }


def _clean_preview_snippet(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return None
    return cleaned[:220]


def _extract_preview_rows_and_banner(doc: VaultDocument) -> tuple[str | None, list[list[str]] | None]:
    ext = (doc.file_ext or "").lower()
    if ext not in (".xlsx", ".csv", ".tsv") or doc.raw_content is None:
        return None, None
    raw = bytes(doc.raw_content)
    try:
        if ext == ".xlsx":
            from app.services.xlsx_parser import extract_xlsx_structured_sheets

            sheets = extract_xlsx_structured_sheets(raw)
            if not sheets:
                return None, None
            first = sheets[0]
            banners = [str(b).strip() for b in (first.get("banners") or []) if str(b).strip()]
            preview_banner = " — ".join(banners[:2])[:180] if banners else None
            rows = [r for r in (first.get("rows") or []) if any(str(c).strip() for c in r)]
            preview_rows = [[str(c)[:40] for c in r[:4]] for r in rows[:4]] or None
            return preview_banner, preview_rows
        decoded = raw.decode("utf-8-sig", errors="replace")
        delim = "\t" if ext == ".tsv" else ","
        reader = csv.reader(io.StringIO(decoded), delimiter=delim)
        out: list[list[str]] = []
        for row in reader:
            if any(c.strip() for c in row):
                out.append([c.strip()[:40] for c in row[:4]])
                if len(out) >= 4:
                    break
        return None, (out or None)
    except Exception:
        return None, None


def _document_dto(
    doc: VaultDocument,
    notes: list[DocumentNote],
    users_map: dict[str, str],
    *,
    first_chunk_text: str | None = None,
) -> dict[str, Any]:
    summary_obj = json.loads(doc.structured_summary_json) if doc.structured_summary_json else None
    pipeline = summary_obj.get("_pipeline", {}) if isinstance(summary_obj, dict) else {}
    pending_clarifs = list(pipeline.get("pending_clarifications", []))
    if isinstance(summary_obj, dict) and summary_obj.get("linked_account_id"):
        pending_clarifs = [
            c for c in pending_clarifs if "could not match" not in str(c).lower()
        ]
    preview_banner, preview_rows = _extract_preview_rows_and_banner(doc)
    note_dtos = [_note_dto(n, users_map) for n in notes]
    return {
        "id": doc.id,
        "household_id": doc.household_id,
        "owner_user_id": doc.owner_user_id,
        "owner_display_name": users_map.get(doc.owner_user_id, "Member"),
        "folder_id": doc.folder_id,
        "series_key": doc.series_key,
        "title": doc.title,
        "category": doc.category,
        "document_date": doc.document_date,
        "version_number": doc.version_number,
        "filename": doc.filename,
        "file_ext": doc.file_ext,
        "sha256": doc.sha256,
        "byte_size": doc.byte_size,
        "visibility": doc.visibility,
        "structured_summary": summary_obj,
        "routed_targets": pipeline.get("routed_targets", ["rag"]),
        "pending_clarifications": pending_clarifs,
        "has_raw_file": doc.raw_content is not None,
        "raw_text_char_count": doc.raw_text_char_count,
        "preview_snippet": _clean_preview_snippet(first_chunk_text),
        "preview_banner": preview_banner,
        "preview_rows": preview_rows,
        "notes_count": len(note_dtos),
        "notes": note_dtos,
        "created_at": doc.created_at,
    }


def _find_duplicate_vault_document(
    db: Session,
    ctx: ViewerContext,
    *,
    sha256: str,
    filename: str,
) -> tuple[VaultDocument | None, str | None]:
    visible_cond = and_(
        VaultDocument.household_id == ctx.household_id,
        or_(VaultDocument.visibility == "household", VaultDocument.owner_user_id == ctx.user_id),
    )
    by_hash = db.scalar(
        select(VaultDocument).where(and_(visible_cond, VaultDocument.sha256 == sha256)).limit(1)
    )
    if by_hash is not None:
        return by_hash, "checksum"
    clean_name = filename.strip().lower()
    if clean_name:
        by_name = db.scalar(
            select(VaultDocument)
            .where(and_(visible_cond, func.lower(VaultDocument.filename) == clean_name))
            .order_by(VaultDocument.version_number.desc())
            .limit(1)
        )
        if by_name is not None:
            return by_name, "filename"
    return None, None


def register_vault_document(
    db: Session,
    ctx: ViewerContext,
    *,
    filename: str,
    content_bytes: bytes,
    category: str,
    title: str | None = None,
    document_date: str | None = None,
    series_key: str | None = None,
    visibility: str = "household",
    structured_summary: dict[str, Any] | None = None,
    raw_text: str | None = None,
    note_text: str | None = None,
    directive_tag: str = "general",
    commit: bool = True,
    auto_route: bool = False,
    allow_new_version: bool = False,
    folder_id: str | None = None,
) -> dict[str, Any]:
    if category not in VALID_CATEGORIES:
        category = "other"
    if visibility not in ("household", "private"):
        visibility = "household"
    if directive_tag not in VALID_DIRECTIVE_TAGS:
        directive_tag = "general"

    resolved_folder_id: str | None = None
    if folder_id and folder_id.strip() and folder_id.strip().lower() != "root":
        folder_obj = get_visible_folder_or_404(db, ctx, folder_id.strip())
        resolved_folder_id = folder_obj.id

    safe_name = Path(filename or "document.pdf").name
    file_sha = hashlib.sha256(content_bytes).hexdigest()
    existing_dup, dup_reason = _find_duplicate_vault_document(db, ctx, sha256=file_sha, filename=safe_name)
    if existing_dup is not None and (dup_reason == "checksum" or (dup_reason == "filename" and not allow_new_version)):
        existing_notes = list(
            db.scalars(
                select(DocumentNote)
                .where(DocumentNote.document_id == existing_dup.id)
                .order_by(DocumentNote.created_at.asc())
            )
        )
        users_map = {
            u.id: u.display_name
            for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
        }
        return {
            **_document_dto(existing_dup, existing_notes, users_map),
            "duplicate": True,
            "duplicate_reason": dup_reason,
            "skipped": True,
            "routed_targets": [],
        }
    ext = Path(safe_name).suffix.lower() or ".pdf"
    clean_title = (title or Path(safe_name).stem or "Document").strip()[:240]
    clean_series = _slugify_series(series_key) if (series_key and series_key.strip()) else _slugify_series(clean_title)
    if document_date:
        try:
            doc_date = date.fromisoformat(document_date.strip()).isoformat()
        except ValueError:
            raise ApiError("VALIDATION_ERROR", "document_date must be YYYY-MM-DD.", status_code=422)
    else:
        doc_date = date.today().isoformat()

    extract_meta: dict[str, Any] = {}
    if raw_text is not None:
        extracted_text = raw_text
    else:
        extracted_text, extract_meta = extract_document_text_with_meta(safe_name, content_bytes)
    merged_summary: dict[str, Any] | None = dict(structured_summary) if structured_summary else None
    if extract_meta.get("ocr_applied") or extract_meta.get("ocr_engine"):
        if merged_summary is None:
            merged_summary = {}
        if extract_meta.get("ocr_applied"):
            merged_summary["ocr_applied"] = True
        if extract_meta.get("ocr_engine"):
            merged_summary["ocr_engine"] = extract_meta["ocr_engine"]
    structured_summary = merged_summary
    max_ver = (
        db.scalar(
            select(func.max(VaultDocument.version_number)).where(
                and_(VaultDocument.household_id == ctx.household_id, VaultDocument.series_key == clean_series)
            )
        )
        or 0
    )

    doc = VaultDocument(
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        folder_id=resolved_folder_id,
        series_key=clean_series,
        title=clean_title,
        category=category,
        document_date=doc_date,
        version_number=int(max_ver) + 1,
        filename=safe_name,
        file_ext=ext,
        sha256=hashlib.sha256(content_bytes).hexdigest(),
        byte_size=len(content_bytes),
        visibility=visibility,
        structured_summary_json=json.dumps(structured_summary) if structured_summary else None,
        raw_text_char_count=len(extracted_text),
        raw_content=content_bytes if len(content_bytes) <= MAX_PDF_BYTES else None,
    )
    db.add(doc)
    db.flush()

    chunk_idx = 0
    for piece in _chunk_text(extracted_text):
        tf_json, tok_cnt = _term_freq_json(piece)
        if tok_cnt == 0:
            continue
        db.add(
            DocumentChunk(
                document_id=doc.id,
                household_id=ctx.household_id,
                chunk_index=chunk_idx,
                source_type="document_text",
                section_label=f"Page / Section {chunk_idx + 1}",
                content=piece,
                term_freq_json=tf_json,
                token_count=tok_cnt,
            )
        )
        chunk_idx += 1

    if structured_summary:
        summary_text = f"{clean_title} ({category}, {doc_date}): " + ", ".join(
            f"{k}={v}" for k, v in structured_summary.items() if v is not None
        )
        tf_json, tok_cnt = _term_freq_json(summary_text)
        if tok_cnt > 0:
            db.add(
                DocumentChunk(
                    document_id=doc.id,
                    household_id=ctx.household_id,
                    chunk_index=chunk_idx,
                    source_type="structured_summary",
                    section_label="Structured Summary",
                    content=summary_text,
                    term_freq_json=tf_json,
                    token_count=tok_cnt,
                )
            )
            chunk_idx += 1

    created_notes: list[DocumentNote] = []
    if note_text and note_text.strip():
        note = DocumentNote(
            document_id=doc.id,
            author_user_id=ctx.user_id,
            note_text=note_text.strip(),
            directive_tag=directive_tag,
        )
        db.add(note)
        db.flush()
        created_notes.append(note)
        tf_json, tok_cnt = _term_freq_json(note.note_text)
        db.add(
            DocumentChunk(
                document_id=doc.id,
                household_id=ctx.household_id,
                note_id=note.id,
                chunk_index=chunk_idx,
                source_type="user_note",
                section_label=f"User Note ({directive_tag})",
                content=note.note_text,
                term_freq_json=tf_json,
                token_count=max(1, tok_cnt),
            )
        )

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="document.upload",
            target_type="vault_document",
            target_id=doc.id,
            metadata_json=json.dumps({"category": category, "series_key": clean_series, "version": doc.version_number}),
        )
    )
    if auto_route:
        from app.services.document_pipeline import route_uploaded_document

        _routed, _clarifs, updated_summary = route_uploaded_document(
            db,
            ctx,
            category=category,
            filename=safe_name,
            content_bytes=content_bytes,
            extracted_text=extracted_text,
            document_date=doc_date,
            structured_summary=structured_summary,
            source_document_id=doc.id,
            source_document_title=doc.title,
        )
        doc.structured_summary_json = json.dumps(updated_summary)

    if doc.category == "tax_returns":
        from app.services.tax_packet_parser import parse_tax_packet, strip_subdoc_full_text

        pkt = parse_tax_packet(safe_name, content_bytes, extracted_text, document_title=doc.title)
        cur_sum = json.loads(doc.structured_summary_json) if doc.structured_summary_json else {}
        if not isinstance(cur_sum, dict):
            cur_sum = {}
        if "tax_packet" not in cur_sum:
            cur_sum["tax_year"] = pkt["tax_year"]
            cur_sum["tax_packet"] = strip_subdoc_full_text(pkt)
            doc.structured_summary_json = json.dumps(cur_sum)
        _index_tax_packet_subdocs(db, ctx.household_id, doc.id, pkt)

    if commit:
        db.commit()
        db.refresh(doc)
        from app.services.finance_invariants import log_invariant_violations, validate_vault_document_invariants

        log_invariant_violations("vault", validate_vault_document_invariants(db, ctx, scope="household"))

    users_map = {
        u.id: u.display_name
        for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
    }
    return _document_dto(doc, created_notes, users_map)


def register_vault_documents_batch(
    db: Session,
    ctx: ViewerContext,
    *,
    files: list[tuple[str, bytes]],
    category: str = "auto",
    visibility: str = "household",
    document_date: str | None = None,
    note_text: str | None = None,
    directive_tag: str = "general",
    allow_new_version: bool = False,
    folder_id: str | None = None,
) -> dict[str, Any]:
    """Validate, auto-classify, and index a batch of up to 20 documents with per-file fault isolation."""
    if len(files) == 0 or len(files) > MAX_BATCH_UPLOAD_FILES:
        raise ApiError(
            "VALIDATION_ERROR",
            f"Batch upload requires between 1 and {MAX_BATCH_UPLOAD_FILES} files.",
            status_code=422,
        )
    if category != "auto" and category not in VALID_CATEGORIES:
        raise ApiError("VALIDATION_ERROR", f"Invalid category: {category!r}", status_code=422)
    if document_date:
        try:
            date.fromisoformat(document_date.strip())
        except ValueError:
            raise ApiError("VALIDATION_ERROR", "document_date must be YYYY-MM-DD.", status_code=422)

    results: list[dict[str, Any]] = []
    succeeded = 0
    failed = 0
    skipped_duplicates = 0
    seen_hashes: dict[str, dict[str, Any]] = {}
    seen_filenames: dict[str, dict[str, Any]] = {}

    for raw_filename, content_bytes in files:
        safe_name = Path(raw_filename or "document.pdf").name
        try:
            if len(content_bytes) == 0:
                raise ApiError("VALIDATION_ERROR", "File is empty (0 bytes).", status_code=422)
            file_sha = hashlib.sha256(content_bytes).hexdigest()
            name_low = safe_name.strip().lower()

            in_batch_dto: dict[str, Any] | None = None
            in_batch_reason: str | None = None
            if file_sha in seen_hashes:
                in_batch_dto = seen_hashes[file_sha]
                in_batch_reason = "checksum"
            elif name_low and name_low in seen_filenames and not allow_new_version:
                in_batch_dto = seen_filenames[name_low]
                in_batch_reason = "filename"

            if in_batch_dto is not None:
                skipped_duplicates += 1
                results.append(
                    {
                        "filename": safe_name,
                        "status": "duplicate",
                        "duplicate_reason": in_batch_reason,
                        "detected_category": in_batch_dto.get("category"),
                        "document": in_batch_dto,
                        "error": None,
                    }
                )
                continue

            extracted_text = extract_document_text(safe_name, content_bytes)
            detected_cat = (
                classify_document_category(safe_name, extracted_text)
                if category == "auto"
                else category
            )
            title, series_key = infer_title_and_series_key(safe_name)
            with db.begin_nested():
                doc_dto = register_vault_document(
                    db,
                    ctx,
                    filename=safe_name,
                    content_bytes=content_bytes,
                    category=detected_cat,
                    title=title,
                    document_date=document_date,
                    series_key=series_key,
                    visibility=visibility,
                    raw_text=extracted_text,
                    note_text=note_text,
                    directive_tag=directive_tag,
                    commit=False,
                    auto_route=True,
                    allow_new_version=allow_new_version,
                    folder_id=folder_id,
                )
            if doc_dto.get("duplicate"):
                skipped_duplicates += 1
                results.append(
                    {
                        "filename": safe_name,
                        "status": "duplicate",
                        "duplicate_reason": doc_dto.get("duplicate_reason"),
                        "detected_category": doc_dto.get("category"),
                        "document": doc_dto,
                        "error": None,
                    }
                )
                continue
            seen_hashes[file_sha] = doc_dto
            if name_low:
                seen_filenames[name_low] = doc_dto
            succeeded += 1
            results.append(
                {
                    "filename": safe_name,
                    "status": "uploaded",
                    "detected_category": detected_cat,
                    "document": doc_dto,
                    "error": None,
                }
            )
        except ApiError as exc:
            failed += 1
            results.append(
                {
                    "filename": safe_name,
                    "status": "error",
                    "detected_category": None,
                    "document": None,
                    "error": exc.message,
                }
            )
        except Exception as exc:
            failed += 1
            results.append(
                {
                    "filename": safe_name,
                    "status": "error",
                    "detected_category": None,
                    "document": None,
                    "error": f"Failed to process file: {type(exc).__name__}",
                }
            )

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="document.batch_upload",
            target_type="vault_document",
            target_id="batch",
            metadata_json=json.dumps({"total": len(files), "succeeded": succeeded, "failed": failed}),
        )
    )
    db.commit()
    return {
        "total": len(files),
        "succeeded": succeeded,
        "failed": failed,
        "skipped_duplicates": skipped_duplicates,
        "results": results,
    }


def list_documents(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: ScopeType = "household",
    category: str | None = None,
    q: str | None = None,
    folder_id: str | None = None,
) -> dict[str, Any]:
    stmt = _scoped_documents_stmt(ctx, scope).order_by(VaultDocument.document_date.desc(), VaultDocument.version_number.desc(), VaultDocument.created_at.desc())
    if category and category in VALID_CATEGORIES:
        stmt = stmt.where(VaultDocument.category == category)
    if folder_id is not None and folder_id.strip():
        clean_fid = folder_id.strip()
        if clean_fid.lower() == "root":
            stmt = stmt.where(VaultDocument.folder_id.is_(None))
        else:
            stmt = stmt.where(VaultDocument.folder_id == clean_fid)
    docs = list(db.scalars(stmt))

    # Self-heal legacy pre-v3.21.0 Estate/Legal docs misclassified as statements
    healed_any = False
    for d in docs:
        if d.category in ("portfolio_statements", "bank_credit_statements") and is_estate_or_legal_document(
            d.filename, d.title
        ):
            d.category = "other"
            if d.structured_summary_json:
                try:
                    summ = json.loads(d.structured_summary_json)
                    if isinstance(summ, dict):
                        summ.pop("suggested_account", None)
                        pipe = summ.get("_pipeline")
                        if isinstance(pipe, dict) and isinstance(pipe.get("pending_clarifications"), list):
                            pipe["pending_clarifications"] = [
                                c for c in pipe["pending_clarifications"] if "could not match" not in str(c).lower()
                            ]
                        d.structured_summary_json = json.dumps(summ)
                except Exception:
                    pass
            healed_any = True
    if healed_any:
        db.commit()
        if category and category in VALID_CATEGORIES and category != "other":
            docs = [d for d in docs if d.category == category]

    doc_ids = [d.id for d in docs]
    notes_by_doc: dict[str, list[DocumentNote]] = {d_id: [] for d_id in doc_ids}
    first_chunk_by_doc: dict[str, str] = {}
    if doc_ids:
        for n in db.scalars(
            select(DocumentNote).where(DocumentNote.document_id.in_(doc_ids)).order_by(DocumentNote.created_at.desc())
        ):
            notes_by_doc[n.document_id].append(n)
        for ch_doc_id, ch_content in db.execute(
            select(DocumentChunk.document_id, DocumentChunk.content)
            .where(and_(DocumentChunk.document_id.in_(doc_ids), DocumentChunk.source_type == "document_text"))
            .order_by(DocumentChunk.chunk_index.asc())
        ).all():
            if ch_doc_id not in first_chunk_by_doc and ch_content:
                first_chunk_by_doc[ch_doc_id] = ch_content

    users_map = {
        u.id: u.display_name
        for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
    }

    q_low = q.strip().lower() if q and q.strip() else None
    result_docs: list[dict[str, Any]] = []
    for d in docs:
        d_notes = notes_by_doc.get(d.id, [])
        if q_low:
            haystack = " ".join(
                [d.title.lower(), d.series_key.lower(), d.filename.lower()] + [n.note_text.lower() for n in d_notes]
            )
            if q_low not in haystack:
                continue
        result_docs.append(_document_dto(d, d_notes, users_map, first_chunk_text=first_chunk_by_doc.get(d.id)))

    return {"scope": scope, "documents": result_docs}


def add_document_note(
    db: Session,
    ctx: ViewerContext,
    doc_id: str,
    *,
    note_text: str,
    directive_tag: str = "general",
) -> dict[str, Any]:
    doc = get_visible_document_or_404(db, ctx, doc_id)
    if directive_tag not in VALID_DIRECTIVE_TAGS:
        raise ApiError("VALIDATION_ERROR", f"Invalid directive_tag: {directive_tag!r}", status_code=422)

    clean_text = note_text.strip()
    if not clean_text:
        raise ApiError("VALIDATION_ERROR", "note_text cannot be empty.", status_code=422)

    note = DocumentNote(
        document_id=doc.id,
        author_user_id=ctx.user_id,
        note_text=clean_text,
        directive_tag=directive_tag,
    )
    db.add(note)
    db.flush()

    max_idx = (
        db.scalar(select(func.max(DocumentChunk.chunk_index)).where(DocumentChunk.document_id == doc.id)) or 0
    )
    tf_json, tok_cnt = _term_freq_json(clean_text)
    db.add(
        DocumentChunk(
            document_id=doc.id,
            household_id=ctx.household_id,
            note_id=note.id,
            chunk_index=int(max_idx) + 1,
            source_type="user_note",
            section_label=f"User Note ({directive_tag})",
            content=clean_text,
            term_freq_json=tf_json,
            token_count=max(1, tok_cnt),
        )
    )
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="document.note_add",
            target_type="document_note",
            target_id=note.id,
            metadata_json=json.dumps({"document_id": doc.id, "directive_tag": directive_tag}),
        )
    )
    db.commit()
    db.refresh(note)

    users_map = {
        u.id: u.display_name
        for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
    }
    return _note_dto(note, users_map)


def delete_document_note(db: Session, ctx: ViewerContext, doc_id: str, note_id: str) -> dict[str, Any]:
    doc = get_visible_document_or_404(db, ctx, doc_id)
    note = db.scalar(select(DocumentNote).where(and_(DocumentNote.id == note_id, DocumentNote.document_id == doc.id)))
    if note is None:
        raise ApiError("NOT_FOUND", "Note not found.", status_code=404)
    if note.author_user_id != ctx.user_id and doc.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the note author or document owner may delete this note.", status_code=403)

    for chunk in db.scalars(select(DocumentChunk).where(DocumentChunk.note_id == note.id)):
        db.delete(chunk)
    db.delete(note)
    db.commit()
    return {"deleted": True, "note_id": note_id}


def delete_document(db: Session, ctx: ViewerContext, doc_id: str) -> dict[str, Any]:
    doc = get_visible_document_or_404(db, ctx, doc_id)
    if doc.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the document owner may delete this document.", status_code=403)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="document.delete",
            target_type="vault_document",
            target_id=doc.id,
            metadata_json=json.dumps({"title": doc.title}),
        )
    )
    for chunk in db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id)):
        db.delete(chunk)
    for note in db.scalars(select(DocumentNote).where(DocumentNote.document_id == doc.id)):
        db.delete(note)
    db.delete(doc)
    db.commit()
    return {"deleted": True, "document_id": doc_id}


def search_documents(
    db: Session,
    ctx: ViewerContext,
    *,
    query: str,
    scope: ScopeType = "household",
    category: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """100% local BM25 + boosted user-note retrieval strictly inside SQLCipher."""
    q_tokens = tokenize(query)
    if not q_tokens:
        return []

    doc_stmt = _scoped_documents_stmt(ctx, scope)
    if category and category in VALID_CATEGORIES:
        doc_stmt = doc_stmt.where(VaultDocument.category == category)
    docs = {d.id: d for d in db.scalars(doc_stmt)}
    if not docs:
        return []

    chunks = list(
        db.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id.in_(list(docs.keys())))
        )
    )
    return rank_bm25_chunks(q_tokens, chunks, docs, top_k=top_k)


def ask_documents(
    db: Session,
    ctx: ViewerContext,
    *,
    query: str,
    scope: ScopeType = "household",
    category: str | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    citations = search_documents(db, ctx, query=query, scope=scope, category=category, top_k=top_k)
    if not citations:
        from app.services.llm_provider import llm_manager

        llm_cfg = llm_manager.get_settings_dto()
        if llm_cfg.get("provider") != "disabled":
            from app.services.advisor_chat_service import build_financial_context_snapshot

            context_text, _tags, _cits, _metrics = build_financial_context_snapshot(
                db,
                ctx,
                scope=scope,
                context_preset="all",
                query=query,
            )
            system_prompt = (
                "You are Fin, a concise, read-only local financial assistant. "
                "No vault document excerpts matched the query, so answer concisely using the live encrypted financial snapshot below. "
                "If the snapshot does not contain the answer, say so clearly.\n\n"
                f"=== LOCAL FINANCIAL SNAPSHOT ({scope}) ===\n{context_text}"
            )
            llm_res = llm_manager.generate_chat_answer(
                system_prompt=system_prompt,
                messages=[{"role": "user", "content": query}],
            )
            if llm_res is not None:
                return {
                    "query": query,
                    "scope": scope,
                    "answer": llm_res[0],
                    "citations": [],
                }
        return {
            "query": query,
            "scope": scope,
            "answer": "No matching passages were found in your visible encrypted documents. Upload a statement, paystub, or tax return—or add a note—to search it locally.",
            "citations": [],
        }

    notes = [c for c in citations if c["is_user_note"]]
    facts = [c for c in citations if not c["is_user_note"]]
    parts: list[str] = []
    if notes:
        parts.append(f"Your note on \"{notes[0]['title']}\" (v{notes[0]['version_number']}): {notes[0]['snippet']}")
    if facts:
        parts.append(f"From \"{facts[0]['title']}\" ({facts[0]['document_date']}, v{facts[0]['version_number']}): {facts[0]['snippet']}")
    answer = f"Based on {len(citations)} local passage(s): " + " | ".join(parts)

    from app.services.llm_provider import llm_manager

    gen = llm_manager.generate_rag_answer(query=query, citations=citations)
    if gen:
        answer = gen

    return {
        "query": query,
        "scope": scope,
        "answer": answer,
        "citations": citations,
    }


def link_document_account(
    db: Session,
    ctx: ViewerContext,
    doc_id: str,
    *,
    account_id: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    """Bind a VaultDocument to a visible account, optionally update category, and re-run routing."""
    doc = get_visible_document_or_404(db, ctx, doc_id)
    if account_id:
        acc = db.scalar(
            select(Account).where(
                and_(
                    Account.id == account_id,
                    Account.household_id == ctx.household_id,
                    or_(Account.visibility == "household", Account.owner_user_id == ctx.user_id),
                )
            )
        )
        if acc is None:
            raise ApiError("NOT_FOUND", "Account not found.", status_code=404)

    summary = json.loads(doc.structured_summary_json) if doc.structured_summary_json else {}
    if not isinstance(summary, dict):
        summary = {}
    prev_account_id = summary.get("linked_account_id")
    if account_id:
        summary["linked_account_id"] = account_id
        pipeline = summary.get("_pipeline")
        if isinstance(pipeline, dict) and isinstance(pipeline.get("pending_clarifications"), list):
            pipeline["pending_clarifications"] = [
                c for c in pipeline["pending_clarifications"] if "could not match" not in str(c).lower()
            ]
    else:
        summary.pop("linked_account_id", None)
    doc.structured_summary_json = json.dumps(summary)
    if category and category in VALID_CATEGORIES:
        doc.category = category
    db.flush()

    if prev_account_id and prev_account_id != account_id:
        doc_hay = f"{doc.filename} {doc.title} {doc.series_key} {summary.get('institution_id', '')}".lower()
        is_my529_doc = any(tok in doc_hay for tok in ("my529", "utah educational", "uesp"))
        if is_my529_doc:
            from app.db.models import Holding, Security

            stale_rows = db.execute(
                select(Holding, Security)
                .join(Security, Holding.security_id == Security.id)
                .where(
                    and_(
                        Holding.account_id == prev_account_id,
                        Holding.quote_source == "statement",
                    )
                )
            ).all()
            for stale_h, stale_sec in stale_rows:
                if (stale_sec.symbol or "").upper().startswith("MY529-"):
                    db.delete(stale_h)
            db.flush()

    return _reanalyze_documents(db, ctx, doc_id=doc_id)


def create_and_link_account(
    db: Session,
    ctx: ViewerContext,
    doc_id: str,
    *,
    name: str | None = None,
    account_class: str | None = None,
    account_type: str | None = None,
    institution_id: str | None = None,
    mask_last4: str | None = None,
    visibility: str = "household",
) -> dict[str, Any]:
    """Infer or apply account metadata from a statement, create the Account, link it, and sync sibling statements."""
    from app.services.document_pipeline import infer_account_from_document

    doc = get_visible_document_or_404(db, ctx, doc_id)
    if doc.raw_content:
        try:
            extracted_text = extract_document_text(doc.filename, bytes(doc.raw_content))
        except Exception:
            extracted_text = ""
    else:
        extracted_text = "\n".join(
            c.content
            for c in db.scalars(
                select(DocumentChunk)
                .where(and_(DocumentChunk.document_id == doc.id, DocumentChunk.source_type == "document_text"))
                .order_by(DocumentChunk.chunk_index.asc())
            )
        )

    inferred = infer_account_from_document(doc.filename, extracted_text, doc.category)
    final_name = (name or inferred["name"]).strip()[:160]
    final_class = (account_class or inferred["account_class"]).strip()[:32]
    final_type = (account_type or inferred["account_type"]).strip()[:32]
    final_inst = (institution_id or inferred["institution_id"]).strip()[:64]
    final_mask = (mask_last4 if mask_last4 is not None else inferred["mask_last4"])
    if final_mask:
        final_mask = final_mask.strip()[:4] or None
    vis = visibility if visibility in ("household", "private") else "household"

    acc = Account(
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        institution_id=final_inst,
        name=final_name,
        mask_last4=final_mask,
        account_class=final_class,
        account_subtype=final_type,
        is_liability=(final_class in ("credit", "liability", "credit_card")),
        ownership_scope="individual",
        visibility=vis,
        currency="USD",
        current_balance_minor=0,
        sync_health="manual",
        is_active=True,
        is_hidden=False,
    )
    db.add(acc)
    db.flush()
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="account.create_from_document",
            target_type="account",
            target_id=acc.id,
            metadata_json=json.dumps({"document_id": doc.id, "name": acc.name, "mask_last4": acc.mask_last4}),
        )
    )

    summary = json.loads(doc.structured_summary_json) if doc.structured_summary_json else {}
    if not isinstance(summary, dict):
        summary = {}
    summary["linked_account_id"] = acc.id
    doc.structured_summary_json = json.dumps(summary)
    db.flush()

    agg_reanalyze = _reanalyze_documents(db, ctx, doc_id=doc.id)

    # Also auto-sync any sibling unlinked statements sharing the same 4-digit mask
    if final_mask:
        siblings = list(
            db.scalars(
                _scoped_documents_stmt(ctx, "household").where(
                    and_(
                        VaultDocument.id != doc.id,
                        VaultDocument.category.in_(("bank_credit_statements", "portfolio_statements")),
                    )
                )
            )
        )
        for sib in siblings:
            sib_sum = json.loads(sib.structured_summary_json) if sib.structured_summary_json else {}
            if isinstance(sib_sum, dict) and sib_sum.get("account_id"):
                continue
            sib_chunks = "\n".join(
                c.content
                for c in db.scalars(
                    select(DocumentChunk)
                    .where(and_(DocumentChunk.document_id == sib.id, DocumentChunk.source_type == "document_text"))
                    .order_by(DocumentChunk.chunk_index.asc())
                )
            )
            if final_mask in sib.filename or final_mask in sib_chunks[:3000]:
                sib_res = _reanalyze_documents(db, ctx, doc_id=sib.id)
                agg_reanalyze["scanned"] += sib_res["scanned"]
                agg_reanalyze["updated"] += sib_res["updated"]
                for k, v in sib_res["routed_counts"].items():
                    agg_reanalyze["routed_counts"][k] = agg_reanalyze["routed_counts"].get(k, 0) + v
                agg_reanalyze["results"].extend(sib_res["results"])

    return {
        "account": {
            "id": acc.id,
            "name": acc.name,
            "account_class": acc.account_class,
            "institution_id": acc.institution_id,
            "mask_last4": acc.mask_last4,
        },
        "reanalyze": agg_reanalyze,
    }


def update_document_metadata(
    db: Session,
    ctx: ViewerContext,
    doc_id: str,
    *,
    title: str | None = None,
    filename: str | None = None,
    category: str | None = None,
    document_date: str | None = None,
    visibility: str | None = None,
    series_key: str | None = None,
    folder_id: str | None = None,
    update_folder_id: bool = False,
) -> dict[str, Any]:
    """Update a visible document's metadata and propagate title changes to linked paystubs."""
    doc = get_visible_document_or_404(db, ctx, doc_id)
    if update_folder_id:
        if folder_id is None or not str(folder_id).strip() or str(folder_id).strip().lower() == "root":
            doc.folder_id = None
        else:
            target_folder = get_visible_folder_or_404(db, ctx, str(folder_id).strip())
            doc.folder_id = target_folder.id
    if title is not None:
        clean_title = title.strip()[:240]
        if not clean_title:
            raise ApiError("VALIDATION_ERROR", "Document title cannot be empty.", status_code=400)
        doc.title = clean_title
    if filename is not None:
        clean_filename = Path(filename).name.strip()[:240]
        if not clean_filename:
            raise ApiError("VALIDATION_ERROR", "Document filename cannot be empty.", status_code=400)
        doc.filename = clean_filename
    if category is not None:
        clean_cat = category.strip()
        if clean_cat not in VALID_CATEGORIES:
            raise ApiError(
                "VALIDATION_ERROR",
                f"Invalid category {clean_cat!r}. Allowed: {', '.join(VALID_CATEGORIES)}",
                status_code=422,
            )
        doc.category = clean_cat
    if document_date is not None:
        try:
            doc.document_date = date.fromisoformat(document_date.strip()).isoformat()
        except ValueError:
            raise ApiError("VALIDATION_ERROR", "document_date must be YYYY-MM-DD.", status_code=422)
    if visibility is not None:
        clean_vis = visibility.strip().lower()
        if clean_vis not in ("household", "private"):
            raise ApiError("VALIDATION_ERROR", "visibility must be 'household' or 'private'.", status_code=422)
        doc.visibility = clean_vis
    if series_key is not None:
        clean_sk = _slugify_series(series_key)
        if not clean_sk:
            raise ApiError("VALIDATION_ERROR", "series_key cannot be empty.", status_code=422)
        doc.series_key = clean_sk

    if title is not None:
        linked_stubs = list(
            db.scalars(select(PaystubSnapshot).where(PaystubSnapshot.source_document_id == doc.id))
        )
        for stub in linked_stubs:
            stub.source_document_title = doc.title

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="document.update",
            target_type="vault_document",
            target_id=doc.id,
            metadata_json=json.dumps(
                {
                    "title": doc.title,
                    "filename": doc.filename,
                    "category": doc.category,
                    "document_date": doc.document_date,
                    "visibility": doc.visibility,
                    "series_key": doc.series_key,
                }
            ),
        )
    )
    db.commit()
    db.refresh(doc)

    notes = list(
        db.scalars(
            select(DocumentNote)
            .where(DocumentNote.document_id == doc.id)
            .order_by(DocumentNote.created_at.desc())
        )
    )
    users_map = {
        u.id: u.display_name
        for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
    }
    return _document_dto(doc, notes, users_map)


def _scoped_folders_stmt(ctx: ViewerContext, scope: ScopeType):
    if scope == "mine":
        cond = and_(VaultFolder.household_id == ctx.household_id, VaultFolder.owner_user_id == ctx.user_id)
    elif scope == "partner":
        cond = and_(
            VaultFolder.household_id == ctx.household_id,
            VaultFolder.owner_user_id != ctx.user_id,
            VaultFolder.visibility == "household",
        )
    else:
        cond = and_(
            VaultFolder.household_id == ctx.household_id,
            or_(VaultFolder.visibility == "household", VaultFolder.owner_user_id == ctx.user_id),
        )
    return select(VaultFolder).where(cond)


def get_visible_folder_or_404(db: Session, ctx: ViewerContext, folder_id: str) -> VaultFolder:
    folder = db.scalar(
        select(VaultFolder).where(
            and_(
                VaultFolder.id == folder_id,
                VaultFolder.household_id == ctx.household_id,
                or_(VaultFolder.visibility == "household", VaultFolder.owner_user_id == ctx.user_id),
            )
        )
    )
    if folder is None:
        raise ApiError("NOT_FOUND", "Folder not found.", status_code=404)
    return folder


def _folder_dto(
    folder: VaultFolder,
    *,
    doc_count: int = 0,
    subfolder_count: int = 0,
) -> dict[str, Any]:
    return {
        "id": folder.id,
        "household_id": folder.household_id,
        "owner_user_id": folder.owner_user_id,
        "parent_id": folder.parent_id,
        "name": folder.name,
        "color": folder.color,
        "visibility": folder.visibility,
        "doc_count": doc_count,
        "subfolder_count": subfolder_count,
        "created_at": folder.created_at,
        "updated_at": folder.updated_at,
    }


def list_vault_folders(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: ScopeType = "household",
) -> dict[str, Any]:
    folders = list(
        db.scalars(
            _scoped_folders_stmt(ctx, scope).order_by(VaultFolder.name.asc(), VaultFolder.created_at.asc())
        )
    )
    folder_ids = [f.id for f in folders]
    doc_counts: dict[str, int] = {}
    sub_counts: dict[str, int] = {}
    if folder_ids:
        visible_docs = list(db.scalars(_scoped_documents_stmt(ctx, scope)))
        for d in visible_docs:
            if d.folder_id:
                doc_counts[d.folder_id] = doc_counts.get(d.folder_id, 0) + 1
        for f in folders:
            if f.parent_id:
                sub_counts[f.parent_id] = sub_counts.get(f.parent_id, 0) + 1
    return {
        "scope": scope,
        "folders": [
            _folder_dto(f, doc_count=doc_counts.get(f.id, 0), subfolder_count=sub_counts.get(f.id, 0))
            for f in folders
        ],
    }


def create_vault_folder(
    db: Session,
    ctx: ViewerContext,
    *,
    name: str,
    parent_id: str | None = None,
    color: str | None = None,
    visibility: str = "household",
) -> dict[str, Any]:
    clean_name = name.strip()[:120]
    if not clean_name:
        raise ApiError("VALIDATION_ERROR", "Folder name cannot be empty.", status_code=422)
    clean_vis = (visibility or "household").strip().lower()
    if clean_vis not in ("household", "private"):
        raise ApiError("VALIDATION_ERROR", "visibility must be 'household' or 'private'.", status_code=422)
    resolved_parent_id: str | None = None
    if parent_id and parent_id.strip() and parent_id.strip().lower() != "root":
        parent = get_visible_folder_or_404(db, ctx, parent_id.strip())
        resolved_parent_id = parent.id

    now_iso = utc_now_iso()
    folder = VaultFolder(
        household_id=ctx.household_id,
        parent_id=resolved_parent_id,
        name=clean_name,
        color=color.strip()[:24] if color and color.strip() else None,
        owner_user_id=ctx.user_id,
        visibility=clean_vis,
        created_at=now_iso,
        updated_at=now_iso,
    )
    db.add(folder)
    db.flush()
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="folder.create",
            target_type="vault_folder",
            target_id=folder.id,
            metadata_json=json.dumps({"name": folder.name, "parent_id": folder.parent_id}),
        )
    )
    db.commit()
    db.refresh(folder)
    return _folder_dto(folder, doc_count=0, subfolder_count=0)


def update_vault_folder(
    db: Session,
    ctx: ViewerContext,
    folder_id: str,
    *,
    name: str | None = None,
    parent_id: str | None = None,
    update_parent_id: bool = False,
    color: str | None = None,
    update_color: bool = False,
    visibility: str | None = None,
) -> dict[str, Any]:
    folder = get_visible_folder_or_404(db, ctx, folder_id)
    if name is not None:
        clean_name = name.strip()[:120]
        if not clean_name:
            raise ApiError("VALIDATION_ERROR", "Folder name cannot be empty.", status_code=422)
        folder.name = clean_name
    if update_color:
        folder.color = color.strip()[:24] if color and color.strip() else None
    if visibility is not None:
        clean_vis = visibility.strip().lower()
        if clean_vis not in ("household", "private"):
            raise ApiError("VALIDATION_ERROR", "visibility must be 'household' or 'private'.", status_code=422)
        folder.visibility = clean_vis
    if update_parent_id:
        if parent_id is None or not str(parent_id).strip() or str(parent_id).strip().lower() == "root":
            folder.parent_id = None
        else:
            target_pid = str(parent_id).strip()
            if target_pid == folder.id:
                raise ApiError("VALIDATION_ERROR", "Folder cannot be moved into itself.", status_code=422)
            target_parent = get_visible_folder_or_404(db, ctx, target_pid)
            # Cycle detection: walk ancestors of target_parent
            cur: VaultFolder | None = target_parent
            seen_ids: set[str] = {folder.id}
            while cur is not None:
                if cur.id in seen_ids:
                    raise ApiError("VALIDATION_ERROR", "Cannot move a folder inside one of its descendants.", status_code=422)
                seen_ids.add(cur.id)
                cur = db.get(VaultFolder, cur.parent_id) if cur.parent_id else None
            folder.parent_id = target_parent.id

    folder.updated_at = utc_now_iso()
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="folder.update",
            target_type="vault_folder",
            target_id=folder.id,
            metadata_json=json.dumps({"name": folder.name, "parent_id": folder.parent_id}),
        )
    )
    db.commit()
    db.refresh(folder)
    doc_cnt = int(
        db.scalar(
            select(func.count(VaultDocument.id)).where(
                and_(VaultDocument.household_id == ctx.household_id, VaultDocument.folder_id == folder.id)
            )
        )
        or 0
    )
    sub_cnt = int(
        db.scalar(
            select(func.count(VaultFolder.id)).where(
                and_(VaultFolder.household_id == ctx.household_id, VaultFolder.parent_id == folder.id)
            )
        )
        or 0
    )
    return _folder_dto(folder, doc_count=doc_cnt, subfolder_count=sub_cnt)


def delete_vault_folder(db: Session, ctx: ViewerContext, folder_id: str) -> dict[str, Any]:
    """Delete a folder while safely re-parenting child docs and subfolders to folder.parent_id."""
    folder = get_visible_folder_or_404(db, ctx, folder_id)
    if folder.owner_user_id != ctx.user_id and folder.visibility == "private":
        raise ApiError("FORBIDDEN", "Only the folder owner can delete a private folder.", status_code=403)
    new_parent_id = folder.parent_id
    reparented_docs = 0
    for child_doc in db.scalars(
        select(VaultDocument).where(
            and_(VaultDocument.household_id == ctx.household_id, VaultDocument.folder_id == folder.id)
        )
    ):
        child_doc.folder_id = new_parent_id
        reparented_docs += 1
    reparented_folders = 0
    for child_folder in db.scalars(
        select(VaultFolder).where(
            and_(VaultFolder.household_id == ctx.household_id, VaultFolder.parent_id == folder.id)
        )
    ):
        child_folder.parent_id = new_parent_id
        reparented_folders += 1

    db.delete(folder)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="folder.delete",
            target_type="vault_folder",
            target_id=folder_id,
            metadata_json=json.dumps(
                {"reparented_docs": reparented_docs, "reparented_folders": reparented_folders, "new_parent_id": new_parent_id}
            ),
        )
    )
    db.commit()
    return {
        "deleted": True,
        "id": folder_id,
        "reparented_docs": reparented_docs,
        "reparented_folders": reparented_folders,
    }


def _index_tax_packet_subdocs(*args: Any, **kwargs: Any) -> Any:
    from app.services.rag_preview import index_tax_packet_subdocs

    return index_tax_packet_subdocs(*args, **kwargs)


def _reanalyze_documents(*args: Any, **kwargs: Any) -> Any:
    from app.services.rag_preview import reanalyze_documents

    return reanalyze_documents(*args, **kwargs)
