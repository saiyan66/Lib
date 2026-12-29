"""Persist the shared drawing and text board for each study room."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013_add_study_board"
down_revision = "0012_add_study_room_invitations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("study_rooms", sa.Column("board_revision", sa.BigInteger(), server_default="0", nullable=False))
    op.create_table(
        "study_board_items",
        sa.Column("room_id", sa.Uuid(), sa.ForeignKey("study_rooms.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("content", JSONB(), nullable=True),
        sa.UniqueConstraint("room_id", "revision", name="uq_study_board_revision"),
    )


def downgrade() -> None:
    op.drop_table("study_board_items")
    op.drop_column("study_rooms", "board_revision")
