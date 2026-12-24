from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, StrictBool, StringConstraints
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.models import User
from app.study.codes import room_code, room_id_from_code
from app.study.models import JoinRequestStatus, StudyRoom, StudyRoomJoinRequest, StudyRoomMember
from app.study.schemas import RoomMetadata
from app.study.service import Reader, hosted_room, study_transaction

router = APIRouter(prefix="/api/v1/study-rooms", tags=["Study rooms"])
RoomAccess = Literal["available", "host", "member", "pending", "declined"]
ROOM_TIMER_DURATION = timedelta(minutes=25)
PUBLIC_REQUESTS_ALLOWED = and_(StudyRoom.visibility == "public", StudyRoom.is_open)


class RoomSummary(RoomMetadata):
    is_open: bool
    access: RoomAccess


class RoomPage(BaseModel):
    items: list[RoomSummary]
    next_offset: int | None


class RoomMember(BaseModel):
    user_id: UUID
    display_name: str
    is_host: bool


class RoomTimer(BaseModel):
    started_at: datetime
    ends_at: datetime


class RoomDetail(RoomMetadata):
    is_open: bool
    join_code: str | None
    members: list[RoomMember]
    next_offset: int | None
    timer: RoomTimer | None
    server_time: datetime


class AccessStatus(BaseModel):
    access: RoomAccess


class JoinByCode(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{22}$")]


class RoomAvailability(BaseModel):
    is_open: StrictBool


class PendingRequest(BaseModel):
    user_id: UUID
    requester_name: str
    requested_at: datetime


class RequestPage(BaseModel):
    items: list[PendingRequest]
    next_offset: int | None


class RequestDecision(BaseModel):
    decision: Literal["approved", "declined"]


class DecisionStatus(BaseModel):
    status: Literal["approved", "declined"]


def access_for(room: StudyRoom, reader_id: UUID, member_id: UUID | None, request_status: JoinRequestStatus | None) -> RoomAccess:
    if room.host_id == reader_id:
        return "host"
    if member_id is not None:
        return "member"
    if request_status in ("pending", "declined"):
        return request_status
    return "available"


def timer_for(room: StudyRoom) -> RoomTimer | None:
    if room.timer_started_at is None or room.timer_ends_at is None:
        return None
    return RoomTimer(
        started_at=room.timer_started_at.astimezone(UTC),
        ends_at=room.timer_ends_at.astimezone(UTC),
    )


@router.get("", summary="List open public study rooms and rooms you belong to")
def list_rooms(
    reader: Reader,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> RoomPage:
    statement = (
        select(StudyRoom, StudyRoomMember.user_id, StudyRoomJoinRequest.status)
        .join(User, User.id == StudyRoom.host_id)
        .outerjoin(StudyRoomMember, and_(StudyRoomMember.room_id == StudyRoom.id, StudyRoomMember.user_id == reader.id))
        .outerjoin(StudyRoomJoinRequest, and_(
            StudyRoomJoinRequest.room_id == StudyRoom.id, StudyRoomJoinRequest.user_id == reader.id,
        ))
        .where(User.is_active, or_(PUBLIC_REQUESTS_ALLOWED, StudyRoomMember.user_id.is_not(None)))
        .order_by((StudyRoom.host_id == reader.id).desc(), StudyRoom.created_at.desc(), StudyRoom.id.desc())
        .offset(offset)
        .limit(limit + 1)
    )
    with study_transaction() as session:
        rows = session.execute(statement).all()
        items = [RoomSummary(
            id=room.id, name=room.name, description=room.description, visibility=room.visibility, is_open=room.is_open,
            access=access_for(room, reader.id, member_id, request_status),
        ) for room, member_id, request_status in rows[:limit]]

    response.headers["Cache-Control"] = "no-store"
    return RoomPage(items=items, next_offset=offset + limit if len(rows) > limit else None)


@router.get("/{room_id}", summary="Read a study room, member roster, and timer")
def read_room(
    room_id: UUID,
    reader: Reader,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> RoomDetail:
    with study_transaction() as session:
        result = session.execute(
            select(StudyRoom, func.statement_timestamp())
            .join(StudyRoomMember, StudyRoomMember.room_id == StudyRoom.id)
            .join(User, User.id == StudyRoom.host_id)
            .where(StudyRoom.id == room_id, StudyRoomMember.user_id == reader.id, User.is_active)
        ).one_or_none()
        if result is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "Study room not found", headers={"Cache-Control": "no-store"},
            )
        room, server_time = result

        rows = session.execute(
            select(User.id, User.email)
            .join(StudyRoomMember, StudyRoomMember.user_id == User.id)
            .where(StudyRoomMember.room_id == room_id, User.is_active)
            .order_by((User.id == room.host_id).desc(), User.id)
            .offset(offset)
            .limit(limit + 1)
        ).all()
        detail = RoomDetail(
            id=room.id,
            name=room.name,
            description=room.description,
            visibility=room.visibility,
            is_open=room.is_open,
            join_code=room_code(room.id) if room.visibility == "public" and room.host_id == reader.id else None,
            members=[
                RoomMember(user_id=user_id, display_name=email.partition("@")[0], is_host=user_id == room.host_id)
                for user_id, email in rows[:limit]
            ],
            next_offset=offset + limit if len(rows) > limit else None,
            timer=timer_for(room),
            server_time=server_time.astimezone(UTC),
        )

    response.headers["Cache-Control"] = "no-store"
    return detail


@router.post(
    "/{room_id}/timer/start",
    summary="Start a 25-minute study timer as the host",
    description="Returns the existing timer while a round is running.",
    responses={
        401: {"description": "Invalid or missing access token"},
        404: {"description": "Study room not found for this host"},
        503: {"description": "Database is unavailable"},
    },
)
def start_room_timer(room_id: UUID, host: Reader, response: Response) -> RoomTimer:
    with study_transaction() as session:
        room = hosted_room(session, room_id, host.id, lock=True)
        now = session.execute(select(func.clock_timestamp())).scalar_one().astimezone(UTC)
        timer = timer_for(room)
        if timer is None or timer.ends_at <= now:
            timer = RoomTimer(started_at=now, ends_at=now + ROOM_TIMER_DURATION)
            room.timer_started_at = timer.started_at
            room.timer_ends_at = timer.ends_at

    response.headers["Cache-Control"] = "no-store"
    return timer


@router.put("/{room_id}/open", summary="Open or close a room to new join requests")
def set_room_availability(room_id: UUID, availability: RoomAvailability, host: Reader, response: Response) -> RoomAvailability:
    with study_transaction() as session:
        room = hosted_room(session, room_id, host.id, lock=True)
        room.is_open = availability.is_open
    response.headers["Cache-Control"] = "no-store"
    return availability


def request_public_membership(session: Session, room_id: UUID | None, reader_id: UUID) -> RoomSummary:
    # Serialize availability changes and membership decisions with new requests.
    room = session.scalar(select(StudyRoom).join(User, User.id == StudyRoom.host_id).where(
        StudyRoom.id == room_id, PUBLIC_REQUESTS_ALLOWED, User.is_active,
    ).with_for_update(of=StudyRoom))
    if room is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Study room not found")

    membership = session.get(StudyRoomMember, (room.id, reader_id))
    request = session.get(StudyRoomJoinRequest, (room.id, reader_id))
    access = access_for(room, reader_id, membership.user_id if membership else None, request.status if request else None)
    if access == "available":
        if request is None:
            session.add(StudyRoomJoinRequest(room_id=room.id, user_id=reader_id))
        access = "pending"
    return RoomSummary(
        id=room.id, name=room.name, description=room.description,
        visibility=room.visibility, is_open=room.is_open, access=access,
    )


@router.put("/join-by-code", summary="Request membership in an open public room using its code")
def request_to_join_by_code(payload: JoinByCode, reader: Reader, response: Response) -> RoomSummary:
    with study_transaction() as session:
        summary = request_public_membership(session, room_id_from_code(payload.code), reader.id)
    response.headers["Cache-Control"] = "no-store"
    return summary


@router.put("/{room_id}/join-request", summary="Request membership in an open public room")
def request_to_join(room_id: UUID, reader: Reader, response: Response) -> AccessStatus:
    with study_transaction() as session:
        summary = request_public_membership(session, room_id, reader.id)

    response.headers["Cache-Control"] = "no-store"
    return AccessStatus(access=summary.access)


@router.get("/{room_id}/join-requests", summary="List pending requests for a room you host")
def list_join_requests(
    room_id: UUID,
    host: Reader,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> RequestPage:
    statement = (
        select(StudyRoomJoinRequest.user_id, User.email, StudyRoomJoinRequest.requested_at)
        .join(User, User.id == StudyRoomJoinRequest.user_id)
        .where(StudyRoomJoinRequest.room_id == room_id, StudyRoomJoinRequest.status == "pending", User.is_active)
        .order_by(StudyRoomJoinRequest.requested_at, StudyRoomJoinRequest.user_id)
        .offset(offset)
        .limit(limit + 1)
    )
    with study_transaction() as session:
        hosted_room(session, room_id, host.id)
        rows = session.execute(statement).all()
        items = [
            PendingRequest(user_id=user_id, requester_name=email.partition("@")[0], requested_at=requested_at)
            for user_id, email, requested_at in rows[:limit]
        ]

    response.headers["Cache-Control"] = "no-store"
    return RequestPage(items=items, next_offset=offset + limit if len(rows) > limit else None)


@router.put("/{room_id}/join-requests/{user_id}", summary="Approve or decline a join request as the host")
def decide_join_request(room_id: UUID, user_id: UUID, payload: RequestDecision, host: Reader, response: Response) -> DecisionStatus:
    with study_transaction() as session:
        hosted_room(session, room_id, host.id, lock=True)
        request = session.get(StudyRoomJoinRequest, (room_id, user_id))
        if request is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Join request not found")
        if request.status != "pending" and request.status != payload.decision:
            raise HTTPException(status.HTTP_409_CONFLICT, "This join request already has a decision")
        if request.status == "pending":
            if payload.decision == "approved":
                active = session.scalar(select(User.id).where(User.id == user_id, User.is_active).with_for_update(read=True))
                if active is None:
                    raise HTTPException(status.HTTP_409_CONFLICT, "The requesting account is inactive")
                session.execute(insert(StudyRoomMember).values(room_id=room_id, user_id=user_id).on_conflict_do_nothing())
            request.status = payload.decision

    response.headers["Cache-Control"] = "no-store"
    return DecisionStatus(status=payload.decision)
