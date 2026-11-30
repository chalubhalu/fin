"""Encrypted backup export and integrity verification service (SEC-34)."""

from __future__ import annotations

import hashlib
import io
import json
import secrets
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AuditLog
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.crypto import derive_subkey

BACKUP_MAGIC = b"FINBK1"
BACKUP_FORMAT_VERSION = "fin-backup-v1"
BACKUP_AAD = b"fin-backup-v1"


def create_encrypted_backup(
    db: Session,
    ctx: ViewerContext,
    settings: Settings,
    dek: bytes,
) -> tuple[bytes, str]:
    """Snapshot SQLCipher DB + vault.key.json + SHA-256 manifest into an AES-256-GCM .finbackup bundle."""
    if not settings.db_path.exists() or not settings.key_envelope_path.exists():
        raise ApiError("NOT_FOUND", "Vault files not found.", status_code=404)

    tmp_dir = Path(tempfile.mkdtemp(prefix="fin_bak_"))
    try:
        snap_db_path = tmp_dir / "vault.sqlcipher"
        # Checkpoint WAL and copy consistent encrypted SQLCipher file
        db.execute(
            __import__("sqlalchemy").text("PRAGMA wal_checkpoint(TRUNCATE)")
        )
        shutil.copy2(settings.db_path, snap_db_path)

        db_bytes = snap_db_path.read_bytes()
        key_bytes = settings.key_envelope_path.read_bytes()

        created_at = datetime.now(timezone.utc).isoformat()
        manifest = {
            "format_version": BACKUP_FORMAT_VERSION,
            "created_at": created_at,
            "db_sha256": hashlib.sha256(db_bytes).hexdigest(),
            "db_size_bytes": len(db_bytes),
            "key_envelope_sha256": hashlib.sha256(key_bytes).hexdigest(),
        }

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            zf.writestr("vault.sqlcipher", db_bytes)
            zf.writestr("vault.key.json", key_bytes)

        subkey = derive_subkey(dek, "fin-backup-encryption-v1")
        nonce = secrets.token_bytes(12)
        ciphertext = AESGCM(subkey).encrypt(nonce, zip_buf.getvalue(), BACKUP_AAD)
        bundle = BACKUP_MAGIC + nonce + ciphertext

        db.add(
            AuditLog(
                household_id=ctx.household_id,
                actor_user_id=ctx.user_id,
                action="vault.backup_export",
                target_type="vault",
                target_id=ctx.household_id,
                metadata_json=f'{{"db_size_bytes":{len(db_bytes)}}}',
            )
        )
        db.commit()

        filename = f"fin-backup-{datetime.now(timezone.utc).strftime('%Y%m%d')}.finbackup"
        return bundle, filename
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def verify_encrypted_backup(
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    bundle_bytes: bytes,
) -> dict[str, Any]:
    """Decrypt and verify a .finbackup bundle in memory without modifying the live DB (SEC-34)."""
    if len(bundle_bytes) < len(BACKUP_MAGIC) + 12 + 16 or not bundle_bytes.startswith(BACKUP_MAGIC):
        raise ApiError("PARSE_ERROR", "Invalid backup file header.", status_code=422)

    nonce = bundle_bytes[len(BACKUP_MAGIC) : len(BACKUP_MAGIC) + 12]
    ciphertext = bundle_bytes[len(BACKUP_MAGIC) + 12 :]
    subkey = derive_subkey(dek, "fin-backup-encryption-v1")

    try:
        zip_bytes = AESGCM(subkey).decrypt(nonce, ciphertext, BACKUP_AAD)
    except Exception:
        raise ApiError("VALIDATION_ERROR", "Backup decryption or integrity check failed.", status_code=422)

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
            names = set(zf.namelist())
            if not {"manifest.json", "vault.sqlcipher", "vault.key.json"}.issubset(names):
                raise ApiError("PARSE_ERROR", "Backup archive is missing required files.", status_code=422)
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            db_bytes = zf.read("vault.sqlcipher")
            key_bytes = zf.read("vault.key.json")
    except ApiError:
        raise
    except Exception:
        raise ApiError("PARSE_ERROR", "Corrupted backup archive.", status_code=422)

    if manifest.get("format_version") != BACKUP_FORMAT_VERSION:
        raise ApiError("VALIDATION_ERROR", "Unsupported backup format version.", status_code=422)
    if hashlib.sha256(db_bytes).hexdigest() != manifest.get("db_sha256"):
        raise ApiError("VALIDATION_ERROR", "Database SHA-256 mismatch in backup.", status_code=422)
    if hashlib.sha256(key_bytes).hexdigest() != manifest.get("key_envelope_sha256"):
        raise ApiError("VALIDATION_ERROR", "Key envelope SHA-256 mismatch in backup.", status_code=422)

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="vault.backup_verify",
            target_type="vault",
            target_id=ctx.household_id,
            metadata_json=f'{{"db_size_bytes":{len(db_bytes)}}}',
        )
    )
    db.commit()

    return {
        "valid": True,
        "format_version": BACKUP_FORMAT_VERSION,
        "created_at": str(manifest.get("created_at", "")),
        "db_sha256": str(manifest["db_sha256"]),
        "db_size_bytes": len(db_bytes),
    }
