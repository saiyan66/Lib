from typing import Literal
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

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
