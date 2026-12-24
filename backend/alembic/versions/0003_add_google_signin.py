"""Add Google account identities and one-use sign-in challenges."""

import sqlalchemy as sa
from alembic import op

revision = "0003_add_google_signin"
down_revision = "0002_create_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("google_subject", sa.String(255), nullable=True))
    op.create_unique_constraint("uq_users_google_subject", "users", ["google_subject"])
    op.create_check_constraint(
        "ck_users_credential", "users", "password_hash IS NOT NULL OR google_subject IS NOT NULL"
    )
    op.alter_column("users", "password_hash", existing_type=sa.Text(), nullable=True)
    op.create_table(
        "google_signin_challenges",
        sa.Column("nonce", sa.String(43), primary_key=True),
        sa.Column("browser_binding_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_google_signin_challenges_expires_at", "google_signin_challenges", ["expires_at"])


def downgrade() -> None:
    # Stop before dropping account data if any user relies on Google sign-in alone.
    op.alter_column("users", "password_hash", existing_type=sa.Text(), nullable=False)
    op.drop_constraint("ck_users_credential", "users", type_="check")
    op.drop_constraint("uq_users_google_subject", "users", type_="unique")
    op.drop_column("users", "google_subject")
    op.drop_table("google_signin_challenges")
