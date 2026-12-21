"""Add notification_states table for Top-Bar Notifications Center (v3.9.2).

Revision ID: 0004_v392_notifications
Revises: 0003_v391_advisor_rich_meta
Create Date: 2026-12-21 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_v392_notifications"
down_revision: str | Sequence[str] | None = "0003_v391_advisor_rich_meta"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Idempotently create notification_states on the unlocked SQLCipher bind."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("notification_states"):
        op.create_table(
            "notification_states",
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
            sa.Column("notif_key", sa.String(160), nullable=False),
            sa.Column("category", sa.String(24), nullable=False, server_default="accounts"),
            sa.Column("dismiss_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("muted_permanently", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("snooze_until", sa.String(40), nullable=True),
            sa.Column("last_fingerprint", sa.String(120), nullable=True),
            sa.Column("last_dismissed_at", sa.String(40), nullable=True),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("updated_at", sa.String(40), nullable=False),
            sa.UniqueConstraint("household_id", "user_id", "notif_key", name="uq_notification_state"),
        )
        op.create_index("ix_notification_states_household_id", "notification_states", ["household_id"])
        op.create_index("ix_notification_states_user_id", "notification_states", ["user_id"])


def downgrade() -> None:
    """Drop notification_states if present."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("notification_states"):
        op.drop_table("notification_states")
