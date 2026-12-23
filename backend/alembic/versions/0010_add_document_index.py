"""Queue published PDF versions and store their extracted page text."""

import sqlalchemy as sa
from alembic import op

revision = "0010_add_document_index"
down_revision = "0009_add_study_room_timer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_index_jobs",
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("document_versions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_error", sa.String(32)),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'ready', 'no_text', 'failed')",
            name="ck_document_index_jobs_status",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_document_index_jobs_attempts"),
    )
    op.create_index(
        "ix_document_index_jobs_available", "document_index_jobs", ["available_at", "version_id"],
        postgresql_where=sa.text("status IN ('pending', 'processing')"),
    )
    op.create_table(
        "document_page_text",
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("document_index_jobs.version_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("page_number", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.CheckConstraint("page_number > 0", name="ck_document_page_text_page_number"),
    )
    op.execute("""
        INSERT INTO document_index_jobs (version_id)
        SELECT DISTINCT ON (versions.document_id) versions.id
        FROM document_versions AS versions
        JOIN documents ON documents.id = versions.document_id
        WHERE documents.is_published AND versions.stored_at IS NOT NULL
        ORDER BY versions.document_id, versions.version_number DESC
    """)


def downgrade() -> None:
    op.drop_table("document_page_text")
    op.drop_table("document_index_jobs")
