"""A person deletes their account (account-deletion spec, #778; ADR-012 amendment 19).

users.deletion_requested_at: asked for by the person, or set when the erasure of an organization
leaves them with none. The erasure command deletes the account and the row. atesta_app may already
update a person's own row, and atesta_operator reads nothing of users.

Revision ID: 0075
Revises: 0074
"""

import sqlalchemy as sa
from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
