"""SQLCipher database engine and session management (ADR-001, SEC-02)."""

from __future__ import annotations

import os
from pathlib import Path
from collections.abc import Callable

try:
    import sqlcipher3
except ImportError as exc:
    raise RuntimeError(
        "Failed to import 'sqlcipher3'. Fin uses SQLCipher AES-256 encryption via prebuilt wheels "
        "(sqlcipher3>=0.6.5 on macOS, Linux, and Windows). If your platform has no prebuilt wheel, "
        "either upgrade with `uv sync`, install system SQLCipher headers (`brew install sqlcipher` on "
        "macOS or `sudo apt-get install libsqlcipher-dev sqlcipher` on Debian/Ubuntu), or run via Docker."
    ) from exc
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool


def _validate_dek_hex(dek: bytes) -> str:
    if len(dek) != 32:
        raise ValueError("DEK must be exactly 32 bytes (256 bits)")
    return dek.hex()


def create_sqlcipher_engine(db_path: Path, dek: bytes) -> Engine:
    """Create a SQLAlchemy engine backed by SQLCipher AES-256 with hardened PRAGMAs."""
    hex_key = _validate_dek_hex(dek)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(db_path.parent, 0o700)

    def _connect() -> sqlcipher3.Connection:
        conn = sqlcipher3.connect(str(db_path), check_same_thread=False, timeout=15.0)
        conn.execute(f"PRAGMA key = \"x'{hex_key}'\"")
        conn.execute("PRAGMA cipher_memory_security = ON")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA cache_size = -32000")
        conn.execute("PRAGMA temp_store = MEMORY")
        # Verify encryption works / key is valid immediately.
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return conn

    engine = create_engine(
        "sqlite://",
        creator=_connect,
        poolclass=QueuePool,
        pool_size=8,
        max_overflow=12,
        pool_recycle=1800,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    if db_path.exists():
        os.chmod(db_path, 0o600)

    return engine


@event.listens_for(Session, "after_flush")
def _mark_session_dirty(session: Session, _flush_context) -> None:  # type: ignore[no-untyped-def]
    if session.new or session.dirty or session.deleted:
        session.info["_fin_read_cache_dirty"] = True


@event.listens_for(Session, "after_commit")
def _invalidate_read_cache_on_commit(session: Session) -> None:
    if session.info.pop("_fin_read_cache_dirty", False):
        from app.services.read_cache import bump_read_cache_generation

        bump_read_cache_generation()


def enforce_db_file_permissions(db_path: Path) -> None:
    """Ensure SQLCipher DB and WAL/SHM sidecars are owner-only (0600)."""
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{db_path}{suffix}")
        if p.exists():
            os.chmod(p, 0o600)


class VaultRuntime:
    """Holds the active unlocked SQLCipher engine and sessionmaker in memory only."""

    def __init__(self) -> None:
        self.engine: Engine | None = None
        self.session_factory: sessionmaker[Session] | None = None
        self.dek: bytearray | None = None

    @property
    def is_unlocked(self) -> bool:
        return self.engine is not None and self.session_factory is not None

    def set_unlocked(self, engine: Engine, dek: bytes) -> None:
        self.close()
        self.engine = engine
        self.session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
        self.dek = bytearray(dek)

    def close(self) -> None:
        if self.engine is not None:
            self.engine.dispose()
        self.engine = None
        self.session_factory = None
        if self.dek is not None:
            for i in range(len(self.dek)):
                self.dek[i] = 0
            self.dek = None


def make_session_provider(runtime: VaultRuntime) -> Callable[[], Session]:
    def _get_session() -> Session:
        if runtime.session_factory is None:
            raise RuntimeError("Vault is locked")
        return runtime.session_factory()

    return _get_session
