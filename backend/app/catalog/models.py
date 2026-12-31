from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import User
from app.database import Base

DocumentKind = Literal["note", "ebook"]


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        sa.CheckConstraint("kind IN ('note', 'ebook')", name="ck_documents_kind"),
        sa.Index(
            "ix_documents_published_title_id",
            "title",
            "id",
            postgresql_where=sa.text("is_published"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(sa.String(255))
    kind: Mapped[DocumentKind] = mapped_column(sa.String(5))
    is_published: Mapped[bool] = mapped_column(server_default=sa.false())


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        sa.UniqueConstraint("document_id", "version_number", name="uq_document_versions_number"),
        sa.UniqueConstraint("uploaded_by_id", "request_key", name="uq_document_versions_request"),
        sa.UniqueConstraint("storage_key", name="uq_document_versions_storage_key"),
        sa.CheckConstraint("version_number > 0", name="ck_document_versions_number"),
        sa.CheckConstraint("size_bytes > 0", name="ck_document_versions_size"),
        sa.CheckConstraint("page_count > 0", name="ck_document_versions_page_count"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(sa.ForeignKey("documents.id"))
    version_number: Mapped[int]
    uploaded_by_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id))
    request_key: Mapped[UUID]
    request_hash: Mapped[str] = mapped_column(sa.String(64))
    storage_key: Mapped[str] = mapped_column(sa.String(255))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(sa.String(64))
    stored_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    page_count: Mapped[int | None]


class ReadingProgress(Base):
    __tablename__ = "reading_progress"
    __table_args__ = (
        sa.CheckConstraint("page > 0", name="ck_reading_progress_page"),
        sa.Index("ix_reading_progress_recent", "user_id", sa.desc("last_read_at").nulls_last(), "version_id"),
    )

    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id, ondelete="CASCADE"), primary_key=True)
    version_id: Mapped[UUID] = mapped_column(
        sa.ForeignKey(DocumentVersion.id, ondelete="CASCADE"), primary_key=True, index=True,
    )
    page: Mapped[int]
    last_read_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
