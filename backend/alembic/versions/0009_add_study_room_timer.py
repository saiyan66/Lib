"""Store the shared timer window on the study room."""

import sqlalchemy as sa
from alembic import op

revision = "0009_add_study_room_timer"
down_revision = "0008_add_study_room_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("study_rooms", sa.Column("timer_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("study_rooms", sa.Column("timer_ends_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_study_rooms_timer_window",
        "study_rooms",
        "(timer_started_at IS NULL AND timer_ends_at IS NULL) OR "
        "(timer_started_at IS NOT NULL AND timer_ends_at IS NOT NULL AND timer_ends_at > timer_started_at)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_study_rooms_timer_window", "study_rooms", type_="check")
    op.drop_column("study_rooms", "timer_ends_at")
    op.drop_column("study_rooms", "timer_started_at")
