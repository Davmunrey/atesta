"""The "latest" indexes of assessments and assignments cover the counts (volume-performance spec).

An organization's assessments are spread over the whole table, one page each after years of use.
With the counted columns in the index, readiness and the portfolio read the index alone.

Revision ID: 0041
Revises: 0040
"""

from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

INDEXES = (
    ("requirement_assessments", "recorded_at", ["applicability", "implementation"]),
    ("requirement_assignments", "assigned_at", ["owner_user_id", "due_on"]),
)
KEY = ["organization_id", "framework_key", "requirement_code"]


def upgrade() -> None:
    for table, at, included in INDEXES:
        op.drop_index(f"ix_{table}_latest", table_name=table)
        op.create_index(f"ix_{table}_latest", table, [*KEY, at, "id"], postgresql_include=included)


def downgrade() -> None:
    for table, at, _ in INDEXES:
        op.drop_index(f"ix_{table}_latest", table_name=table)
        op.create_index(f"ix_{table}_latest", table, [*KEY, at])
