import argparse
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.models import User
from app.database import engine


def main() -> None:
    parser = argparse.ArgumentParser(description="Grant admin access to an active library account.")
    parser.add_argument("account_id", type=UUID, help="Account UUID from GET /api/v1/auth/me")
    args = parser.parse_args()

    try:
        with Session(engine) as session, session.begin():
            account_id = session.scalar(
                update(User)
                .where(User.id == args.account_id, User.is_active)
                .values(role="admin")
                .returning(User.id)
            )
    except (OperationalError, TimeoutError):
        parser.exit(1, "Database unavailable\n")

    if account_id is None:
        parser.error("Active account not found")

    print(f"Admin access granted to {account_id}")


if __name__ == "__main__":
    main()
