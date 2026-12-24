"""Track private PDF versions and recoverable uploads."""

import sqlalchemy as sa
from alembic import op

revision = "0005_add_document_versions"
down_revision = "0004_add_account_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("uploaded_by_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_key", sa.Uuid(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("stored_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("document_id", "version_number", name="uq_document_versions_number"),
        sa.UniqueConstraint("uploaded_by_id", "request_key", name="uq_document_versions_request"),
        sa.UniqueConstraint("storage_key", name="uq_document_versions_storage_key"),
        sa.CheckConstraint("version_number > 0", name="ck_document_versions_number"),
        sa.CheckConstraint("size_bytes > 0", name="ck_document_versions_size"),
    )


def downgrade() -> None:
    # Retain the database references needed to reconcile files already reserved or stored.
    op.execute("LOCK TABLE document_versions IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM document_versions) THEN
                RAISE EXCEPTION 'Document version rows exist. Keep this revision to preserve file references.';
            END IF;
        END $$;
    """)
    op.drop_table("document_versions")
