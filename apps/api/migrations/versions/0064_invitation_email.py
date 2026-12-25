"""Invitations by email, and an invited person who sees theirs (customer-experience spec, #716).

The policy invited_person lets a signed-in person, outside any organization, read the open
invitations sent to their verified email (ADR-012 amendment 17). Both sides fold ASCII case only.

Revision ID: 0064
Revises: 0063
"""

import sqlalchemy as sa
from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "invitations",
        sa.Column("email_due", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("invitations", sa.Column("emailed_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "CREATE POLICY invited_person ON invitations FOR SELECT USING ("
        "app_setting_uuid('app.organization_id') IS NULL"
        " AND accepted_at IS NULL AND revoked_at IS NULL"
        ' AND lower(email COLLATE "C") = (SELECT lower(u.email COLLATE "C") FROM users u'
        " WHERE u.id = app_setting_uuid('app.user_id') AND u.email_verified))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY invited_person ON invitations")
    op.drop_column("invitations", "emailed_at")
    op.drop_column("invitations", "email_due")
