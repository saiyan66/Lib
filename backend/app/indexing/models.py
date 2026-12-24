from datetime import datetime
from typing import Literal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.catalog.models import DocumentVersion
from app.database import Base

DocumentIndexStatus = Literal["pending", "processing", "ready", "no_text", "failed"]


class DocumentIndexJob(Base):
    __tablename__ = "document_index_jobs"
    __table_args__ = (
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'ready', 'no_text', 'failed')",
            name="ck_document_index_jobs_status",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_document_index_jobs_attempts"),
        sa.Index(
            "ix_document_index_jobs_available",
            "available_at",
            "version_id",
            postgresql_where=sa.text("status IN ('pending', 'processing')"),
        ),
    )

    version_id: Mapped[UUID] = mapped_column(
        sa.ForeignKey(DocumentVersion.id, ondelete="CASCADE"), primary_key=True,
    )
    status: Mapped[DocumentIndexStatus] = mapped_column(sa.String(12), server_default="pending")
    attempts: Mapped[int] = mapped_column(server_default="0")
    available_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    last_error: Mapped[str | None] = mapped_column(sa.String(32))


class DocumentPageText(Base):
    __tablename__ = "document_page_text"
    __table_args__ = (sa.CheckConstraint("page_number > 0", name="ck_document_page_text_page_number"),)

    version_id: Mapped[UUID] = mapped_column(
        sa.ForeignKey(DocumentIndexJob.version_id, ondelete="CASCADE"), primary_key=True,
    )
    page_number: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(sa.Text)
