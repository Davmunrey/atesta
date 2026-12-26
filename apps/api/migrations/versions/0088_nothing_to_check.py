"""A check that read its whole list and found it empty says so (scanner-connectors spec, #810).

Revision ID: 0088
Revises: 0087
"""

from alembic import op

revision = "0088"
down_revision = "0087"
branch_labels = None
depends_on = None

TABLE, NAME = "scan_check_results", "ck_scan_check_results_status"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), TABLE, type_="check")
    op.create_check_constraint(
        op.f(NAME),
        TABLE,
        "status IN ('pass', 'fail', 'manual', 'not_evaluated', 'nothing_to_check')",
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
