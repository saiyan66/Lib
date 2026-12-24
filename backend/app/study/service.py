from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedAccount, get_current_user
from app.database import engine
from app.study.models import StudyRoom

Reader = Annotated[AuthenticatedAccount, Depends(get_current_user)]


@contextmanager
def study_transaction():
    try:
        with Session(engine) as session, session.begin():
            yield session
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error


def hosted_room(session: Session, room_id: UUID, host_id: UUID, *, lock: bool = False) -> StudyRoom:
    statement = select(StudyRoom).where(StudyRoom.id == room_id, StudyRoom.host_id == host_id)
    if lock:
        statement = statement.with_for_update()
    room = session.scalar(statement)
    if room is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Study room not found")
    return room
