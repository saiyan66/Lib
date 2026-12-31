"""Order saved reading positions by the reader's latest activity."""

import sqlalchemy as sa
from alembic import op

revision = "0014_add_reading_recency"
down_revision = "0013_add_study_board"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Older positions have no recorded timestamp. Keep their pages and sort them last.
    op.add_column("reading_progress", sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "ix_reading_progress_recent",
        "reading_progress",
        ["user_id", sa.text("last_read_at DESC NULLS LAST"), "version_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_reading_progress_recent", table_name="reading_progress")
    op.drop_column("reading_progress", "last_read_at")
