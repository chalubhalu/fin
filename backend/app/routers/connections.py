"""Connections & Sync router (Tier A LocalSessionSync, Tier B SimpleFIN, Tier C BYOK)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.db.models import Account, InstitutionConnection
from app.db.repository import ViewerContext, get_owned_connection_or_404
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.connectors import (
    create_connection,
    delete_connection,
    reauth_connection,
    sync_connection,
)

router = APIRouter(prefix="/api/v1", tags=["connections"])


class ConnectionCreateRequest(BaseModel):
    institution_id: str = Field(min_length=1, max_length=64)
    connector_type: str = Field(min_length=1, max_length=32)
    display_name: str | None = Field(default=None, max_length=160)
    setup_token: str | None = None
    credentials: dict[str, Any] | None = None


def _connection_dto(db: Session, conn: InstitutionConnection) -> dict[str, Any]:
    count = db.scalar(
        select(func.count(Account.id)).where(
            and_(Account.connection_id == conn.id, Account.is_suppressed.is_(False))
        )
    ) or 0
    return {
        "id": conn.id,
        "institution_id": conn.institution_id,
        "connector_type": conn.connector_type,
        "display_name": conn.display_name,
        "status": conn.status,
        "status_message": conn.status_message,
        "last_synced_at": conn.last_synced_at,
        "consent_expires_at": conn.consent_expires_at,
        "logo_data_url": conn.logo_data_url,
        "account_count": int(count),
    }


def _require_dek(request: Request) -> bytes:
    runtime = request.app.state.vault_runtime
    if not runtime.is_unlocked or runtime.dek is None:
        raise ApiError("VAULT_LOCKED", "Vault is locked.", status_code=401)
    return bytes(runtime.dek)


@router.get("/connections")
def get_connections(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List connections strictly owned by ctx.user_id (SEC-26)."""
    conns = list(
        db.scalars(
            select(InstitutionConnection)
            .where(
                and_(
                    InstitutionConnection.household_id == ctx.household_id,
                    InstitutionConnection.owner_user_id == ctx.user_id,
                )
            )
            .order_by(InstitutionConnection.created_at.asc())
        )
    )
    return {"connections": [_connection_dto(db, c) for c in conns]}


@router.post("/connections", status_code=201)
def post_connection(
    payload: ConnectionCreateRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dek = _require_dek(request)
    transport = request.app.state.connector_transport
    conn = create_connection(
        db=db,
        ctx=ctx,
        dek=dek,
        transport=transport,
        institution_id=payload.institution_id,
        connector_type=payload.connector_type,
        display_name=payload.display_name,
        setup_token=payload.setup_token,
        credentials=payload.credentials,
    )
    return {"connection": _connection_dto(db, conn)}


@router.post("/connections/{connection_id}/sync")
async def post_connection_sync(
    connection_id: str,
    request: Request,
    batch: bool = Query(default=False),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dek = _require_dek(request)
    conn = get_owned_connection_or_404(db, ctx, connection_id)
    transport = request.app.state.connector_transport
    sse = request.app.state.sse_broker

    await sse.publish_to_user(
        ctx.user_id,
        "sync.progress",
        {"connection_id": conn.id, "institution_id": conn.institution_id, "stage": "fetching"},
    )
    result = sync_connection(
        db=db,
        ctx=ctx,
        dek=dek,
        transport=transport,
        conn=conn,
        plaid_transport=getattr(request.app.state, "plaid_transport", None),
        is_batch_sync=batch,
    )
    if result["status"] == "needs_reauth":
        await sse.publish_to_user(
            ctx.user_id,
            "connection.needs_reauth",
            {"connection_id": conn.id, "institution_id": conn.institution_id, "reason": conn.status_message},
        )
    else:
        await sse.publish_to_user(
            ctx.user_id,
            "sync.completed",
            {"connection_id": conn.id, "status": result["status"], "txns_added": result["txns_added"]},
        )
    return result


@router.post("/connections/{connection_id}/reauth")
def post_connection_reauth(
    connection_id: str,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dek = _require_dek(request)
    conn = get_owned_connection_or_404(db, ctx, connection_id)
    transport = request.app.state.connector_transport
    updated = reauth_connection(db=db, ctx=ctx, dek=dek, transport=transport, conn=conn)
    return {"connection": _connection_dto(db, updated)}


@router.post("/connections/{connection_id}/switch-to-statement")
async def post_connection_switch_to_statement(
    connection_id: str,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.plaid_service import switch_connection_to_statement

    updated = switch_connection_to_statement(db, ctx, connection_id)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["connections", "accounts"]},
    )
    return {"connection": _connection_dto(db, updated)}


@router.delete("/connections/{connection_id}")
def delete_connection_endpoint(
    connection_id: str,
    permanent: bool = Query(default=False),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    conn = get_owned_connection_or_404(db, ctx, connection_id)
    delete_connection(db, ctx, conn, permanent=permanent)
    return {"deleted": True}
