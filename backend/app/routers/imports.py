"""Guided CSV and OFX/QFX import router (SEC-09)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import Settings, get_app_settings
from app.db.repository import ViewerContext, get_owned_import_batch_or_404, get_visible_account_or_404
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.import_service import (
    IMPORT_PRESETS,
    commit_import,
    preview_import,
    undo_import_batch,
)

router = APIRouter(prefix="/api/v1", tags=["imports"])


class ImportCommitRequest(BaseModel):
    preview_token: str


@router.get("/imports/presets")
def get_import_presets(_ctx: ViewerContext = Depends(get_viewer_context)) -> dict:
    return {"presets": IMPORT_PRESETS}


@router.post("/imports/preview")
async def post_imports_preview(
    request: Request,
    file: UploadFile = File(...),
    account_id: str = Form(...),
    preset_id: str = Form(...),
    column_mapping_json: str | None = Form(default=None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    account = get_visible_account_or_404(db, ctx, account_id)
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise ApiError("PAYLOAD_TOO_LARGE", "Import file exceeds 10 MB limit.", status_code=413)
    return preview_import(
        db=db,
        store=request.app.state.import_store,
        user_id=ctx.user_id,
        account=account,
        preset_id=preset_id,
        content=content,
        column_mapping_json=column_mapping_json,
    )


@router.post("/imports/commit", status_code=201)
def post_imports_commit(
    payload: ImportCommitRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    return commit_import(
        db=db,
        store=request.app.state.import_store,
        user_id=ctx.user_id,
        household_id=ctx.household_id,
        preview_token=payload.preview_token,
    )


@router.delete("/imports/batches/{batch_id}")
def delete_import_batch(
    batch_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    batch = get_owned_import_batch_or_404(db, ctx, batch_id)
    return undo_import_batch(db, batch)
