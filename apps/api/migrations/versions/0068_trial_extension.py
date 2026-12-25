"""Seven more days of trial (customer-experience spec, #720; ADR-012 amendment 17).

organizations.trial_extended_at: when an owner asked for them. atesta_app may write it, and still
not trial_ends_at: the end is computed from both. atesta_operator reads it, so that the team sees
the same end as the customer.

Revision ID: 0068
Revises: 0067
"""

import operator_v1
import organizations_v1
import sqlalchemy as sa
from alembic import op

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations", sa.Column("trial_extended_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(organizations_v1.app_update("trial_extended_at"))
    op.execute(operator_v1.grant("organizations", "SELECT", "trial_extended_at"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
