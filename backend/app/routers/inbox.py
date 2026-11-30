"""Local Watch-Folder Real-Time Scanner Router (v0.11.0)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import InboxItem
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.inbox_service import get_or_create_inbox_config, scan_watch_folder, validate_watch_dir

router = APIRouter(prefix="/api/v1", tags=["inbox"])


class InboxConfigUpdate(BaseModel):
    enabled: bool
    watch_dir: str


@router.get("/inbox/config")
def get_inbox_config(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    cfg = get_or_create_inbox_config(db, ctx.household_id)
    return {
        "enabled": cfg.enabled,
        "watch_dir": cfg.watch_dir,
        "last_scanned_at": cfg.last_scanned_at,
    }


@router.put("/inbox/config")
def put_inbox_config(
    payload: InboxConfigUpdate,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    resolved = validate_watch_dir(payload.watch_dir)
    if payload.enabled:
        resolved.mkdir(parents=True, exist_ok=True)
    cfg = get_or_create_inbox_config(db, ctx.household_id)
    cfg.enabled = payload.enabled
    cfg.watch_dir = payload.watch_dir.strip()
    db.commit()
    db.refresh(cfg)
    return {
        "enabled": cfg.enabled,
        "watch_dir": cfg.watch_dir,
        "last_scanned_at": cfg.last_scanned_at,
    }


@router.post("/inbox/scan")
async def post_inbox_scan(
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    result = scan_watch_folder(db, ctx.household_id)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "inbox.updated",
        {"new_items": result["new_items"], "pending_count": result["pending_count"]},
    )
    return result


@router.get("/inbox/pending")
def get_inbox_pending(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    items = list(
        db.scalars(
            select(InboxItem)
            .where(and_(InboxItem.household_id == ctx.household_id, InboxItem.status == "pending"))
            .order_by(InboxItem.scanned_at.desc())
        )
    )
    return {
        "items": [
            {
                "id": item.id,
                "filename": item.filename,
                "file_sha256": item.file_sha256,
                "statement_kind": item.statement_kind,
                "detected_institution": item.detected_institution,
                "extracted_tx_count": item.extracted_tx_count,
                "extracted_holding_count": item.extracted_holding_count,
                "ending_balance_minor": item.ending_balance_minor,
                "preview_token": item.preview_token,
                "scanned_at": item.scanned_at,
            }
            for item in items
        ]
    }


@router.delete("/inbox/pending/{item_id}")
def delete_inbox_pending(
    item_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    item = db.scalar(
        select(InboxItem).where(and_(InboxItem.id == item_id, InboxItem.household_id == ctx.household_id))
    )
    if item is None:
        raise ApiError("NOT_FOUND", "Inbox item not found.", status_code=404)
    item.status = "dismissed"
    db.commit()
    return {"deleted": True}
