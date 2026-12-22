"""Watch-folder inbox, document vault, notes, and offline BM25 RAG chunk ORM models."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base, new_uuid, utc_now_iso


class InboxConfig(Base):
    __tablename__ = "inbox_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    watch_dir: Mapped[str] = mapped_column(String(512), nullable=False, default="~/FinInbox")
    last_scanned_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class InboxItem(Base):
    __tablename__ = "inbox_items"
    __table_args__ = (UniqueConstraint("household_id", "file_sha256", name="uq_inbox_household_sha256"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    statement_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="bank")
    detected_institution: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extracted_tx_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extracted_holding_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ending_balance_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    preview_token: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    preview_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    scanned_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class VaultFolder(Base):
    __tablename__ = "vault_folders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("vault_folders.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    color: Mapped[str | None] = mapped_column(String(24), nullable=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="household")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class VaultDocument(Base):
    __tablename__ = "vault_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    folder_id: Mapped[str | None] = mapped_column(ForeignKey("vault_folders.id", ondelete="SET NULL"), nullable=True, index=True)
    series_key: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    document_date: Mapped[str] = mapped_column(String(16), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_ext: Mapped[str] = mapped_column(String(16), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="household")
    structured_summary_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_text_char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class DocumentNote(Base):
    __tablename__ = "document_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("vault_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    author_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    note_text: Mapped[str] = mapped_column(Text, nullable=False)
    directive_tag: Mapped[str] = mapped_column(String(32), nullable=False, default="general")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False, default=utc_now_iso)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("vault_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    household_id: Mapped[str] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    note_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="document_text")
    section_label: Mapped[str] = mapped_column(String(120), nullable=False, default="Document")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    term_freq_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
