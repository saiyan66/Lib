import re
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.catalog.versions import require_current_version
from app.database import engine
from app.document_qa.provider import AnswerQuotaExceeded, AnswerServiceUnavailable, InvalidModelAnswer, generate_answer
from app.indexing.search import SearchExcerpt, SearchIndexStatus, index_status_for, search_pages

router = APIRouter(prefix="/api/v1/documents", tags=["Document Q&A"])
EVIDENCE_LIMIT = 5


class DocumentQuestion(BaseModel):
    version_id: UUID
    question: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$",
    )]


class DocumentAnswer(BaseModel):
    version_id: UUID
    index_status: SearchIndexStatus
    status: Literal["answered", "insufficient_evidence", "index_unavailable"]
    answer: str | None = None
    citations: list[SearchExcerpt] = Field(default_factory=list)


def retrieve_evidence(session: Session, version_id: UUID, question: str) -> list[SearchExcerpt]:
    excerpts = search_pages(session, version_id, question, EVIDENCE_LIMIT)
    if excerpts:
        return excerpts

    # Extra words in a natural-language question can prevent an all-term match.
    words = dict.fromkeys(re.findall(r"\w+(?:[-']\w+)*", question.casefold()))
    fallback = " OR ".join(f'"{word}"' for word in words)
    return search_pages(session, version_id, fallback, EVIDENCE_LIMIT) if fallback else []


@router.post(
    "/{document_id}/questions",
    dependencies=[Depends(get_current_user)],
    summary="Answer a question using passages from the current published PDF",
    responses={
        401: {"description": "Invalid or missing access token"},
        404: {"description": "Published PDF not found"},
        409: {"description": "The requested version is no longer the current published PDF"},
        429: {"description": "The answer provider reached its rate or usage limit"},
        502: {"description": "The answer service returned an unusable response"},
        503: {"description": "The database or answer service is unavailable"},
    },
)
def answer_question(document_id: UUID, payload: DocumentQuestion, response: Response) -> DocumentAnswer:
    try:
        with Session(engine) as session:
            version = require_current_version(session, document_id, payload.version_id, action="asking a question")
            index_status = index_status_for(session, version.id)
            excerpts = retrieve_evidence(session, version.id, payload.question) if index_status == "ready" else []
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    response.headers["Cache-Control"] = "no-store"
    if index_status not in ("ready", "no_text"):
        return DocumentAnswer(version_id=payload.version_id, index_status=index_status, status="index_unavailable")
    if not excerpts:
        return DocumentAnswer(version_id=payload.version_id, index_status=index_status, status="insufficient_evidence")

    try:
        generated = generate_answer(payload.question, excerpts)
        if generated.answer is None and not generated.page_numbers:
            return DocumentAnswer(version_id=payload.version_id, index_status=index_status, status="insufficient_evidence")

        answer = (generated.answer or "").strip()
        evidence_by_page = {excerpt.page_number: excerpt for excerpt in excerpts}
        pages = dict.fromkeys(generated.page_numbers)
        if not answer or not pages or not pages.keys() <= evidence_by_page.keys():
            raise InvalidModelAnswer
    except AnswerQuotaExceeded as error:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "The answer provider reached its usage limit. Try again later.",
        ) from error
    except AnswerServiceUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from error
    except InvalidModelAnswer as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The answer service returned an unusable response.") from error

    return DocumentAnswer(
        version_id=payload.version_id,
        index_status=index_status,
        status="answered",
        answer=answer,
        citations=[evidence_by_page[page] for page in pages],
    )
