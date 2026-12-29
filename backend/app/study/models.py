from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import User
from app.database import Base

JoinRequestStatus = Literal["pending", "approved", "declined"]
InvitationStatus = Literal["pending", "accepted", "declined"]
RoomVisibility = Literal["public", "private"]


class StudyRoom(Base):
    __tablename__ = "study_rooms"
    __table_args__ = (
        sa.UniqueConstraint("host_id", "request_key", name="uq_study_rooms_host_request"),
        sa.CheckConstraint("length(trim(name)) > 0", name="ck_study_rooms_name"),
        sa.CheckConstraint("length(trim(description)) > 0", name="ck_study_rooms_description"),
        sa.CheckConstraint("visibility IN ('public', 'private')", name="ck_study_rooms_visibility"),
        sa.CheckConstraint(
            "(timer_started_at IS NULL AND timer_ends_at IS NULL) OR "
            "(timer_started_at IS NOT NULL AND timer_ends_at IS NOT NULL AND timer_ends_at > timer_started_at)",
            name="ck_study_rooms_timer_window",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(sa.String(80))
    description: Mapped[str | None] = mapped_column(sa.String(500))
    visibility: Mapped[RoomVisibility] = mapped_column(sa.String(7), server_default="public")
    host_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id))
    request_key: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    is_open: Mapped[bool] = mapped_column(server_default=sa.true())
    board_revision: Mapped[int] = mapped_column(sa.BigInteger, server_default="0")
    timer_started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    timer_ends_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class StudyRoomMember(Base):
    __tablename__ = "study_room_members"

    room_id: Mapped[UUID] = mapped_column(sa.ForeignKey(StudyRoom.id, ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id, ondelete="CASCADE"), primary_key=True, index=True)


class BoardItem(Base):
    __tablename__ = "study_board_items"
    __table_args__ = (
        sa.UniqueConstraint("room_id", "revision", name="uq_study_board_revision"),
    )

    room_id: Mapped[UUID] = mapped_column(sa.ForeignKey(StudyRoom.id, ondelete="CASCADE"), primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    author_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id, ondelete="CASCADE"))
    revision: Mapped[int] = mapped_column(sa.BigInteger)
    content: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class StudyRoomJoinRequest(Base):
    __tablename__ = "study_room_join_requests"
    __table_args__ = (
        sa.CheckConstraint("status IN ('pending', 'approved', 'declined')", name="ck_study_room_join_request_status"),
        sa.Index(
            "ix_study_room_join_requests_pending", "room_id", "requested_at", "user_id",
            postgresql_where=sa.text("status = 'pending'"),
        ),
    )

    room_id: Mapped[UUID] = mapped_column(sa.ForeignKey(StudyRoom.id, ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id, ondelete="CASCADE"), primary_key=True, index=True)
    status: Mapped[JoinRequestStatus] = mapped_column(sa.String(8), server_default="pending")
    requested_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class StudyRoomInvitation(Base):
    __tablename__ = "study_room_invitations"
    __table_args__ = (
        sa.UniqueConstraint("room_id", "recipient_id", name="uq_study_room_invitations_room_recipient"),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'declined')", name="ck_study_room_invitation_status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    room_id: Mapped[UUID] = mapped_column(sa.ForeignKey(StudyRoom.id, ondelete="CASCADE"))
    recipient_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id, ondelete="CASCADE"), index=True)
    status: Mapped[InvitationStatus] = mapped_column(sa.String(8), server_default="pending")
    sent_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
