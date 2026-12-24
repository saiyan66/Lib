from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.indexing.models import DocumentIndexJob, DocumentIndexStatus

SearchIndexStatus = Literal[DocumentIndexStatus, "not_queued"]


class SearchExcerpt(BaseModel):
    page_number: int
    excerpt: str


# Overlap long page segments so a phrase can still match near a segment boundary.
SEARCH_PAGES = text("""
    WITH search_query AS (
        SELECT websearch_to_tsquery('english', :query) AS terms
    ),
    segments AS (
        SELECT page_number, starts_at, substr(pages.text, starts_at, 9000) AS passage
        FROM document_page_text AS pages
        CROSS JOIN LATERAL generate_series(1, length(pages.text), 8000) AS segment(starts_at)
        WHERE pages.version_id = :version_id
    ),
    best_per_page AS (
        SELECT DISTINCT ON (page_number)
            page_number, passage, terms, ts_rank_cd(words, terms) AS rank
        FROM segments
        CROSS JOIN search_query
        CROSS JOIN LATERAL (SELECT to_tsvector('english', passage) AS words) AS tokens
        WHERE querytree(terms) NOT IN ('', 'T') AND words @@ terms
        ORDER BY page_number, rank DESC, starts_at
    ),
    matches AS (
        SELECT * FROM best_per_page
        ORDER BY rank DESC, page_number
        LIMIT :limit
    )
    SELECT page_number, left(ts_headline(
        'english', passage, terms,
        'StartSel="", StopSel="", MaxFragments=1, MinWords=12, MaxWords=40'
    ), 900) AS excerpt
    FROM matches
    ORDER BY rank DESC, page_number
""")


def index_status_for(session: Session, version_id: UUID) -> SearchIndexStatus:
    job = session.get(DocumentIndexJob, version_id)
    return job.status if job is not None else "not_queued"


def search_pages(session: Session, version_id: UUID, query: str, limit: int) -> list[SearchExcerpt]:
    rows = session.execute(SEARCH_PAGES, {"version_id": version_id, "query": query, "limit": limit})
    return [SearchExcerpt(page_number=page_number, excerpt=excerpt) for page_number, excerpt in rows]
