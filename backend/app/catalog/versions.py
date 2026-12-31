from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import SQLColumnExpression, select
from sqlalchemy.orm import Session

from app.catalog.models import Document, DocumentVersion


def latest_stored_version(document_id: UUID | SQLColumnExpression[UUID]):
    return (
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document_id, DocumentVersion.stored_at.is_not(None))
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
    )


def readable_version(document_id: UUID):
    return latest_stored_version(document_id).join(Document).where(Document.is_published)


def require_current_version(
    session: Session, document_id: UUID, version_id: UUID, *, action: str,
) -> DocumentVersion:
    version = session.scalar(readable_version(document_id))
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Published PDF not found")
    if version.id != version_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Open the current PDF version before {action}")
    return version
