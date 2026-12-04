import os
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, SecretStr
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth.credentials import MAX_PASSWORD_LENGTH, AccountEmail, password_hasher
from app.auth.models import User
from app.database import engine

JWT_SECRET = os.environ.get("JWT_SECRET", "")
if len(JWT_SECRET.encode("utf-8")) < 32:
    raise RuntimeError("Set JWT_SECRET to a random signing key of at least 32 bytes")

ACCESS_TOKEN_SECONDS = 15 * 60
JWT_ISSUER = "digital-library"
JWT_AUDIENCE = "digital-library-api"
DUMMY_PASSWORD_HASH = password_hasher.hash("unused fallback for missing accounts")

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    email: AccountEmail
    password: SecretStr


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


def authenticate(email: str, password: str) -> User | None:
    if not 0 < len(password) <= MAX_PASSWORD_LENGTH:
        return None

    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == email))

    # Verify a hash even for unknown accounts to keep the failure paths similar.
    stored_hash = user.password_hash if user else DUMMY_PASSWORD_HASH
    if password_hasher.verify(password, stored_hash) and user and user.is_active:
        return user
    return None


@router.post(
    "/login",
    description=(
        "Sign in with an existing account. To create your first local account, run this "
        "from the project directory and follow the password prompts.\n\n"
        "```sh\n"
        "docker compose exec api python -m app.auth.create_user reader@example.com\n"
        "```\n\n"
        "Submit the same email and password in the login request."
    ),
    responses={
        401: {"description": "Invalid email or password"},
        503: {"description": "Database is unavailable"},
    },
)
def login(credentials: LoginRequest, response: Response) -> TokenResponse:
    try:
        user = authenticate(credentials.email, credentials.password.get_secret_value())
    except OperationalError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")

    issued_at = datetime.now(UTC)
    access_token = jwt.encode(
        {
            "sub": str(user.id),
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "iat": issued_at,
            "exp": issued_at + timedelta(seconds=ACCESS_TOKEN_SECONDS),
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=access_token, expires_in=ACCESS_TOKEN_SECONDS)
