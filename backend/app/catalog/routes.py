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
        select(Document.id, Document.title, Document.kind)
        .where(Document.is_published)
        .order_by(Document.title, Document.id)
        .offset(offset)
        .limit(limit + 1)
    )
    try:
        with Session(engine) as session:
            rows = session.execute(statement).all()
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    response.headers["Cache-Control"] = "no-store"
    return DocumentPage(
        items=[
            DocumentSummary(id=document_id, title=title, kind=kind)
            for document_id, title, kind in rows[:limit]
        ],
        next_offset=offset + limit if len(rows) > limit else None,
    )
