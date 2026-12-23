import json
import logging
import subprocess
import sys
from datetime import timedelta
from time import sleep
from uuid import UUID

from sqlalchemy import func, insert, select
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.catalog.models import Document, DocumentVersion
from app.catalog.storage import StorageUnavailable, read_pdf
from app.database import engine
from app.indexing.models import DocumentIndexJob, DocumentPageText

POLL_SECONDS = 3
EXTRACT_SECONDS = 60
CLAIM_WINDOW = timedelta(minutes=3)
RETRY_DELAY = timedelta(seconds=30)
MAX_ATTEMPTS = 3
logger = logging.getLogger(__name__)


def claim_job() -> tuple[DocumentVersion, int] | None:
    with Session(engine, expire_on_commit=False) as session, session.begin():
        row = session.execute(
            select(DocumentIndexJob, DocumentVersion, func.statement_timestamp())
            .join(DocumentVersion, DocumentVersion.id == DocumentIndexJob.version_id)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(
                DocumentIndexJob.status.in_(("pending", "processing")),
                DocumentIndexJob.available_at <= func.statement_timestamp(),
                DocumentVersion.stored_at.is_not(None),
                Document.is_published,
            )
            .order_by(DocumentIndexJob.available_at, DocumentIndexJob.version_id)
            .limit(1)
            .with_for_update(of=DocumentIndexJob, skip_locked=True)
        ).one_or_none()
        if row is None:
            return None
        job, version, now = row
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            job.last_error = "worker_interrupted"
            logger.warning("Index job %s ran out of attempts after interruption", version.id)
            return None
        job.status = "processing"
        job.attempts += 1
        job.available_at = now + CLAIM_WINDOW
        return version, job.attempts


def finish_job(
    version_id: UUID,
    attempt: int,
    pages: list[tuple[int, str]],
    *,
    error: str | None = None,
    retry: bool = False,
) -> None:
    with Session(engine) as session, session.begin():
        job = session.get(DocumentIndexJob, version_id, with_for_update=True)
        # An expired claim can be reclaimed while its original worker is still running.
        if job is None or job.status != "processing" or job.attempts != attempt:
            return
        job.last_error = error
        if error is None:
            job.status = "ready" if pages else "no_text"
            if pages:
                session.execute(insert(DocumentPageText), [
                    {"version_id": version_id, "page_number": number, "text": text}
                    for number, text in pages
                ])
        elif retry and attempt < MAX_ATTEMPTS:
            job.status = "pending"
            now = session.execute(select(func.statement_timestamp())).scalar_one()
            job.available_at = now + RETRY_DELAY
        else:
            job.status = "failed"
        status = job.status
    logger.info("Index job %s attempt %s: %s (%s)", version_id, attempt, status, error or "ok")


def process_next() -> bool:
    claim = claim_job()
    if claim is None:
        return False
    version, attempt = claim
    try:
        extraction = subprocess.run(
            [sys.executable, "-m", "app.indexing.extract"],
            input=read_pdf(version),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=EXTRACT_SECONDS,
            check=True,
            env={"PYTHONDONTWRITEBYTECODE": "1"},
        )
    except StorageUnavailable:
        finish_job(version.id, attempt, [], error="storage_unavailable", retry=True)
    except subprocess.TimeoutExpired:
        finish_job(version.id, attempt, [], error="extraction_timeout", retry=True)
    except subprocess.CalledProcessError:
        finish_job(version.id, attempt, [], error="extraction_failed")
    else:
        finish_job(version.id, attempt, json.loads(extraction.stdout))
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            if process_next():
                continue
        except (OperationalError, TimeoutError):
            logger.warning("Index worker could not connect to PostgreSQL")
        sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
