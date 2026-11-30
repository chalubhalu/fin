"""Local Watch-Folder Real-Time Statement Scanner Service (v0.11.0, SEC-09)."""

from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import InboxConfig, InboxItem
from app.errors import ApiError
from app.services.pdf_parser import MAX_PDF_BYTES
from app.services.statement_scanner import scan_statement_bytes

_ALLOWED_SUFFIXES = {".pdf", ".csv", ".xlsx", ".ofx", ".qfx"}
_BLOCKED_EXACT_DIRS = {
    "/",
    "/etc",
    "/system",
    "/usr",
    "/bin",
    "/sbin",
    "/var",
    "/private",
    "/private/etc",
    "/library",
    "/applications",
    "/dev",
    "/proc",
    "/sys",
}


def validate_watch_dir(raw_dir: str) -> Path:
    """Strictly validate watch_dir against path traversal and system directories (SEC-09)."""
    cleaned = raw_dir.strip()
    if not cleaned or "\x00" in cleaned:
        raise ApiError("VALIDATION_ERROR", "watch_dir must be a non-empty path.", status_code=422)

    parts = Path(cleaned).parts
    if ".." in parts:
        raise ApiError("VALIDATION_ERROR", "Path traversal ('..') is not allowed in watch_dir.", status_code=422)

    expanded = Path(cleaned).expanduser()
    resolved = expanded.resolve(strict=False)
    low = str(resolved).lower()
    if low in _BLOCKED_EXACT_DIRS or any(low.startswith(prefix + "/") for prefix in ("/etc", "/system", "/usr", "/bin", "/sbin", "/private/etc", "/dev", "/proc", "/sys")):
        raise ApiError("VALIDATION_ERROR", "watch_dir cannot point to a system directory.", status_code=422)

    home_resolved = Path.home().resolve()
    tmp_resolved = Path(tempfile.gettempdir()).resolve()
    if not (
        resolved == home_resolved
        or home_resolved in resolved.parents
        or resolved == tmp_resolved
        or tmp_resolved in resolved.parents
    ):
        raise ApiError(
            "VALIDATION_ERROR",
            "watch_dir must be inside your home directory (e.g. ~/FinInbox) or temporary workspace.",
            status_code=422,
        )
    return resolved


def get_or_create_inbox_config(db: Session, household_id: str) -> InboxConfig:
    cfg = db.scalar(select(InboxConfig).where(InboxConfig.household_id == household_id))
    if cfg is None:
        cfg = InboxConfig(household_id=household_id, enabled=False, watch_dir="~/FinInbox")
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def scan_watch_folder(db: Session, household_id: str) -> dict[str, Any]:
    """Scan watch_dir for new .pdf/.csv/.ofx/.qfx files <= 10 MB, deduped by SHA-256."""
    cfg = get_or_create_inbox_config(db, household_id)
    resolved_dir = validate_watch_dir(cfg.watch_dir)
    resolved_dir.mkdir(parents=True, exist_ok=True)

    from sqlalchemy import func
    from app.db.models import VaultDocument

    existing_hashes = set(
        db.scalars(select(InboxItem.file_sha256).where(InboxItem.household_id == household_id))
    ) | set(
        db.scalars(select(VaultDocument.sha256).where(VaultDocument.household_id == household_id))
    )
    existing_filenames = set(
        db.scalars(select(func.lower(InboxItem.filename)).where(InboxItem.household_id == household_id))
    ) | set(
        db.scalars(select(func.lower(VaultDocument.filename)).where(VaultDocument.household_id == household_id))
    )

    scanned_files = 0
    new_items = 0
    now_iso = datetime.now(timezone.utc).isoformat()

    for entry in sorted(resolved_dir.iterdir(), key=lambda p: p.name):
        if entry.is_symlink() or not entry.is_file():
            continue
        entry_resolved = entry.resolve()
        if resolved_dir not in entry_resolved.parents:
            continue
        if entry.suffix.lower() not in _ALLOWED_SUFFIXES:
            continue

        try:
            if entry.stat().st_size > MAX_PDF_BYTES:
                continue
            content = entry.read_bytes()
        except OSError:
            continue

        if len(content) > MAX_PDF_BYTES:
            continue

        scanned_files += 1
        sha = hashlib.sha256(content).hexdigest()
        if sha in existing_hashes or entry.name.strip().lower() in existing_filenames:
            continue
        existing_hashes.add(sha)
        existing_filenames.add(entry.name.strip().lower())

        try:
            preview = scan_statement_bytes(db=db, filename=entry.name, content=content)
        except ApiError:
            continue

        diag = preview.get("diagnostics", {})
        item = InboxItem(
            household_id=household_id,
            filename=entry.name,
            file_sha256=sha,
            statement_kind=preview.get("statement_kind", "bank"),
            detected_institution=preview.get("detected_institution"),
            extracted_tx_count=int(diag.get("extracted_tx_count", 0)),
            extracted_holding_count=int(diag.get("extracted_holding_count", 0)),
            ending_balance_minor=preview.get("ending_balance_minor"),
            preview_token=preview["preview_token"],
            preview_json=json.dumps(preview),
            status="pending",
            scanned_at=now_iso,
        )
        db.add(item)
        existing_hashes.add(sha)
        new_items += 1

    cfg.last_scanned_at = now_iso
    db.commit()

    pending_count = len(
        list(
            db.scalars(
                select(InboxItem.id).where(
                    and_(InboxItem.household_id == household_id, InboxItem.status == "pending")
                )
            )
        )
    )
    return {
        "scanned_files": scanned_files,
        "new_items": new_items,
        "pending_count": pending_count,
        "last_scanned_at": now_iso,
    }
