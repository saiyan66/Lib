import psycopg
from fastapi import FastAPI, Response, status

from app.auth.google import router as google_router
from app.auth.routes import router as auth_router
from app.catalog.routes import router as catalog_router
from app.document_qa.routes import router as document_qa_router
from app.study.access import router as study_access_router
from app.study.board import router as study_board_router
from app.study.invitations import router as study_invitations_router
from app.study.routes import router as study_router

app = FastAPI(
    title="Library 2.0",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
    swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
)
app.include_router(auth_router)
app.include_router(google_router)
app.include_router(catalog_router)
app.include_router(document_qa_router)
app.include_router(study_router)
app.include_router(study_access_router)
app.include_router(study_board_router)
app.include_router(study_invitations_router)


@app.get("/api/health", tags=["Service status"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get(
    "/api/ready",
    tags=["Service status"],
    responses={503: {"description": "PostgreSQL is unavailable"}},
)
def readiness(response: Response) -> dict[str, str]:
    try:
        with psycopg.connect(connect_timeout=3, options="-c statement_timeout=3000") as conn:
            conn.execute("SELECT 1")
    except psycopg.OperationalError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}

    return {"status": "ready"}
