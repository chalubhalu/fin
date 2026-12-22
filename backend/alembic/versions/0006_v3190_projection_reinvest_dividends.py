"""Add reinvest_dividends column to projection_settings (v3.19.0).

Revision ID: 0006_v3190_projection_reinvest_dividends
Revises: 0005_v3140_account_proxy_symbol
Create Date: 2026-12-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_v3190_projection_reinvest_dividends"
down_revision = "0005_v3140_account_proxy_symbol"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "projection_settings" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("projection_settings")}
        if "reinvest_dividends" not in cols:
            with op.batch_alter_table("projection_settings") as batch_op:
                batch_op.add_column(
                    sa.Column("reinvest_dividends", sa.Boolean(), nullable=False, server_default=sa.true())
                )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "projection_settings" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("projection_settings")}
        if "reinvest_dividends" in cols:
            with op.batch_alter_table("projection_settings") as batch_op:
                batch_op.drop_column("reinvest_dividends")
