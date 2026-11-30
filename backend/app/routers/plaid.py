"""Plaid Link, Config, Exchange & Account Reconciliation Router (v1.9.0)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.plaid_service import (
    create_link_token,
    exchange_public_token,
    finalize_plaid_connection,
    get_plaid_config,
    remap_plaid_connection,
    save_plaid_config,
)

router = APIRouter(prefix="/api/v1", tags=["plaid"])


def _require_dek(request: Request) -> bytes:
    dek = request.app.state.vault_runtime.dek
    if dek is None:
        raise ApiError("VAULT_LOCKED", "Vault is locked.", status_code=401)
    return bytes(dek)


class PlaidConfigPutRequest(BaseModel):
    client_id: str | None = Field(default=None, max_length=128)
    secret: str | None = Field(default=None, max_length=128)
    env: Literal["sandbox", "production"] = "sandbox"


class PlaidLinkTokenRequest(BaseModel):
    connection_id: str | None = None
    products: list[str] | None = None


class PlaidExchangeRequest(BaseModel):
    public_token: str = Field(min_length=1, max_length=256)
    institution_name: str | None = None
    institution_id: str | None = None


class PlaidAccountMappingItem(BaseModel):
    plaid_account_id: str
    action: Literal["link_existing", "create_new", "skip"]
    existing_account_id: str | None = None
    visibility: Literal["household", "private"] = "household"


class PlaidFinalizeRequest(BaseModel):
    mappings: list[PlaidAccountMappingItem]


@router.get("/plaid/config")
def get_plaid_config_endpoint(
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_plaid_config(db, ctx, dek=_require_dek(request))


@router.put("/plaid/config")
def put_plaid_config_endpoint(
    payload: PlaidConfigPutRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return save_plaid_config(
        db, ctx, _require_dek(request), client_id=payload.client_id, secret=payload.secret, env=payload.env
    )


@router.post("/plaid/link-token")
def post_plaid_link_token(
    payload: PlaidLinkTokenRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_link_token(
        db,
        ctx,
        _require_dek(request),
        request.app.state.plaid_transport,
        connection_id=payload.connection_id,
        products=payload.products,
    )


@router.post("/plaid/exchange", status_code=201)
def post_plaid_exchange(
    payload: PlaidExchangeRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return exchange_public_token(
        db,
        ctx,
        _require_dek(request),
        request.app.state.plaid_transport,
        public_token=payload.public_token,
        institution_name=payload.institution_name,
        institution_id=payload.institution_id,
    )


@router.post("/plaid/connections/{connection_id}/finalize")
async def post_plaid_finalize(
    connection_id: str,
    payload: PlaidFinalizeRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = finalize_plaid_connection(
        db,
        ctx,
        _require_dek(request),
        request.app.state.plaid_transport,
        connection_id=connection_id,
        mappings=[m.model_dump() for m in payload.mappings],
    )
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["accounts", "connections", "transactions", "portfolio", "net-worth", "cashflow", "overview"]},
    )
    return res


@router.post("/plaid/connections/{connection_id}/remap")
def post_plaid_remap(
    connection_id: str,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return remap_plaid_connection(
        db,
        ctx,
        _require_dek(request),
        request.app.state.plaid_transport,
        connection_id=connection_id,
    )
