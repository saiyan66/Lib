import os
import re
import secrets
from datetime import UTC, datetime, timedelta
from functools import partial
from hashlib import sha256

from fastapi import APIRouter, HTTPException, Request, Response, status
from google.auth import exceptions as google_errors
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from pydantic import BaseModel, SecretStr, TypeAdapter
from requests import Session as HTTPSession
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.credentials import AccountEmail
from app.auth.models import GoogleSignInChallenge, User
from app.auth.routes import TokenResponse
from app.auth.tokens import ACCESS_TOKEN_SECONDS, issue_access_token
from app.auth.validation import AuthRoute
from app.database import engine

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
CHALLENGE_SECONDS = 300
COOKIE_PATH = "/api/v1/auth/google"
NONCE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
account_email = TypeAdapter(AccountEmail)

router = APIRouter(prefix=COOKIE_PATH, tags=["Authentication"], route_class=AuthRoute)


class GoogleChallenge(BaseModel):
    client_id: str
    nonce: str
    expires_in: int


class GoogleCredential(BaseModel):
    credential: SecretStr


def cookie_name(nonce: str) -> str:
    return f"libby_google_{nonce}"


def verify_google_credential(credential: str) -> dict:
    with HTTPSession() as session:
        transport = partial(GoogleRequest(session=session), timeout=5)
        return id_token.verify_oauth2_token(credential, transport, GOOGLE_CLIENT_ID)


@router.post("/challenge", response_model=GoogleChallenge, responses={204: {"description": "Google sign-in is disabled"}})
def google_challenge(request: Request, response: Response) -> GoogleChallenge | Response:
    if not GOOGLE_CLIENT_ID:
        return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "no-store"})

    nonce = secrets.token_urlsafe(32)
    binding = secrets.token_urlsafe(32)
    try:
        with Session(engine) as session, session.begin():
            session.execute(delete(GoogleSignInChallenge).where(GoogleSignInChallenge.expires_at <= func.now()))
            session.add(GoogleSignInChallenge(
                nonce=nonce,
                browser_binding_hash=sha256(binding.encode()).hexdigest(),
                expires_at=datetime.now(UTC) + timedelta(seconds=CHALLENGE_SECONDS),
            ))
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    response.set_cookie(
        cookie_name(nonce), binding, max_age=CHALLENGE_SECONDS, path=COOKIE_PATH,
        httponly=True, secure=request.url.hostname not in {"localhost", "127.0.0.1", "::1"},
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return GoogleChallenge(client_id=GOOGLE_CLIENT_ID, nonce=nonce, expires_in=CHALLENGE_SECONDS)


@router.post("", responses={
    401: {"description": "The Google sign-in could not be verified"},
    409: {"description": "Use the original sign-in method for the existing account"},
    503: {"description": "Google sign-in is temporarily unavailable"},
})
def google_sign_in(credentials: GoogleCredential, request: Request, response: Response) -> TokenResponse:
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Google sign-in is disabled")

    invalid = HTTPException(status.HTTP_401_UNAUTHORIZED, "Google sign-in could not be verified. Try again.")
    credential = credentials.credential.get_secret_value()
    if not 0 < len(credential) <= 8192:
        raise invalid
    try:
        claims = verify_google_credential(credential)
        email = account_email.validate_python(claims.get("email"))
    except google_errors.TransportError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google sign-in is unavailable") from error
    except (ValueError, google_errors.GoogleAuthError):
        raise invalid from None

    subject = claims.get("sub")
    nonce = claims.get("nonce")
    if claims.get("email_verified") is not True or not isinstance(subject, str) or not 0 < len(subject) <= 255:
        raise invalid
    if not isinstance(nonce, str) or not NONCE_PATTERN.fullmatch(nonce):
        raise invalid
    binding = request.cookies.get(cookie_name(nonce))
    if binding is None:
        raise invalid

    try:
        with Session(engine) as session, session.begin():
            consumed = session.scalar(
                delete(GoogleSignInChallenge)
                .where(
                    GoogleSignInChallenge.nonce == nonce,
                    GoogleSignInChallenge.browser_binding_hash == sha256(binding.encode()).hexdigest(),
                    GoogleSignInChallenge.expires_at > func.now(),
                )
                .returning(GoogleSignInChallenge.nonce)
            )
            if consumed is None:
                raise invalid

            lookup = select(User.id, User.is_active).where(User.google_subject == subject)
            account = session.execute(lookup).one_or_none()
            if account is None:
                session.execute(insert(User).values(email=email, google_subject=subject).on_conflict_do_nothing())
                account = session.execute(lookup).one_or_none()
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    response.delete_cookie(cookie_name(nonce), path=COOKIE_PATH)
    response.headers["Cache-Control"] = "no-store"
    if account is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This email already has an account. Use your original sign-in method.",
            headers=dict(response.headers),
        )
    user_id, is_active = account
    if not is_active:
        raise HTTPException(invalid.status_code, invalid.detail, headers=dict(response.headers))
    return TokenResponse(access_token=issue_access_token(user_id), expires_in=ACCESS_TOKEN_SECONDS)
