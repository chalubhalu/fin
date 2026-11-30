"""100% Local Encrypted Document Vault & BM25 RAG Service over SQLCipher (v0.14.0)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, AuditLog, DocumentChunk, DocumentNote, PaystubSnapshot, User, VaultDocument
from app.db.repository import ScopeType, ViewerContext
from app.errors import ApiError
from app.services.pdf_parser import MAX_PDF_BYTES, extract_pdf_text

VALID_CATEGORIES = (
    "paystubs_w2",
    "tax_returns",
    "bank_credit_statements",
    "portfolio_statements",
    "insurance_benefits",
    "other",
)
VALID_DIRECTIVE_TAGS = ("general", "tax_hint", "cashflow_hint", "forecast_hint", "ignore_item")
ALLOWED_DOC_EXTS = {".pdf", ".txt", ".md", ".csv", ".xlsx", ".ofx", ".qfx", ".png", ".jpg", ".jpeg", ".webp"}
MAX_BATCH_UPLOAD_FILES = 20

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _term_freq_json(text: str) -> tuple[str, int]:
    tokens = tokenize(text)
    counts = Counter(tokens)
    return json.dumps(dict(counts)), len(tokens)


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


def classify_document_category(filename: str, extracted_text: str) -> str:
    """Deterministically classify a document from its filename and extracted text."""
    ext = Path(filename).suffix.lower()
    if ext in (".ofx", ".qfx"):
        return "bank_credit_statements"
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
        ("bank_credit_statements", ("checking", "savings", "credit card", "statement balance", "minimum payment", "ending balance", "beginning balance", "chase", "amex", "bank")),
    ]
    for cat, keywords in rules:
        if any(kw in haystack for kw in keywords):
            return cat
    return "other"


def _chunk_text(text: str, max_chars: int = 900) -> list[str]:
    cleaned = text.strip()
    if not cleaned:
        return []
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    chunks: list[str] = []
    buf: list[str] = []
    buf_len = 0
    for ln in lines:
        if buf and buf_len + len(ln) + 1 > max_chars:
            chunks.append("\n".join(buf))
            buf = [ln]
            buf_len = len(ln)
        else:
            buf.append(ln)
            buf_len += len(ln) + 1
    if buf:
        chunks.append("\n".join(buf))
    return chunks


def extract_document_text(filename: str, content: bytes) -> str:
    if len(content) > MAX_PDF_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "Document exceeds 10 MB limit.", status_code=413)
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_DOC_EXTS:
        raise ApiError("VALIDATION_ERROR", f"Unsupported file extension {ext!r}. Allowed: .pdf, .txt, .md, .csv, .xlsx, .ofx, .qfx", status_code=422)
    if ext == ".pdf":
        return extract_pdf_text(content)
    if ext == ".xlsx":
        from app.services.xlsx_parser import extract_xlsx_text

        return extract_xlsx_text(content)
    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        return ""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("latin-1")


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


def _document_dto(
    doc: VaultDocument,
    notes: list[DocumentNote],
    users_map: dict[str, str],
) -> dict[str, Any]:
    summary_obj = json.loads(doc.structured_summary_json) if doc.structured_summary_json else None
    pipeline = summary_obj.get("_pipeline", {}) if isinstance(summary_obj, dict) else {}
    note_dtos = [_note_dto(n, users_map) for n in notes]
    return {
        "id": doc.id,
        "household_id": doc.household_id,
        "owner_user_id": doc.owner_user_id,
        "owner_display_name": users_map.get(doc.owner_user_id, "Member"),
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
        "pending_clarifications": pipeline.get("pending_clarifications", []),
        "has_raw_file": doc.raw_content is not None,
        "raw_text_char_count": doc.raw_text_char_count,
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
) -> dict[str, Any]:
    if category not in VALID_CATEGORIES:
        category = "other"
    if visibility not in ("household", "private"):
        visibility = "household"
    if directive_tag not in VALID_DIRECTIVE_TAGS:
        directive_tag = "general"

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

    extracted_text = raw_text if raw_text is not None else extract_document_text(safe_name, content_bytes)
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
        index_tax_packet_subdocs(db, ctx.household_id, doc.id, pkt)

    if commit:
        db.commit()
        db.refresh(doc)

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
        and cached.get("sub_documents")
    ):
        return cached

    content_bytes = bytes(doc.raw_content) if doc.raw_content else None
    extracted_text = ""
    if content_bytes:
        try:
            extracted_text = extract_document_text(doc.filename, content_bytes)
        except Exception:
            extracted_text = ""
    if not extracted_text:
        extracted_text = "\n".join(
            c.content
            for c in db.scalars(
                select(DocumentChunk)
                .where(and_(DocumentChunk.document_id == doc.id, DocumentChunk.source_type == "document_text"))
                .order_by(DocumentChunk.chunk_index.asc())
            )
        )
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
            prof_next = TaxProfile(household_id=doc.household_id, tax_year=next_yr, filing_status="mfj", state="CA")
            db.add(prof_next)
            db.flush()
        if fed_tax > 0:
            prof_next.prior_year_fed_tax_minor = fed_tax
        if ca_tax > 0:
            prof_next.prior_year_ca_tax_minor = ca_tax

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


def list_documents(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: ScopeType = "household",
    category: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    stmt = _scoped_documents_stmt(ctx, scope).order_by(VaultDocument.document_date.desc(), VaultDocument.version_number.desc(), VaultDocument.created_at.desc())
    if category and category in VALID_CATEGORIES:
        stmt = stmt.where(VaultDocument.category == category)
    docs = list(db.scalars(stmt))

    doc_ids = [d.id for d in docs]
    notes_by_doc: dict[str, list[DocumentNote]] = {d_id: [] for d_id in doc_ids}
    if doc_ids:
        for n in db.scalars(
            select(DocumentNote).where(DocumentNote.document_id.in_(doc_ids)).order_by(DocumentNote.created_at.desc())
        ):
            notes_by_doc[n.document_id].append(n)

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
        result_docs.append(_document_dto(d, d_notes, users_map))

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
    if not chunks:
        return []

    n_docs = len(chunks)
    avg_dl = sum(max(1, c.token_count) for c in chunks) / n_docs
    k1 = 1.5
    b = 0.75

    parsed_tfs: list[tuple[DocumentChunk, dict[str, int]]] = []
    df: Counter[str] = Counter()
    unique_q = list(dict.fromkeys(q_tokens))
    for c in chunks:
        tf = json.loads(c.term_freq_json or "{}")
        parsed_tfs.append((c, tf))
        for qt in unique_q:
            if tf.get(qt, 0) > 0:
                df[qt] += 1

    scored: list[tuple[float, DocumentChunk, VaultDocument]] = []
    for c, tf in parsed_tfs:
        dl = max(1, c.token_count)
        score = 0.0
        for qt in unique_q:
            freq = tf.get(qt, 0)
            if freq <= 0:
                continue
            idf = math.log((n_docs - df[qt] + 0.5) / (df[qt] + 0.5) + 1.0)
            num = freq * (k1 + 1.0)
            den = freq + k1 * (1.0 - b + b * (dl / avg_dl))
            score += idf * (num / den)

        if score <= 0:
            continue

        doc = docs[c.document_id]
        if c.source_type == "user_note":
            score *= 1.6
        elif c.source_type == "sub_document":
            score *= 1.35
        elif c.source_type == "structured_summary":
            score *= 1.25
        score += 0.01 * doc.version_number
        scored.append((score, c, doc))

    scored.sort(key=lambda item: (item[0], item[2].document_date, item[2].version_number), reverse=True)

    citations: list[dict[str, Any]] = []
    for score, c, doc in scored[: max(1, min(20, top_k))]:
        snippet = c.content.strip().replace("\n", " ")
        if len(snippet) > 260:
            snippet = snippet[:257] + "..."
        page_m = re.search(r"pp?\.\s*(\d+)", c.section_label or "")
        page_start = int(page_m.group(1)) if page_m else None
        citation_label = (
            f"{doc.title} › {c.section_label}"
            if c.source_type == "sub_document"
            else c.section_label
        )
        citations.append(
            {
                "document_id": doc.id,
                "title": doc.title,
                "category": doc.category,
                "document_date": doc.document_date,
                "version_number": doc.version_number,
                "section_label": c.section_label,
                "citation_label": citation_label,
                "page_start": page_start,
                "snippet": snippet,
                "score": round(score, 3),
                "is_user_note": c.source_type == "user_note",
            }
        )
    return citations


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

    import os
    import httpx
    from app.services.egress_monitor import egress_monitor

    ollama_model = (os.environ.get("FIN_OLLAMA_MODEL") or "").strip()
    if ollama_model:
        ollama_url = "http://127.0.0.1:11434/api/generate"
        allowed, _reason = egress_monitor.check_outbound(ollama_url, provider="ollama", method="POST")
        if allowed:
            ctx_lines = "\n".join(f"- [{c.get('citation_label') or c['title']}] {c['snippet']}" for c in citations)
            prompt = f"Answer concisely using only these local vault excerpts:\n{ctx_lines}\n\nQuestion: {query}"
            try:
                with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                    resp = client.post(ollama_url, json={"model": ollama_model, "prompt": prompt, "stream": False})
                egress_monitor.record_allowed(
                    ollama_url,
                    provider="ollama",
                    method="POST",
                    status_code=resp.status_code,
                    bytes_received=len(resp.content or b""),
                )
                if resp.status_code == 200:
                    gen = str((resp.json() or {}).get("response") or "").strip()
                    if gen:
                        answer = gen
            except Exception:
                pass

    return {
        "query": query,
        "scope": scope,
        "answer": answer,
        "citations": citations,
    }


def _mime_type_for_ext(file_ext: str) -> str:
    ext = (file_ext or "").lower()
    if ext == ".pdf":
        return "application/pdf"
    if ext == ".csv":
        return "text/csv; charset=utf-8"
    if ext == ".xlsx":
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if ext == ".png":
        return "image/png"
    if ext in (".jpg", ".jpeg"):
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    return "text/plain; charset=utf-8"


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
        "mime_type": _mime_type_for_ext(doc.file_ext),
        "structured_summary": doc_dto["structured_summary"],
        "notes": doc_dto["notes"],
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
    return {
        "scanned": len(docs),
        "updated": updated,
        "routed_counts": routed_counts,
        "results": results,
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

    return reanalyze_documents(db, ctx, doc_id=doc_id)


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

    agg_reanalyze = reanalyze_documents(db, ctx, doc_id=doc.id)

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
                sib_res = reanalyze_documents(db, ctx, doc_id=sib.id)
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
) -> dict[str, Any]:
    """Update a visible document's title/filename and propagate title changes to linked paystubs."""
    doc = get_visible_document_or_404(db, ctx, doc_id)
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
            metadata_json=json.dumps({"title": doc.title, "filename": doc.filename}),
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
