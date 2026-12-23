"""Create advisor_memories table for holistic persistent Advisor memory (v3.24.0).

Revision ID: 0009_v3240_advisor_memory
Revises: 0008_v3230_tax_profile_character_and_sched_a
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_v3240_advisor_memory"
down_revision = "0008_v3230_tax_profile_character_and_sched_a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "advisor_memories" not in inspector.get_table_names():
        op.create_table(
            "advisor_memories",
            sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
            sa.Column(
                "household_id",
                sa.String(length=36),
                sa.ForeignKey("households.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("scope", sa.String(length=16), nullable=False, server_default="household"),
            sa.Column("category", sa.String(length=32), nullable=False, server_default="fact"),
            sa.Column("memory_key", sa.String(length=120), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="0.85"),
            sa.Column("source_kind", sa.String(length=24), nullable=False, server_default="conversation"),
            sa.Column("source_thread_id", sa.String(length=36), nullable=True),
            sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.String(length=40), nullable=False),
            sa.Column("updated_at", sa.String(length=40), nullable=False),
            sa.Column("last_used_at", sa.String(length=40), nullable=False),
        )
        op.create_index("ix_advisor_memories_household_id", "advisor_memories", ["household_id"])
        op.create_index("ix_advisor_memories_user_id", "advisor_memories", ["user_id"])
        op.create_index("ix_advisor_memories_memory_key", "advisor_memories", ["memory_key"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "advisor_memories" in inspector.get_table_names():
        op.drop_index("ix_advisor_memories_memory_key", table_name="advisor_memories")
        op.drop_index("ix_advisor_memories_user_id", table_name="advisor_memories")
        op.drop_index("ix_advisor_memories_household_id", table_name="advisor_memories")
        op.drop_table("advisor_memories")
