"""Create document metadata for the published catalogue."""

import sqlalchemy as sa
from alembic import op

revision = "0002_create_documents"
down_revision = "0001_create_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(5), nullable=False),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint("kind IN ('note', 'ebook')", name="ck_documents_kind"),
    )
    op.create_index(
        "ix_documents_published_title_id",
        "documents",
        ["title", "id"],
        postgresql_where=sa.text("is_published"),
    )


def downgrade() -> None:
    op.drop_table("documents")
