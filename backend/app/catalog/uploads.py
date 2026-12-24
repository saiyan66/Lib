import hashlib
import json
from datetime import UTC, datetime
from typing import BinaryIO
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from pypdf import PdfReader
from pypdf.errors import DependencyError, PdfReadError, PyPdfError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.models import Document, DocumentKind, DocumentVersion
from app.catalog.storage import MAX_PDF_BYTES, object_is_stored, store_pdf
from app.database import engine


class InvalidPdf(Exception):
    pass


def count_pdf_pages(file: BinaryIO) -> int:
    try:
        file.seek(0)
        pdf = PdfReader(file, strict=True)
        page_count = 0 if pdf.is_encrypted else len(pdf.pages)
        if not page_count:
            raise PdfReadError("Encrypted or invalid PDF")
        return page_count
    except (PyPdfError, DependencyError, NotImplementedError, KeyError, ValueError, TypeError, IndexError, RecursionError) as error:
        raise InvalidPdf from error


def validate_pdf(upload: UploadFile) -> tuple[int, str, int]:
    size = upload.file.seek(0, 2)
    if size > MAX_PDF_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "PDF must be at most 10 MiB")
    if upload.content_type != "application/pdf":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Select a PDF file")

    try:
        page_count = count_pdf_pages(upload.file)
    except InvalidPdf as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid or encrypted PDF") from error

    upload.file.seek(0)
    return size, hashlib.file_digest(upload.file, "sha256").hexdigest(), page_count


def reserve_upload(
    uploader_id: UUID, request_key: UUID, title: str, kind: DocumentKind, size: int, checksum: str, page_count: int,
) -> tuple[Document, UUID]:
    request_hash = hashlib.sha256(json.dumps([title, kind, checksum]).encode()).hexdigest()
    lock = hashlib.sha256(uploader_id.bytes + request_key.bytes).digest()[:8]
    with Session(engine, expire_on_commit=False) as session, session.begin():
        # Serialize this uploader's request key only while reserving database records.
        session.execute(select(func.pg_advisory_xact_lock(int.from_bytes(lock, signed=True))))
        existing = session.execute(
            select(Document, DocumentVersion).join(DocumentVersion).where(
                DocumentVersion.uploaded_by_id == uploader_id, DocumentVersion.request_key == request_key,
            )
        ).one_or_none()
        if existing is not None:
            document, version = existing
            if version.request_hash != request_hash:
                raise HTTPException(status.HTTP_409_CONFLICT, "Idempotency-Key already used for a different upload")
            return document, version.id

        document = Document(id=uuid4(), title=title, kind=kind)
        session.add(document)
        session.flush()
        version_id = uuid4()
        session.add(DocumentVersion(
            id=version_id,
            document_id=document.id,
            version_number=1,
            uploaded_by_id=uploader_id,
            request_key=request_key,
            request_hash=request_hash,
            storage_key=f"documents/{document.id}/{version_id}.pdf",
            size_bytes=size,
            sha256=checksum,
            page_count=page_count,
        ))
        return document, version_id


def finish_upload(version_id: UUID, file: BinaryIO | None = None) -> bool:
    with Session(engine) as session, session.begin():
        version = session.scalar(select(DocumentVersion).where(DocumentVersion.id == version_id).with_for_update())
        if version is None:
            return False

        if not object_is_stored(version):
            if file is None:
                return False
            store_pdf(version, file)

        if version.stored_at is None:
            version.stored_at = datetime.now(UTC)
        return True
