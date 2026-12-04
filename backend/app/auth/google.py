import logging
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
GOOGLE_CLOCK_SKEW_SECONDS = 30
CHALLENGE_SECONDS = 300
COOKIE_PATH = "/api/v1/auth/google"
NONCE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
account_email = TypeAdapter(AccountEmail)
logger = logging.getLogger("uvicorn.error")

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
        return id_token.verify_oauth2_token(
            credential, transport, GOOGLE_CLIENT_ID, clock_skew_in_seconds=GOOGLE_CLOCK_SKEW_SECONDS,
        )


def invalid_google_sign_in(reason: str) -> HTTPException:
    logger.info("Google sign-in rejected: %s", reason)
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Google sign-in could not be verified. Try again.")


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

    credential = credentials.credential.get_secret_value()
    if not 0 < len(credential) <= 8192:
        raise invalid_google_sign_in("credential size")
    try:
        claims = verify_google_credential(credential)
    except google_errors.TransportError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google sign-in is unavailable") from error
    except (ValueError, google_errors.GoogleAuthError) as error:
        raise invalid_google_sign_in(f"token verification ({type(error).__name__})") from None
    try:
        email = account_email.validate_python(claims.get("email"))
    except ValueError:
        raise invalid_google_sign_in("invalid email claim") from None

    subject = claims.get("sub")
    nonce = claims.get("nonce")
    if claims.get("email_verified") is not True or not isinstance(subject, str) or not 0 < len(subject) <= 255:
        raise invalid_google_sign_in("unverified email or invalid subject")
    if not isinstance(nonce, str) or not NONCE_PATTERN.fullmatch(nonce):
        raise invalid_google_sign_in("missing or invalid nonce")
    binding = request.cookies.get(cookie_name(nonce))
    if binding is None:
        raise invalid_google_sign_in("no browser binding cookie")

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
                raise invalid_google_sign_in("challenge expired, consumed, or browser binding mismatched")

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
        invalid = invalid_google_sign_in("account inactive")
        raise HTTPException(invalid.status_code, invalid.detail, headers=dict(response.headers))
    return TokenResponse(access_token=issue_access_token(user_id), expires_in=ACCESS_TOKEN_SECONDS)
