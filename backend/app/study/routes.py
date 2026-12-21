from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedAccount, get_current_user
from app.database import engine
from app.study.models import StudyRoom, StudyRoomMember

router = APIRouter(prefix="/api/v1/study-rooms", tags=["Study rooms"])


class CreateRoom(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00]+$")]


class CreatedRoom(BaseModel):
    id: UUID
    name: str
    created_at: datetime


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a study room and become its host",
    responses={
        401: {"description": "Invalid or missing access token"},
        409: {"description": "Idempotency-Key already used for a different room name"},
        503: {"description": "Database is unavailable"},
    },
)
def create_room(
    payload: CreateRoom,
    response: Response,
    host: Annotated[AuthenticatedAccount, Depends(get_current_user)],
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> CreatedRoom:
    try:
        with Session(engine) as session, session.begin():
            statement = insert(StudyRoom).values(name=payload.name, host_id=host.id, request_key=request_key)
            room = session.scalar(statement.on_conflict_do_nothing(
                constraint="uq_study_rooms_host_request",
            ).returning(StudyRoom))
            if room is None:
                room = session.scalars(select(StudyRoom).where(
                    StudyRoom.host_id == host.id,
                    StudyRoom.request_key == request_key,
                )).one()
                if room.name != payload.name:
                    raise HTTPException(status.HTTP_409_CONFLICT, "Idempotency-Key already used for a different room name")
            else:
                session.add(StudyRoomMember(room_id=room.id, user_id=host.id))

            created = CreatedRoom(id=room.id, name=room.name, created_at=room.created_at)
    except (OperationalError, TimeoutError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable") from error

    response.headers["Cache-Control"] = "no-store"
    return created
