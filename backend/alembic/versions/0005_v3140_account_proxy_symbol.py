"""Add proxy_symbol column to accounts for benchmark proxy modeling of unheld portfolios (v3.14.0).

Revision ID: 0005_v3140_account_proxy_symbol
Revises: 0004_v392_notifications
Create Date: 2026-12-21 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_v3140_account_proxy_symbol"
down_revision: str | Sequence[str] | None = "0004_v392_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Idempotently add proxy_symbol to accounts on the unlocked SQLCipher bind."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("accounts"):
        return
    existing_cols = {c["name"] for c in insp.get_columns("accounts")}
    if "proxy_symbol" not in existing_cols:
        with op.batch_alter_table("accounts") as batch_op:
            batch_op.add_column(sa.Column("proxy_symbol", sa.String(16), nullable=True))


def downgrade() -> None:
    """Drop proxy_symbol from accounts if present."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("accounts"):
        return
    existing_cols = {c["name"] for c in insp.get_columns("accounts")}
    if "proxy_symbol" in existing_cols:
        with op.batch_alter_table("accounts") as batch_op:
            batch_op.drop_column("proxy_symbol")
