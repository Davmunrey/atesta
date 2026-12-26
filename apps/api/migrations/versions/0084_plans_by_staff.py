"""Plans by size of staff (billing-entitlements spec; ADR-009 amendment 4).

A plan already set moves to the new name in the same order, smallest first. The old names said
nothing about staff, so the Grulla team checks the size of each organization that had one.

Revision ID: 0084
Revises: 0083
"""

from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None

NAME = "ck_subscriptions_plan"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), "subscriptions", type_="check")
    op.execute(
        "UPDATE subscriptions SET plan = CASE plan WHEN 'starter' THEN 'under_20'"
        " WHEN 'pro' THEN 'from_20_to_49' ELSE 'from_50' END"
    )
    op.create_check_constraint(
        op.f(NAME), "subscriptions", "plan IN ('under_20', 'from_20_to_49', 'from_50')"
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
