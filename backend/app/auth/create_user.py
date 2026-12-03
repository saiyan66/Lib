import argparse
import sys
from getpass import getpass

from psycopg.errors import UniqueViolation
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.credentials import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    AccountEmail,
    password_hasher,
)
from app.auth.models import User
from app.database import engine


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a library account.")
    parser.add_argument("email")
    args = parser.parse_args()

    try:
        email = TypeAdapter(AccountEmail).validate_python(args.email)
    except ValidationError:
        parser.error("Enter a valid email address")

    if not sys.stdin.isatty():
        parser.error("Run this command in an interactive terminal")

    password = getpass("Password: ")
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        parser.error(f"Use {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match")

    with Session(engine) as session:
        session.add(User(email=email, password_hash=password_hasher.hash(password)))
        try:
            session.commit()
        except IntegrityError as error:
            if not isinstance(error.orig, UniqueViolation):
                raise
            parser.error("An account already exists for that email address")

    print(f"Created account for {email}")


if __name__ == "__main__":
    main()
