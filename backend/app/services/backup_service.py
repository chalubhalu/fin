"""Encrypted backup export and integrity verification service (SEC-34)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import secrets
import shutil
import tarfile
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import text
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


_FORBIDDEN_BACKUP_ROOTS = ("/etc", "/System", "/usr", "/bin", "/sbin", "/var", "/dev", "/proc", "/sys")


def validate_backup_dir(raw_dir: str, settings: Settings) -> Path:
    """Validate and create a safe local backup/sync directory with 0700 permissions."""
    cleaned = (raw_dir or "").strip()
    if not cleaned:
        raise ApiError("VALIDATION_ERROR", "Backup directory cannot be empty.", status_code=422)
    p = Path(cleaned).expanduser()
    if not p.is_absolute():
        p = (settings.data_dir / p).resolve()
    else:
        p = p.resolve()
    p_str = str(p)
    for forbidden in _FORBIDDEN_BACKUP_ROOTS:
        if p_str == forbidden or p_str.startswith(forbidden + "/"):
            if p_str.startswith("/var/folders/") or p_str.startswith("/private/var/folders/"):
                continue
            raise ApiError("FORBIDDEN", "Backup directory cannot target a system directory.", status_code=403)
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    return p


def _backup_settings_path(settings: Settings) -> Path:
    return settings.data_dir / "backup_settings.json"


def get_backup_dir(settings: Settings) -> Path:
    """Return configured backup directory (defaulting to data_dir/backups)."""
    cfg_path = _backup_settings_path(settings)
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            raw = str(data.get("backup_dir") or "").strip()
            if raw:
                return validate_backup_dir(raw, settings)
        except ApiError:
            raise
        except Exception:
            pass
    default_dir = settings.data_dir / "backups"
    default_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(default_dir, 0o700)
    except OSError:
        pass
    return default_dir


def set_backup_dir(settings: Settings, raw_dir: str) -> Path:
    """Persist validated backup/sync directory with 0600 settings file permissions."""
    validated = validate_backup_dir(raw_dir, settings)
    cfg_path = _backup_settings_path(settings)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps({"backup_dir": str(validated)}, indent=2), encoding="utf-8")
    try:
        os.chmod(cfg_path, 0o600)
    except OSError:
        pass
    return validated


def create_sync_encrypted_backup(
    db: Session,
    ctx: ViewerContext,
    settings: Settings,
    target_dir: Path | None = None,
) -> dict[str, Any]:
    """Create a .finbackup tar.gz archive (encrypted SQLCipher DB + vault.key.json + manifest.json) with 0600 perms."""
    if not settings.db_path.exists() or not settings.key_envelope_path.exists():
        raise ApiError("NOT_FOUND", "Vault files not found.", status_code=404)

    out_dir = target_dir if target_dir is not None else get_backup_dir(settings)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(out_dir, 0o700)
    except OSError:
        pass

    tmp_dir = Path(tempfile.mkdtemp(prefix="fin_sync_bak_"))
    try:
        snap_db_path = tmp_dir / "vault.sqlcipher"
        try:
            db.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
        except Exception:
            pass
        try:
            escaped = str(snap_db_path).replace("'", "''")
            db.execute(text(f"VACUUM INTO '{escaped}'"))
        except Exception:
            shutil.copy2(settings.db_path, snap_db_path)

        db_bytes = snap_db_path.read_bytes()
        if db_bytes.startswith(b"SQLite format 3"):
            raise ApiError("INTERNAL_ERROR", "Refusing to back up unencrypted SQLite database.", status_code=500)

        key_bytes = settings.key_envelope_path.read_bytes()
        db_sha256 = hashlib.sha256(db_bytes).hexdigest()
        created_at = datetime.now(timezone.utc).isoformat()
        manifest = {
            "format_version": "fin-sync-backup-v1",
            "app_version": settings.app_version,
            "created_at": created_at,
            "db_sha256": db_sha256,
            "db_size_bytes": len(db_bytes),
            "key_envelope_sha256": hashlib.sha256(key_bytes).hexdigest(),
        }
        manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")

        ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        filename = f"fin-vault-{ts_slug}-{secrets.token_hex(3)}.finbackup"
        dest_path = out_dir / filename

        with tarfile.open(dest_path, "w:gz") as tf:
            for name, payload in (
                ("manifest.json", manifest_bytes),
                ("vault.sqlcipher", db_bytes),
                ("vault.key.json", key_bytes),
            ):
                ti = tarfile.TarInfo(name=name)
                ti.size = len(payload)
                ti.mode = 0o600
                tf.addfile(ti, io.BytesIO(payload))

        os.chmod(dest_path, 0o600)
        archive_size = dest_path.stat().st_size

        db.add(
            AuditLog(
                household_id=ctx.household_id,
                actor_user_id=ctx.user_id,
                action="vault.sync_backup_create",
                target_type="vault",
                target_id=ctx.household_id,
                metadata_json=json.dumps({"filename": filename, "db_sha256": db_sha256}),
            )
        )
        db.commit()

        return {
            "filename": filename,
            "path": str(dest_path),
            "backup_dir": str(out_dir),
            "created_at": created_at,
            "size_bytes": archive_size,
            "db_sha256": db_sha256,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def verify_sync_encrypted_backup(backup_path: str | Path, settings: Settings) -> dict[str, Any]:
    """Safely verify a .finbackup tar.gz archive (path traversal guard, SHA-256 parity, ciphertext header)."""
    raw = str(backup_path or "").strip()
    if not raw or ".." in Path(raw).parts:
        raise ApiError("VALIDATION_ERROR", "Invalid backup path.", status_code=422)
    p = Path(raw).expanduser()
    if not p.is_absolute():
        bdir = get_backup_dir(settings).resolve()
        p = (bdir / p).resolve()
        if bdir not in p.parents:
            raise ApiError("FORBIDDEN", "Backup path escapes configured backup directory.", status_code=403)
    else:
        p = p.resolve()

    if not p.is_file() or not p.name.endswith(".finbackup"):
        raise ApiError("NOT_FOUND", "Backup archive not found.", status_code=404)

    try:
        with tarfile.open(p, "r:gz") as tf:
            members = tf.getmembers()
            by_name: dict[str, bytes] = {}
            for m in members:
                if not m.isfile() or m.issym() or m.islnk() or "/" in m.name or "\\" in m.name or ".." in m.name:
                    raise ApiError("PARSE_ERROR", "Unsafe member in backup archive.", status_code=422)
                fobj = tf.extractfile(m)
                if fobj is not None:
                    by_name[m.name] = fobj.read()
    except ApiError:
        raise
    except Exception:
        raise ApiError("PARSE_ERROR", "Unable to read .finbackup archive.", status_code=422)

    if not {"manifest.json", "vault.sqlcipher", "vault.key.json"}.issubset(by_name.keys()):
        raise ApiError("PARSE_ERROR", "Backup archive missing required files.", status_code=422)

    try:
        manifest = json.loads(by_name["manifest.json"].decode("utf-8"))
    except Exception:
        raise ApiError("PARSE_ERROR", "Invalid manifest.json in backup archive.", status_code=422)

    db_bytes = by_name["vault.sqlcipher"]
    if db_bytes.startswith(b"SQLite format 3"):
        raise ApiError("VALIDATION_ERROR", "Backup database is unencrypted plaintext SQLite.", status_code=422)

    actual_sha = hashlib.sha256(db_bytes).hexdigest()
    expected_sha = str(manifest.get("db_sha256") or "")
    if not expected_sha or actual_sha != expected_sha:
        raise ApiError("VALIDATION_ERROR", "Backup SHA-256 integrity mismatch.", status_code=422)

    return {
        "valid": True,
        "filename": p.name,
        "path": str(p),
        "app_version": manifest.get("app_version"),
        "created_at": manifest.get("created_at"),
        "db_sha256": actual_sha,
        "db_size_bytes": len(db_bytes),
        "encrypted_header_verified": True,
    }


def list_sync_backups(settings: Settings) -> dict[str, Any]:
    """List .finbackup archives in the configured backup/sync directory."""
    bdir = get_backup_dir(settings)
    entries: list[dict[str, Any]] = []
    for p in sorted(bdir.glob("*.finbackup"), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        created_at = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()
        db_sha256 = ""
        try:
            with tarfile.open(p, "r:gz") as tf:
                mf = tf.extractfile("manifest.json")
                if mf is not None:
                    mdata = json.loads(mf.read().decode("utf-8"))
                    created_at = str(mdata.get("created_at") or created_at)
                    db_sha256 = str(mdata.get("db_sha256") or "")
        except Exception:
            pass
        entries.append(
            {
                "filename": p.name,
                "path": str(p),
                "size_bytes": st.st_size,
                "created_at": created_at,
                "db_sha256": db_sha256,
            }
        )
    return {"backup_dir": str(bdir), "backups": entries}
