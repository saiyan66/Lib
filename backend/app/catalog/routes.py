from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedAccount, get_current_user, require_admin
from app.catalog.models import Document, DocumentKind, DocumentVersion
from app.catalog.storage import StorageUnavailable, object_is_stored, read_pdf
from app.catalog.uploads import finish_upload, reserve_upload, validate_pdf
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


class UploadedDocument(DocumentSummary):
    version_id: UUID
    is_published: bool


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Upload a draft PDF as an administrator",
    responses={
        401: {"description": "Invalid or missing access token"},
        403: {"description": "Admin access required"},
        409: {"description": "Idempotency-Key already used for different content"},
        413: {"description": "PDF is larger than 10 MiB"},
        415: {"description": "File is not an application/pdf upload"},
        503: {"description": "Database or document storage is unavailable"},
    },
)
def upload_document(
    response: Response,
    admin: Annotated[AuthenticatedAccount, Depends(require_admin)],
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    title: Annotated[str, Form(), StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00]+$")],
    kind: Annotated[DocumentKind, Form()],
    file: Annotated[UploadFile, File()],
) -> UploadedDocument:
    size, checksum = validate_pdf(file)
    try:
        document, version_id = reserve_upload(admin.id, request_key, title, kind, size, checksum)
        if not finish_upload(version_id, file.file):
            raise StorageUnavailable("Reserved version disappeared")
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error
    except StorageUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Document storage unavailable. Retry with the same key.") from error

    response.headers["Cache-Control"] = "no-store"
    return UploadedDocument(
        id=document.id, title=document.title, kind=document.kind,
        version_id=version_id, is_published=document.is_published,
    )


@router.post(
    "/{document_id}/publish",
    dependencies=[Depends(require_admin)],
    summary="Publish a draft PDF as an administrator",
    responses={
        401: {"description": "Invalid or missing access token"},
        403: {"description": "Admin access required"},
        404: {"description": "Document not found"},
        409: {"description": "The draft needs a confirmed PDF"},
        503: {"description": "Database or document storage is unavailable"},
    },
)
def publish_document(document_id: UUID, response: Response) -> DocumentSummary:
    try:
        with Session(engine) as session, session.begin():
            # Serialize simultaneous publish requests for this document.
            document = session.get(Document, document_id, with_for_update=True)
            if document is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")

            if not document.is_published:
                version = session.scalar(
                    select(DocumentVersion)
                    .where(DocumentVersion.document_id == document_id)
                    .order_by(DocumentVersion.version_number.desc())
                    .limit(1)
                )
                if version is None or version.stored_at is None or not object_is_stored(version):
                    raise HTTPException(status.HTTP_409_CONFLICT, "The draft needs a confirmed PDF")
                document.is_published = True

            summary = DocumentSummary(id=document.id, title=document.title, kind=document.kind)
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error
    except StorageUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Document storage unavailable") from error

    response.headers["Cache-Control"] = "no-store"
    return summary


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


@router.get(
    "/{document_id}/download",
    dependencies=[Depends(get_current_user)],
    response_class=Response,
    summary="Download a published PDF",
    responses={
        200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}},
        401: {"description": "Invalid or missing access token"},
        404: {"description": "Published PDF not found"},
        503: {"description": "Database or PDF storage is unavailable"},
    },
)
def download_document(document_id: UUID) -> Response:
    statement = (
        select(DocumentVersion)
        .join(Document)
        .where(Document.id == document_id, Document.is_published, DocumentVersion.stored_at.is_not(None))
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
    )
    try:
        with Session(engine) as session:
            version = session.scalar(statement)
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    if version is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Published PDF not found",
            headers={"Cache-Control": "no-store"},
        )

    try:
        content = read_pdf(version)
    except StorageUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "PDF storage unavailable") from error

    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="{document_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )
