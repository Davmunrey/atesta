"""users.sessions_ended_at: sign-out ends Microsoft and Google sessions on the server
(company-sign-in spec, issue 583).

Revision ID: 0044
Revises: 0043
"""

import sqlalchemy as sa
from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("sessions_ended_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("users", "sessions_ended_at")
