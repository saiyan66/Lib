"""Give every account a member or admin role."""

import sqlalchemy as sa
from alembic import op

revision = "0004_add_account_roles"
down_revision = "0003_add_google_signin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("role", sa.String(6), server_default="member", nullable=False))
    op.create_check_constraint("ck_users_role", "users", "role IN ('member', 'admin')")


def downgrade() -> None:
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_column("users", "role")
