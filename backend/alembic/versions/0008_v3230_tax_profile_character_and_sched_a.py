"""Add income character & Schedule A columns to tax_profiles (v3.23.0).

Revision ID: 0008_v3230_tax_profile_character_and_sched_a
Revises: 0007_v3210_vault_folders
Create Date: 2026-12-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_v3230_tax_profile_character_and_sched_a"
down_revision = "0007_v3210_vault_folders"
branch_labels = None
depends_on = None

_NEW_COLUMNS: tuple[str, ...] = (
    "qualified_dividends_minor",
    "long_term_cap_gains_minor",
    "short_term_cap_gains_minor",
    "interest_income_minor",
    "capital_loss_carryover_minor",
    "mortgage_interest_minor",
    "property_tax_minor",
    "charitable_contributions_minor",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "tax_profiles" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("tax_profiles")}
        missing = [c for c in _NEW_COLUMNS if c not in cols]
        if missing:
            with op.batch_alter_table("tax_profiles") as batch_op:
                for col_name in missing:
                    batch_op.add_column(
                        sa.Column(col_name, sa.BigInteger(), nullable=False, server_default="0")
                    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "tax_profiles" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("tax_profiles")}
        present = [c for c in _NEW_COLUMNS if c in cols]
        if present:
            with op.batch_alter_table("tax_profiles") as batch_op:
                for col_name in present:
                    batch_op.drop_column(col_name)
