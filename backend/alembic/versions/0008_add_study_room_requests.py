"""Add room availability and host-reviewed join requests."""

import sqlalchemy as sa
from alembic import op

revision = "0008_add_study_room_requests"
down_revision = "0007_add_study_rooms"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("study_rooms", sa.Column("is_open", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.create_table(
        "study_room_join_requests",
        sa.Column("room_id", sa.Uuid(), sa.ForeignKey("study_rooms.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("status", sa.String(8), server_default="pending", nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'approved', 'declined')", name="ck_study_room_join_request_status"),
    )
    op.create_index("ix_study_room_join_requests_user_id", "study_room_join_requests", ["user_id"])
    op.create_index(
        "ix_study_room_join_requests_pending", "study_room_join_requests", ["room_id", "requested_at", "user_id"],
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_table("study_room_join_requests")
    op.drop_column("study_rooms", "is_open")
