"""The frameworks there were when an organization chose which to follow (home-goals spec, #840).

What was recorded before keeps meaning what it meant: a framework with no row is followed until
the next choice, which keeps the list.

Revision ID: 0087
Revises: 0086
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0087"
down_revision = "0086"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "framework_goals", sa.Column("offered", postgresql.ARRAY(sa.Text()), nullable=True)
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
