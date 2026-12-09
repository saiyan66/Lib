from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.models import AccountRole, User
from app.auth.tokens import read_access_token_subject
from app.database import engine

bearer_scheme = HTTPBearer(bearerFormat="JWT", auto_error=False)


@dataclass(frozen=True, slots=True)
class AuthenticatedAccount:
    id: UUID
    email: str
    role: AccountRole


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AuthenticatedAccount:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Invalid or missing access token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    try:
        user_id = read_access_token_subject(credentials.credentials)
    except InvalidTokenError as error:
        raise unauthorized from error

    try:
        with Session(engine) as session:
            account = session.execute(
                select(User.id, User.email, User.role).where(User.id == user_id, User.is_active)
            ).one_or_none()
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    if account is None:
        raise unauthorized

    account_id, email, role = account
    return AuthenticatedAccount(id=account_id, email=email, role=role)


def require_admin(
    account: Annotated[AuthenticatedAccount, Depends(get_current_user)],
) -> AuthenticatedAccount:
    if account.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return account
