"""Store room descriptions and distinguish public rooms from private rooms."""

import sqlalchemy as sa
from alembic import op

revision = "0011_add_study_room_visibility"
down_revision = "0010_add_document_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("study_rooms", sa.Column("description", sa.String(500), nullable=True))
    op.add_column("study_rooms", sa.Column("visibility", sa.String(7), server_default="public", nullable=False))
    op.create_check_constraint("ck_study_rooms_description", "study_rooms", "length(trim(description)) > 0")
    op.create_check_constraint("ck_study_rooms_visibility", "study_rooms", "visibility IN ('public', 'private')")


def downgrade() -> None:
    op.execute("LOCK TABLE study_rooms IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM study_rooms WHERE visibility = 'private' OR description IS NOT NULL) THEN
                RAISE EXCEPTION 'Room visibility or description data exists. Keep this revision to preserve it.';
            END IF;
        END $$;
    """)
    op.drop_constraint("ck_study_rooms_visibility", "study_rooms", type_="check")
    op.drop_constraint("ck_study_rooms_description", "study_rooms", type_="check")
    op.drop_column("study_rooms", "visibility")
    op.drop_column("study_rooms", "description")
