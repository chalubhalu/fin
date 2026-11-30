"""Connectors catalog router."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.db.repository import ViewerContext
from app.security.auth import get_viewer_context
from app.services.catalog import PRIORITY_INSTITUTIONS

router = APIRouter(prefix="/api/v1", tags=["connectors"])


@router.get("/connectors/catalog")
def get_connectors_catalog(_ctx: ViewerContext = Depends(get_viewer_context)) -> dict:
    return {"institutions": PRIORITY_INSTITUTIONS}
