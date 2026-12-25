"""Seven more days of trial (customer-experience spec, #720; ADR-012 amendment 17).

organizations.trial_extended_at: when an owner asked for them. atesta_app may write it, and still
not trial_ends_at: the end is computed from both. atesta_operator reads it, so that the team sees
the same end as the customer.

Revision ID: 0067
Revises: 0066
"""

import operator_v1
import sqlalchemy as sa
from alembic import op

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations", sa.Column("trial_extended_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("GRANT UPDATE (trial_extended_at) ON organizations TO atesta_app")
    op.execute(operator_v1.grant("organizations", "SELECT", "trial_extended_at"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
