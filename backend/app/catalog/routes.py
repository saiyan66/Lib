from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.catalog.models import Document, DocumentKind
from app.database import engine

router = APIRouter(prefix="/api/v1/documents", tags=["Catalogue"])
MAX_OFFSET = 2**63 - 1  # PostgreSQL accepts offsets as signed 64-bit integers.
PUBLISHED_DOCUMENTS = select(Document.id, Document.title, Document.kind).where(Document.is_published)


class DocumentSummary(BaseModel):
    id: UUID
    title: str
    kind: DocumentKind


class DocumentPage(BaseModel):
    items: list[DocumentSummary]
    next_offset: int | None


@router.get(
    "",
    dependencies=[Depends(get_current_user)],
    summary="List published documents",
    responses={
        401: {"description": "Invalid or missing access token"},
        503: {"description": "Database is unavailable"},
    },
)
def list_documents(
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> DocumentPage:
    statement = (
        PUBLISHED_DOCUMENTS
        .order_by(Document.title, Document.id)
        .offset(offset)
        .limit(limit + 1)
    )
    try:
        with Session(engine) as session:
            rows = session.execute(statement).mappings().all()
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    response.headers["Cache-Control"] = "no-store"
    return DocumentPage(
        items=[DocumentSummary.model_validate(row) for row in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
    )


@router.get(
    "/{document_id}",
    dependencies=[Depends(get_current_user)],
    summary="Get published document metadata",
    responses={
        401: {"description": "Invalid or missing access token"},
        404: {"description": "Document not found"},
        503: {"description": "Database is unavailable"},
    },
)
def get_document(document_id: UUID, response: Response) -> DocumentSummary:
    statement = PUBLISHED_DOCUMENTS.where(Document.id == document_id)
    try:
        with Session(engine) as session:
            row = session.execute(statement).mappings().one_or_none()
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    if row is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Document not found",
            headers={"Cache-Control": "no-store"},
        )

    response.headers["Cache-Control"] = "no-store"
    return DocumentSummary.model_validate(row)
