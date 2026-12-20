"""Save each reader's position within a verified PDF version."""

import sqlalchemy as sa
from alembic import op

revision = "0006_add_reading_progress"
down_revision = "0005_add_document_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_versions", sa.Column("page_count", sa.Integer()))
    op.create_check_constraint("ck_document_versions_page_count", "document_versions", "page_count > 0")
    op.create_table(
        "reading_progress",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("document_versions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.CheckConstraint("page > 0", name="ck_reading_progress_page"),
    )
    op.create_index("ix_reading_progress_version_id", "reading_progress", ["version_id"])


def downgrade() -> None:
    op.drop_table("reading_progress")
    op.drop_constraint("ck_document_versions_page_count", "document_versions", type_="check")
    op.drop_column("document_versions", "page_count")
