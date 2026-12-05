"""Add structured_meta_json column to advisor_messages for rich KPIs, actions, follow-ups & grounding (v3.9.1).

Revision ID: 0003_v391_advisor_rich_meta
Revises: 0002_v390_advisor_chat
Create Date: 2026-12-05 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_v391_advisor_rich_meta"
down_revision: str | Sequence[str] | None = "0002_v390_advisor_chat"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Idempotently add structured_meta_json to advisor_messages on the unlocked SQLCipher bind."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("advisor_messages"):
        return
    existing_cols = {c["name"] for c in insp.get_columns("advisor_messages")}
    if "structured_meta_json" not in existing_cols:
        with op.batch_alter_table("advisor_messages") as batch_op:
            batch_op.add_column(
                sa.Column("structured_meta_json", sa.Text(), nullable=False, server_default="{}")
            )


def downgrade() -> None:
    """Drop structured_meta_json from advisor_messages if present."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("advisor_messages"):
        return
    existing_cols = {c["name"] for c in insp.get_columns("advisor_messages")}
    if "structured_meta_json" in existing_cols:
        with op.batch_alter_table("advisor_messages") as batch_op:
            batch_op.drop_column("structured_meta_json")
