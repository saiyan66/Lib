from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, SecretStr
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.accounts import AccountAlreadyExistsError, create_account
from app.auth.credentials import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, AccountEmail, password_hasher
from app.auth.dependencies import AuthenticatedAccount, get_current_user
from app.auth.models import AccountRole, User
from app.auth.tokens import ACCESS_TOKEN_SECONDS, issue_access_token
from app.auth.validation import AuthRoute
from app.database import engine

DUMMY_PASSWORD_HASH = password_hasher.hash("unused fallback for missing accounts")

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"], route_class=AuthRoute)


class CredentialsRequest(BaseModel):
    email: AccountEmail
    password: SecretStr


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class CurrentAccount(BaseModel):
    id: UUID
    email: str


class AccountProfile(CurrentAccount):
    role: AccountRole | None = None


def authenticate(email: str, password: str) -> User | None:
    if not 0 < len(password) <= MAX_PASSWORD_LENGTH:
        return None

    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == email))

    # Verify a hash even for unknown accounts to keep the failure paths similar.
    stored_hash = user.password_hash if user else None
    if password_hasher.verify(password, stored_hash or DUMMY_PASSWORD_HASH) and user and stored_hash and user.is_active:
        return user
    return None


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    responses={
        409: {"description": "An account already exists for this email"},
        503: {"description": "Database is unavailable"},
    },
)
def register(credentials: CredentialsRequest, response: Response) -> CurrentAccount:
    password = credentials.password.get_secret_value()
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Use a password of {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters.",
        )

    try:
        user_id = create_account(credentials.email, password)
    except AccountAlreadyExistsError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account already exists for this email.") from error
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    response.headers["Cache-Control"] = "no-store"
    return CurrentAccount(id=user_id, email=credentials.email)


@router.post(
    "/login",
    description="Sign in with an existing account. To create one, use POST /api/v1/auth/register.",
    responses={
        401: {"description": "Invalid email or password"},
        503: {"description": "Database is unavailable"},
    },
)
def login(credentials: CredentialsRequest, response: Response) -> TokenResponse:
    try:
        user = authenticate(credentials.email, credentials.password.get_secret_value())
    except OperationalError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")

    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(
        access_token=issue_access_token(user.id),
        expires_in=ACCESS_TOKEN_SECONDS,
    )


@router.get(
    "/me",
    summary="Get the signed-in account",
    description="Use the access_token from login in Swagger's Authorize dialog.",
    response_model_exclude_none=True,
    responses={
        401: {"description": "Invalid or missing access token"},
        503: {"description": "Database is unavailable"},
    },
)
def get_me(
    response: Response,
    user: Annotated[AuthenticatedAccount, Depends(get_current_user)],
    include_role: Annotated[bool, Query(description="Include the current account role")] = False,
) -> AccountProfile:
    response.headers["Cache-Control"] = "no-store"
    return AccountProfile(id=user.id, email=user.email, role=user.role if include_role else None)
