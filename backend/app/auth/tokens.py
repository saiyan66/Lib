import os
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from jwt.exceptions import InvalidSubjectError

JWT_SECRET = os.environ.get("JWT_SECRET", "")
if len(JWT_SECRET.encode("utf-8")) < 32:
    raise RuntimeError("Set JWT_SECRET to a random signing key of at least 32 bytes")

ACCESS_TOKEN_SECONDS = 15 * 60
JWT_ISSUER = "digital-library"
JWT_AUDIENCE = "digital-library-api"
JWT_ALGORITHM = "HS256"


def issue_access_token(user_id: UUID) -> str:
    issued_at = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "iat": issued_at,
            "exp": issued_at + timedelta(seconds=ACCESS_TOKEN_SECONDS),
        },
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )


def read_access_token_subject(token: str) -> UUID:
    claims = jwt.decode(
        token,
        JWT_SECRET,
        algorithms=[JWT_ALGORITHM],
        issuer=JWT_ISSUER,
        audience=JWT_AUDIENCE,
        options={"require": ["sub", "iss", "aud", "iat", "exp"], "strict_aud": True},
    )
    try:
        return UUID(claims["sub"])
    except ValueError as error:
        raise InvalidSubjectError("Invalid account identifier") from error
