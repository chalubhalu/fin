"""Health endpoint (unauthenticated, zero PII)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.config import Settings, get_app_settings
from app.services.vault_service import is_vault_initialized

router = APIRouter(prefix="/api/v1", tags=["health"])


@router.get("/health")
def get_health(request: Request, settings: Settings = Depends(get_app_settings)) -> dict:
    runtime = request.app.state.vault_runtime
    return {
        "status": "ok",
        "version": settings.app_version,
        "vault_initialized": is_vault_initialized(settings),
        "vault_unlocked": runtime.is_unlocked,
        "deployment_mode": settings.deployment_mode,
    }
