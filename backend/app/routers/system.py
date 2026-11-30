"""System deployment status and encrypted backup/verify router (v0.5)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import Settings, get_app_settings
from app.db.repository import ScopeType, ViewerContext
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.backup_service import (
    create_encrypted_backup,
    create_sync_encrypted_backup,
    list_sync_backups,
    set_backup_dir,
    verify_encrypted_backup,
    verify_sync_encrypted_backup,
)
from app.services.egress_monitor import egress_monitor
from app.services.finance_audit_service import run_first_principles_audit

router = APIRouter(prefix="/api/v1", tags=["system"])


class PrivacyEgressUpdateRequest(BaseModel):
    strict_offline_mode: bool


class BackupDirUpdateRequest(BaseModel):
    backup_dir: str


class BackupVerifyPathRequest(BaseModel):
    path: str


@router.get("/system/deployment-status")
def get_deployment_status(
    request: Request,
    _ctx: ViewerContext = Depends(get_viewer_context),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    trusted_proto = getattr(request.state, "trusted_proto", "http")
    return {
        "version": settings.app_version,
        "deployment_mode": settings.deployment_mode,
        "remote_proxy": settings.remote_proxy if settings.deployment_mode == "remote" else "none",
        "public_origin": settings.public_origin if settings.deployment_mode == "remote" else None,
        "tls_active": settings.deployment_mode == "remote" or trusted_proto == "https",
        "idle_timeout_seconds": settings.idle_timeout_seconds,
    }


@router.post("/vault/backup")
def post_vault_backup(
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    runtime = request.app.state.vault_runtime
    if not runtime.is_unlocked or runtime.dek is None:
        raise ApiError("VAULT_LOCKED", "Vault is locked.", status_code=401)
    bundle, filename = create_encrypted_backup(db, ctx, settings, bytes(runtime.dek))
    return Response(
        content=bundle,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/vault/backup/verify")
async def post_vault_backup_verify(
    request: Request,
    file: UploadFile = File(...),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    runtime = request.app.state.vault_runtime
    if not runtime.is_unlocked or runtime.dek is None:
        raise ApiError("VAULT_LOCKED", "Vault is locked.", status_code=401)
    content = await file.read(settings.max_backup_bytes + 1)
    if len(content) > settings.max_backup_bytes:
        raise ApiError("PAYLOAD_TOO_LARGE", "Backup file exceeds 50 MB limit.", status_code=413)
    return verify_encrypted_backup(db, ctx, bytes(runtime.dek), content)


@router.get("/system/finance-audit")
def get_system_finance_audit(
    scope: ScopeType = Query("household"),
    month: str | None = Query(None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    return run_first_principles_audit(db, ctx, scope=scope, month=month)


@router.get("/system/privacy-egress")
def get_privacy_egress(
    _ctx: ViewerContext = Depends(get_viewer_context),
) -> dict:
    return egress_monitor.get_status()


@router.put("/system/privacy-egress")
def put_privacy_egress(
    payload: PrivacyEgressUpdateRequest,
    _ctx: ViewerContext = Depends(get_viewer_context),
) -> dict:
    egress_monitor.set_strict_offline_mode(payload.strict_offline_mode)
    return egress_monitor.get_status()


@router.get("/system/scheduler-status")
def get_scheduler_status(
    request: Request,
    _ctx: ViewerContext = Depends(get_viewer_context),
) -> dict:
    scheduler = getattr(request.app.state, "autonomous_scheduler", None)
    if scheduler is None:
        return {
            "state": "disabled",
            "enabled": False,
            "market_open": False,
            "last_quote_sync_at": None,
            "last_plaid_sync_at": None,
            "last_inbox_event_at": None,
            "watched_inbox_path": None,
        }
    return scheduler.get_status()


@router.get("/system/backups")
def get_system_backups(
    _ctx: ViewerContext = Depends(get_viewer_context),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return list_sync_backups(settings)


@router.put("/system/backups/settings")
def put_system_backups_settings(
    payload: BackupDirUpdateRequest,
    _ctx: ViewerContext = Depends(get_viewer_context),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    set_backup_dir(settings, payload.backup_dir)
    return list_sync_backups(settings)


@router.post("/system/backups", status_code=201)
def post_system_backups(
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    runtime = request.app.state.vault_runtime
    if not runtime.is_unlocked or runtime.dek is None:
        raise ApiError("VAULT_LOCKED", "Vault is locked.", status_code=401)
    return create_sync_encrypted_backup(db, ctx, settings)


@router.post("/system/backups/verify")
def post_system_backups_verify(
    payload: BackupVerifyPathRequest,
    _ctx: ViewerContext = Depends(get_viewer_context),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return verify_sync_encrypted_backup(payload.path, settings)
