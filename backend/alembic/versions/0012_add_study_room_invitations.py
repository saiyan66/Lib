"""Store private study-room invitations for recipients' inboxes."""

import sqlalchemy as sa
from alembic import op

revision = "0012_add_study_room_invitations"
down_revision = "0011_add_study_room_visibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "study_room_invitations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("room_id", sa.Uuid(), sa.ForeignKey("study_rooms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(8), server_default="pending", nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("room_id", "recipient_id", name="uq_study_room_invitations_room_recipient"),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'declined')", name="ck_study_room_invitation_status"),
    )
    op.create_index("ix_study_room_invitations_recipient_id", "study_room_invitations", ["recipient_id"])


def downgrade() -> None:
    op.drop_table("study_room_invitations")
