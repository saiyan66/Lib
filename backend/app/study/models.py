from datetime import datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import User
from app.database import Base


class StudyRoom(Base):
    __tablename__ = "study_rooms"
    __table_args__ = (
        sa.UniqueConstraint("host_id", "request_key", name="uq_study_rooms_host_request"),
        sa.CheckConstraint("length(trim(name)) > 0", name="ck_study_rooms_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(sa.String(80))
    host_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id))
    request_key: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class StudyRoomMember(Base):
    __tablename__ = "study_room_members"

    room_id: Mapped[UUID] = mapped_column(sa.ForeignKey(StudyRoom.id, ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey(User.id, ondelete="CASCADE"), primary_key=True, index=True)
