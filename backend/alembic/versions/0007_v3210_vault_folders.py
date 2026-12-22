"""Add vault_folders table and vault_documents.folder_id column (v3.21.0).

Revision ID: 0007_v3210_vault_folders
Revises: 0006_v3190_projection_reinvest_dividends
Create Date: 2026-12-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_v3210_vault_folders"
down_revision = "0006_v3190_projection_reinvest_dividends"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "vault_folders" not in tables:
        op.create_table(
            "vault_folders",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("household_id", sa.String(36), sa.ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("parent_id", sa.String(36), sa.ForeignKey("vault_folders.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("color", sa.String(24), nullable=True),
            sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("visibility", sa.String(24), nullable=False, server_default="household"),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("updated_at", sa.String(40), nullable=False),
        )

    if "vault_documents" in tables:
        cols = {c["name"] for c in inspector.get_columns("vault_documents")}
        if "folder_id" not in cols:
            with op.batch_alter_table("vault_documents") as batch_op:
                batch_op.add_column(sa.Column("folder_id", sa.String(36), nullable=True))
        idxs = {i["name"] for i in inspector.get_indexes("vault_documents")}
        if "ix_vault_documents_folder_id" not in idxs:
            op.create_index("ix_vault_documents_folder_id", "vault_documents", ["folder_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "vault_documents" in tables:
        idxs = {i["name"] for i in inspector.get_indexes("vault_documents")}
        if "ix_vault_documents_folder_id" in idxs:
            op.drop_index("ix_vault_documents_folder_id", table_name="vault_documents")
        cols = {c["name"] for c in inspector.get_columns("vault_documents")}
        if "folder_id" in cols:
            with op.batch_alter_table("vault_documents") as batch_op:
                batch_op.drop_column("folder_id")

    if "vault_folders" in tables:
        op.drop_table("vault_folders")
