"""Add advisor_threads and advisor_messages tables for Local Advisor Chat (v3.9.0).

Revision ID: 0002_v390_advisor_chat
Revises: 0001_v350_baseline
Create Date: 2026-12-05 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_v390_advisor_chat"
down_revision: str | Sequence[str] | None = "0001_v350_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Idempotently create advisor_threads and advisor_messages on the unlocked SQLCipher bind."""
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if not insp.has_table("advisor_threads"):
        op.create_table(
            "advisor_threads",
            sa.Column("id", sa.String(36), primary_key=True, nullable=False),
            sa.Column(
                "household_id",
                sa.String(36),
                sa.ForeignKey("households.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("title", sa.String(200), nullable=False, server_default="New Conversation"),
            sa.Column("scope", sa.String(16), nullable=False, server_default="household"),
            sa.Column("context_preset", sa.String(24), nullable=False, server_default="all"),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("updated_at", sa.String(40), nullable=False),
        )
        op.create_index("ix_advisor_threads_household_id", "advisor_threads", ["household_id"])
        op.create_index("ix_advisor_threads_user_id", "advisor_threads", ["user_id"])

    if not insp.has_table("advisor_messages"):
        op.create_table(
            "advisor_messages",
            sa.Column("id", sa.String(36), primary_key=True, nullable=False),
            sa.Column(
                "thread_id",
                sa.String(36),
                sa.ForeignKey("advisor_threads.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "household_id",
                sa.String(36),
                sa.ForeignKey("households.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(16), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("model_used", sa.String(80), nullable=True),
            sa.Column("provider_used", sa.String(24), nullable=True),
            sa.Column("context_tags_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("citations_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("created_at", sa.String(40), nullable=False),
        )
        op.create_index("ix_advisor_messages_thread_id", "advisor_messages", ["thread_id"])
        op.create_index("ix_advisor_messages_household_id", "advisor_messages", ["household_id"])
        op.create_index("ix_advisor_messages_user_id", "advisor_messages", ["user_id"])


def downgrade() -> None:
    """Drop advisor_messages and advisor_threads."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("advisor_messages"):
        op.drop_table("advisor_messages")
    if insp.has_table("advisor_threads"):
        op.drop_table("advisor_threads")
