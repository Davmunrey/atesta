"""Situations of an incident with deadlines of their own (incident-situations spec).

incident_updates gains the kind 'situation', the ref of a situation that a framework pack names and
when it was known, once each per incident. Existing rows have neither, so the CHECKs hold for them.

Revision ID: 0077
Revises: 0076
"""

import sqlalchemy as sa
from alembic import op

revision = "0077"
down_revision = "0076"
branch_labels = None
depends_on = None

UPDATES = "incident_updates"


def upgrade() -> None:
    op.add_column(UPDATES, sa.Column("situation_ref", sa.Text(), nullable=True))
    op.add_column(UPDATES, sa.Column("known_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f(f"ck_{UPDATES}_kind"), UPDATES, type_="check")
    op.create_check_constraint(
        op.f(f"ck_{UPDATES}_kind"),
        UPDATES,
        "kind IN ('note', 'clock', 'closed', 'classified', 'rated', 'situation')",
    )
    op.create_check_constraint(
        op.f(f"ck_{UPDATES}_situation_for_situation"),
        UPDATES,
        "num_nonnulls(situation_ref, known_at) = CASE WHEN kind = 'situation' THEN 2 ELSE 0 END",
    )
    op.create_index(
        f"uq_{UPDATES}_situation",
        UPDATES,
        ["organization_id", "incident_id", "situation_ref"],
        unique=True,
        postgresql_where=sa.text("situation_ref IS NOT NULL"),
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
