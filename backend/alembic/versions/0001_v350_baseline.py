"""v3.5.0 SQLCipher schema baseline (ADR-006).

Revision ID: 0001_v350_baseline
Revises:
Create Date: 2026-12-02 00:00:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

from app.db import models  # noqa: F401
from app.db.models import Base

revision: str = "0001_v350_baseline"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Idempotently ensure all v3.5.0 baseline tables exist on the unlocked SQLCipher bind."""
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    """Baseline revision is non-destructive."""
    pass
