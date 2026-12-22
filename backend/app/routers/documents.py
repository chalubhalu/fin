"""Encrypted Document Vault, Versioned Notes & Local BM25 RAG Router (v0.14.0)."""

from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.repository import ViewerContext, validate_scope
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.pdf_parser import MAX_PDF_BYTES
from app.services.rag_service import (
    MAX_BATCH_UPLOAD_FILES,
    add_document_note,
    ask_documents,
    create_and_link_account,
    create_vault_folder,
    delete_document,
    delete_document_note,
    delete_vault_folder,
    get_document_content,
    get_document_preview,
    get_document_sub_documents,
    link_document_account,
    list_documents,
    list_vault_folders,
    reanalyze_documents,
    register_vault_document,
    register_vault_documents_batch,
    search_documents,
    update_document_metadata,
    update_vault_folder,
)

router = APIRouter(prefix="/api/v1", tags=["documents"])


class DocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    filename: str | None = Field(default=None, min_length=1, max_length=240)
    category: str | None = Field(default=None, min_length=1, max_length=64)
    document_date: str | None = Field(default=None, min_length=8, max_length=32)
    visibility: str | None = Field(default=None, min_length=1, max_length=24)
    series_key: str | None = Field(default=None, min_length=1, max_length=120)
    folder_id: str | None = None


class FolderCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = None
    color: str | None = Field(default=None, max_length=24)
    visibility: Literal["household", "private"] = "household"


class FolderUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id: str | None = None
    color: str | None = Field(default=None, max_length=24)
    visibility: Literal["household", "private"] | None = None


class NoteCreateRequest(BaseModel):
    note_text: str = Field(min_length=1, max_length=4000)
    directive_tag: Literal["general", "tax_hint", "cashflow_hint", "forecast_hint", "ignore_item"] = "general"


class AskDocumentsRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    scope: Literal["household", "mine", "partner"] = "household"
    category: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)


class LinkAccountRequest(BaseModel):
    account_id: str | None = None
    category: str | None = None


class CreateAndLinkAccountRequest(BaseModel):
    name: str | None = None
    account_class: str | None = None
    account_type: str | None = None
    institution_id: str | None = None
    mask_last4: str | None = None
    visibility: Literal["household", "private"] = "household"


@router.get("/documents")
def get_documents(
    scope: str = Query(default="household"),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None),
    folder_id: str | None = Query(default=None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_documents(db, ctx, scope=validate_scope(scope), category=category, q=q, folder_id=folder_id)


@router.get("/documents/folders")
def get_document_folders(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_vault_folders(db, ctx, scope=validate_scope(scope))


@router.post("/documents/folders", status_code=201)
def post_document_folder(
    payload: FolderCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_vault_folder(
        db,
        ctx,
        name=payload.name,
        parent_id=payload.parent_id,
        color=payload.color,
        visibility=payload.visibility,
    )


@router.patch("/documents/folders/{folder_id}")
def patch_document_folder(
    folder_id: str,
    payload: FolderUpdateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_vault_folder(
        db,
        ctx,
        folder_id,
        name=payload.name,
        parent_id=payload.parent_id,
        update_parent_id="parent_id" in payload.model_fields_set,
        color=payload.color,
        update_color="color" in payload.model_fields_set,
        visibility=payload.visibility,
    )


@router.delete("/documents/folders/{folder_id}")
def delete_document_folder(
    folder_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_vault_folder(db, ctx, folder_id)


@router.get("/documents/insights")
def get_documents_insights(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.vault_intelligence import compute_vault_insights

    return compute_vault_insights(db, ctx, scope=validate_scope(scope))


@router.post("/documents/upload", status_code=201)
async def post_documents_upload(
    request: Request,
    file: UploadFile = File(...),
    category: str = Form(...),
    title: str | None = Form(default=None),
    document_date: str | None = Form(default=None),
    series_key: str | None = Form(default=None),
    visibility: str = Form(default="household"),
    note_text: str | None = Form(default=None),
    directive_tag: str = Form(default="general"),
    allow_new_version: bool = Form(default=False),
    folder_id: str | None = Form(default=None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await file.read(MAX_PDF_BYTES + 1)
    if len(content) > MAX_PDF_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "Document exceeds 10 MB limit.", status_code=413)
    res = register_vault_document(
        db,
        ctx,
        filename=file.filename or "document.pdf",
        content_bytes=content,
        category=category,
        title=title,
        document_date=document_date,
        series_key=series_key,
        visibility=visibility,
        note_text=note_text,
        directive_tag=directive_tag,
        auto_route=True,
        allow_new_version=allow_new_version,
        folder_id=folder_id,
    )
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": res.get("routed_targets", ["rag"])},
    )
    return res


@router.post("/documents/upload-batch")
async def post_documents_upload_batch(
    request: Request,
    files: list[UploadFile] = File(...),
    category: str = Form(default="auto"),
    visibility: str = Form(default="household"),
    document_date: str | None = Form(default=None),
    note_text: str | None = Form(default=None),
    directive_tag: str = Form(default="general"),
    allow_new_version: bool = Form(default=False),
    folder_id: str | None = Form(default=None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if len(files) == 0 or len(files) > MAX_BATCH_UPLOAD_FILES:
        raise ApiError(
            "VALIDATION_ERROR",
            f"Batch upload requires between 1 and {MAX_BATCH_UPLOAD_FILES} files.",
            status_code=422,
        )
    file_tuples: list[tuple[str, bytes]] = []
    for f in files:
        content = await f.read(MAX_PDF_BYTES + 1)
        file_tuples.append((f.filename or "document.pdf", content))
    res = register_vault_documents_batch(
        db,
        ctx,
        files=file_tuples,
        category=category,
        visibility=visibility,
        document_date=document_date,
        note_text=note_text,
        directive_tag=directive_tag,
        allow_new_version=allow_new_version,
        folder_id=folder_id,
    )
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["tax", "cashflow", "portfolio", "transactions", "rag"]},
    )
    return res


@router.post("/documents/{doc_id}/notes", status_code=201)
def post_document_note(
    doc_id: str,
    payload: NoteCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return add_document_note(db, ctx, doc_id, note_text=payload.note_text, directive_tag=payload.directive_tag)


@router.delete("/documents/{doc_id}/notes/{note_id}")
def delete_document_note_endpoint(
    doc_id: str,
    note_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_document_note(db, ctx, doc_id, note_id)


@router.delete("/documents/{doc_id}")
def delete_document_endpoint(
    doc_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_document(db, ctx, doc_id)


@router.post("/documents/ask")
def post_documents_ask(
    payload: AskDocumentsRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ask_documents(
        db,
        ctx,
        query=payload.query,
        scope=validate_scope(payload.scope),
        category=payload.category,
        top_k=payload.top_k,
    )


@router.get("/documents/search")
def get_documents_search(
    q: str = Query(..., min_length=1, max_length=500),
    scope: str = Query(default="household"),
    category: str | None = Query(default=None),
    top_k: int = Query(default=10, ge=1, le=20),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "query": q,
        "scope": validate_scope(scope),
        "citations": search_documents(
            db,
            ctx,
            query=q,
            scope=validate_scope(scope),
            category=category,
            top_k=top_k,
        ),
    }


@router.post("/documents/reanalyze")
async def post_documents_reanalyze(
    request: Request,
    scope: str = Query(default="household"),
    only_unrouted: bool = Query(default=False),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = reanalyze_documents(db, ctx, scope=validate_scope(scope), only_unrouted=only_unrouted)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["tax", "cashflow", "portfolio", "transactions", "forecast", "rag"]},
    )
    return res


@router.post("/documents/{doc_id}/reanalyze")
async def post_document_reanalyze(
    doc_id: str,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = reanalyze_documents(db, ctx, doc_id=doc_id)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["tax", "cashflow", "portfolio", "transactions", "forecast", "rag"]},
    )
    return res


@router.post("/documents/{doc_id}/link-account")
async def post_document_link_account(
    doc_id: str,
    payload: LinkAccountRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = link_document_account(db, ctx, doc_id, account_id=payload.account_id, category=payload.category)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["tax", "cashflow", "portfolio", "transactions", "forecast", "rag"]},
    )
    return res


@router.post("/documents/{doc_id}/create-and-link-account")
async def post_document_create_and_link_account(
    doc_id: str,
    payload: CreateAndLinkAccountRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = create_and_link_account(db, ctx, doc_id, **payload.model_dump())
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["accounts", "tax", "cashflow", "portfolio", "transactions", "forecast", "rag"]},
    )
    return res


@router.patch("/documents/{doc_id}")
def patch_document_endpoint(
    doc_id: str,
    payload: DocumentUpdateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_document_metadata(
        db,
        ctx,
        doc_id,
        title=payload.title,
        filename=payload.filename,
        category=payload.category,
        document_date=payload.document_date,
        visibility=payload.visibility,
        series_key=payload.series_key,
        folder_id=payload.folder_id,
        update_folder_id="folder_id" in payload.model_fields_set,
    )


@router.get("/documents/{doc_id}/preview")
def get_document_preview_endpoint(
    doc_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_document_preview(db, ctx, doc_id)


@router.get("/documents/{doc_id}/sub-documents")
def get_document_sub_documents_endpoint(
    doc_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_document_sub_documents(db, ctx, doc_id)


@router.get("/documents/{doc_id}/thumbnail")
def get_document_thumbnail_endpoint(
    doc_id: str,
    max_width: int = Query(default=640, ge=160, le=1200),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> Response:
    from app.services.rag_preview import render_document_thumbnail

    png_bytes, mime_type = render_document_thumbnail(db, ctx, doc_id, max_width=max_width)
    return Response(
        content=png_bytes,
        media_type=mime_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents/{doc_id}/pages/{page_num}")
def get_document_pdf_page_endpoint(
    doc_id: str,
    page_num: int,
    scale: float = Query(default=1.75, ge=0.75, le=2.5),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> Response:
    from app.services.rag_preview import render_pdf_page

    png_bytes, mime_type = render_pdf_page(db, ctx, doc_id, page_num, scale=scale)
    return Response(
        content=png_bytes,
        media_type=mime_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents/{doc_id}/content")
def get_document_content_endpoint(
    doc_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> Response:
    raw_bytes, mime_type, filename = get_document_content(db, ctx, doc_id)
    safe_fn = re.sub(r'[^A-Za-z0-9._ -]+', "_", filename or "document")[:160]
    return Response(
        content=raw_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{safe_fn}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
