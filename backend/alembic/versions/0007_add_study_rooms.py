"""Persist study rooms and memberships."""

import sqlalchemy as sa
from alembic import op

revision = "0007_add_study_rooms"
down_revision = "0006_add_reading_progress"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "study_rooms",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("host_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_key", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("host_id", "request_key", name="uq_study_rooms_host_request"),
        sa.CheckConstraint("length(trim(name)) > 0", name="ck_study_rooms_name"),
    )
    op.create_table(
        "study_room_members",
        sa.Column("room_id", sa.Uuid(), sa.ForeignKey("study_rooms.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_study_room_members_user_id", "study_room_members", ["user_id"])


def downgrade() -> None:
    op.drop_table("study_room_members")
    op.drop_table("study_rooms")
