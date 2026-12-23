"""Health & Watchdog telemetry endpoints (unauthenticated, zero PII)."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, UTC
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.config import Settings, get_app_settings
from app.db.repository import ViewerContext, validate_scope
from app.security.auth import get_db, get_viewer_context
from app.services.finance_audit_service import read_last_account_qa_summary, run_finance_audit
from app.services.read_cache import cached_call
from app.services.vault_service import is_vault_initialized

router = APIRouter(prefix="/api/v1", tags=["health"])


def read_watchdog_telemetry() -> dict[str, Any]:
    """Read zero-PII watchdog telemetry file (if present) and attach live in-process PDFium check."""
    env_path = os.environ.get("FIN_WATCHDOG_STATE_PATH", "").strip()
    state_path = Path(env_path).expanduser() if env_path else (Path.home() / ".local" / "share" / "fin" / "watchdog.json")
    in_proc_pdfium = "pypdfium2" in sys.modules

    if not state_path.exists():
        return {
            "supervised": False,
            "in_process_pdfium_loaded": in_proc_pdfium,
            "last_account_qa": read_last_account_qa_summary(),
        }

    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raw = {}
    except Exception:
        return {
            "supervised": False,
            "in_process_pdfium_loaded": in_proc_pdfium,
            "last_account_qa": read_last_account_qa_summary(),
        }

    out: dict[str, Any] = dict(raw)
    out["in_process_pdfium_loaded"] = in_proc_pdfium
    out["last_account_qa"] = read_last_account_qa_summary()
    hb_raw = out.get("last_heartbeat_at")
    if isinstance(hb_raw, str) and hb_raw.strip():
        try:
            hb_dt = datetime.fromisoformat(hb_raw.replace("Z", "+00:00"))
            if hb_dt.tzinfo is None:
                hb_dt = hb_dt.replace(tzinfo=UTC)
            age = max(0.0, (datetime.now(UTC) - hb_dt).total_seconds())
            out["heartbeat_age_seconds"] = round(age, 1)
        except Exception:
            pass
    return out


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


@router.get("/system/watchdog")
def get_system_watchdog() -> dict[str, Any]:
    """Return zero-PII watchdog supervision telemetry and live in-process PDFium isolation status."""
    return read_watchdog_telemetry()


@router.get("/system/account-qa")
def get_system_account_qa(
    scope: str = Query("household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Run (or return cached) 27-check Real-Account Continuous Self-QA audit and update zero-PII summary."""
    valid_scope = validate_scope(scope)
    return cached_call(
        "account_qa",
        ctx,
        valid_scope,
        settings.app_version,
        lambda: run_finance_audit(db, ctx, valid_scope),
    )
