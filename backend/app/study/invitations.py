from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.auth.credentials import AccountEmail
from app.auth.models import User
from app.study.models import InvitationStatus, StudyRoom, StudyRoomInvitation, StudyRoomMember
from app.study.schemas import RoomMetadata
from app.study.service import Reader, hosted_room, study_transaction

router = APIRouter(prefix="/api/v1", tags=["Study room invitations"])


class InviteReader(BaseModel):
    email: AccountEmail


class InvitationState(BaseModel):
    status: InvitationStatus


class InboxInvitation(BaseModel):
    id: UUID
    room: RoomMetadata
    host_name: str
    sent_at: datetime


class InvitationPage(BaseModel):
    items: list[InboxInvitation]
    next_offset: int | None


class InvitationDecision(BaseModel):
    decision: Literal["accepted", "declined"]


@router.post("/study-rooms/{room_id}/invitations", summary="Invite a reader to a private room you host")
def send_invitation(room_id: UUID, payload: InviteReader, host: Reader, response: Response) -> InvitationState:
    with study_transaction() as session:
        room = hosted_room(session, room_id, host.id, lock=True)
        if room.visibility != "private":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Private study room not found")
        recipient_id = session.scalar(select(User.id).where(User.email == payload.email, User.is_active).with_for_update(read=True))
        if recipient_id is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No active Libby account matches that email")
        if session.get(StudyRoomMember, (room_id, recipient_id)) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "That reader is already a member")

        invitation = session.scalar(select(StudyRoomInvitation).where(
            StudyRoomInvitation.room_id == room_id, StudyRoomInvitation.recipient_id == recipient_id,
        ))
        if invitation is None:
            session.add(StudyRoomInvitation(room_id=room_id, recipient_id=recipient_id))
        elif invitation.status != "pending":
            raise HTTPException(status.HTTP_409_CONFLICT, "That reader already responded to this invitation")

    response.headers["Cache-Control"] = "no-store"
    return InvitationState(status="pending")


@router.get("/study-room-invitations", summary="List pending private study-room invitations for your account")
def list_invitations(
    reader: Reader,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> InvitationPage:
    statement = (
        select(StudyRoomInvitation, StudyRoom, User.email)
        .join(StudyRoom, StudyRoom.id == StudyRoomInvitation.room_id)
        .join(User, User.id == StudyRoom.host_id)
        .where(StudyRoomInvitation.recipient_id == reader.id, StudyRoomInvitation.status == "pending", User.is_active)
        .order_by(StudyRoomInvitation.sent_at.desc(), StudyRoomInvitation.id.desc())
        .offset(offset)
        .limit(limit + 1)
    )
    with study_transaction() as session:
        rows = session.execute(statement).all()
        items = [InboxInvitation(
            id=invitation.id, room=RoomMetadata.model_validate(room),
            host_name=email.partition("@")[0], sent_at=invitation.sent_at,
        ) for invitation, room, email in rows[:limit]]

    response.headers["Cache-Control"] = "no-store"
    return InvitationPage(items=items, next_offset=offset + limit if len(rows) > limit else None)


@router.put("/study-room-invitations/{invitation_id}", summary="Accept or decline your private study-room invitation")
def decide_invitation(invitation_id: UUID, payload: InvitationDecision, reader: Reader, response: Response) -> InvitationState:
    with study_transaction() as session:
        invitation = session.scalar(
            select(StudyRoomInvitation)
            .join(StudyRoom, StudyRoom.id == StudyRoomInvitation.room_id)
            .join(User, User.id == StudyRoom.host_id)
            .where(StudyRoomInvitation.id == invitation_id, StudyRoomInvitation.recipient_id == reader.id, User.is_active)
            .with_for_update(of=StudyRoomInvitation)
        )
        if invitation is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found")
        if invitation.status not in ("pending", payload.decision):
            raise HTTPException(status.HTTP_409_CONFLICT, "You already responded to this invitation")
        if invitation.status == "pending":
            if payload.decision == "accepted":
                session.execute(insert(StudyRoomMember).values(
                    room_id=invitation.room_id, user_id=reader.id,
                ).on_conflict_do_nothing())
            invitation.status = payload.decision

    response.headers["Cache-Control"] = "no-store"
    return InvitationState(status=payload.decision)
