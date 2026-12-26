"""An organization can require Microsoft or Google sign-in (company-sign-in spec, issue 846).

organizations.company_sign_in_since: since when, or NULL while any way to sign in is accepted.
atesta_app may change it, like an owner's pause.

Revision ID: 0086
Revises: 0085
"""

import organizations_v2
import sqlalchemy as sa
from alembic import op

revision = "0086"
down_revision = "0085"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("company_sign_in_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(organizations_v2.app_update("company_sign_in_since"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
