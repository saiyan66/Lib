from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

AccountRole = Literal["member", "admin"]


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("google_subject", name="uq_users_google_subject"),
        sa.CheckConstraint("password_hash IS NOT NULL OR google_subject IS NOT NULL", name="ck_users_credential"),
        sa.CheckConstraint("role IN ('member', 'admin')", name="ck_users_role"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(sa.String(320))
    password_hash: Mapped[str | None] = mapped_column(sa.Text)
    google_subject: Mapped[str | None] = mapped_column(sa.String(255))
    is_active: Mapped[bool] = mapped_column(server_default=sa.true())
    role: Mapped[AccountRole] = mapped_column(sa.String(6), server_default="member")


class GoogleSignInChallenge(Base):
    __tablename__ = "google_signin_challenges"

    nonce: Mapped[str] = mapped_column(sa.String(43), primary_key=True)
    browser_binding_hash: Mapped[str] = mapped_column(sa.String(64))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), index=True)
