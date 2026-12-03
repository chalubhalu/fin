"""Shared SQLAlchemy 2.0 DeclarativeBase and UUID/timestamp helpers."""

from __future__ import annotations

import uuid
from datetime import datetime, UTC

from sqlalchemy.orm import DeclarativeBase


def new_uuid() -> str:
    """Generate a non-guessable UUID string (UUIDv4/v7 compatible)."""
    return str(uuid.uuid4())


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass
