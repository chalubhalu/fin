"""Universal Statement PDF + CSV/OFX Scanner router (v0.11.0)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.repository import ViewerContext, get_owned_account_or_404, get_visible_account_or_404
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.pdf_parser import MAX_PDF_BYTES
from app.services.statement_scanner import commit_statement_preview, scan_statement_bytes

router = APIRouter(prefix="/api/v1", tags=["statements"])


class StatementCommitRequest(BaseModel):
    preview_token: str
    account_id: str


@router.post("/statements/scan-preview")
async def post_statements_scan_preview(
    request: Request,
    file: UploadFile = File(...),
    account_id: str | None = Form(default=None),
    statement_kind_hint: str | None = Form(default=None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    if account_id:
        get_visible_account_or_404(db, ctx, account_id)
    content = await file.read(MAX_PDF_BYTES + 1)
    if len(content) > MAX_PDF_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "Statement file exceeds 10 MB limit.", status_code=413)

    preview = scan_statement_bytes(
        db=db,
        filename=file.filename or "statement.pdf",
        content=content,
        account_id=account_id,
        statement_kind_hint=statement_kind_hint,
    )
    request.app.state.statement_store.put(ctx.user_id, preview)
    return preview


@router.post("/statements/commit", status_code=201)
def post_statements_commit(
    payload: StatementCommitRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    account = get_owned_account_or_404(db, ctx, payload.account_id)
    return commit_statement_preview(
        db=db,
        store=request.app.state.statement_store,
        ctx=ctx,
        account=account,
        preview_token=payload.preview_token,
    )
