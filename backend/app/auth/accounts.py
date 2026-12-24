from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.credentials import password_hasher
from app.auth.models import User
from app.database import engine


class AccountAlreadyExistsError(Exception):
    pass


def create_account(email: str, password: str) -> UUID:
    user = User(email=email, password_hash=password_hasher.hash(password))
    try:
        with Session(engine) as session:
            session.add(user)
            session.flush()
            user_id = user.id
            session.commit()
    except IntegrityError as error:
        if isinstance(error.orig, UniqueViolation) and error.orig.diag.constraint_name == "uq_users_email":
            raise AccountAlreadyExistsError from error
        raise
    return user_id
