"""Maturity level of a measure, and class and impact of an incident (status-report-exchange spec,
issues 541 and 542).

- requirement_assessments.maturity: a level of the pack's scale, only on a measure that applies.
- incident_updates gains the kind 'rated' with framework_key, incident_class and impact, all three
  or none.

Both tables stay append-only: their grants and policies cover the new columns.

Revision ID: 0037
Revises: 0036
"""

import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("requirement_assessments", sa.Column("maturity", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_requirement_assessments_maturity"),
        "requirement_assessments",
        "maturity IS NULL OR (applicability = 'applies' AND maturity ~ '^[A-Z0-9]{1,10}$')",
    )
    for column in ("framework_key", "incident_class", "impact"):
        op.add_column("incident_updates", sa.Column(column, sa.Text(), nullable=True))
    op.drop_constraint(op.f("ck_incident_updates_kind"), "incident_updates")
    op.create_check_constraint(
        op.f("ck_incident_updates_kind"),
        "incident_updates",
        "kind IN ('note', 'clock', 'closed', 'classified', 'rated')",
    )
    op.create_check_constraint(
        op.f("ck_incident_updates_rating_for_rated"),
        "incident_updates",
        "num_nonnulls(framework_key, incident_class, impact)"
        " = CASE WHEN kind = 'rated' THEN 3 ELSE 0 END",
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
