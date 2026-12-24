"""Reviews of recorded amendments and their notice type (law-watch spec, #602).

law_change_reviews is an append-only tenant table with the standard RLS policy.

Revision ID: 0051
Revises: 0050
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

OPTIONAL = (
    "kind IN ('control_worsened', 'scan_problem', 'law_change', 'due_digest', 'weekly_summary',"
    " 'monthly_report')"
)
KINDS = (
    "kind IN ('connection_alert', 'evidence_malware', 'incident_clock', 'control_worsened',"
    " 'scan_problem', 'law_change', 'due_digest', 'weekly_summary', 'monthly_report',"
    " 'service_notice')"
)


def upgrade() -> None:
    op.create_table(
        "law_change_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("change_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "outcome = 'no_action' OR btrim(note) <> ''",
            name=op.f("ck_law_change_reviews_note_when_needed"),
        ),
        sa.CheckConstraint(
            "outcome IN ('no_action', 'action_needed')", name=op.f("ck_law_change_reviews_outcome")
        ),
        sa.CheckConstraint("length(note) <= 2000", name=op.f("ck_law_change_reviews_note_length")),
        sa.CheckConstraint(
            "(outcome = 'action_needed') = (action_id IS NOT NULL)",
            name=op.f("ck_law_change_reviews_action_when_needed"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            name=op.f("fk_law_change_reviews_organization_id_action_id_correct_4693"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_law_change_reviews_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_law_change_reviews")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_law_change_reviews_organization_id_id")
        ),
    )
    op.create_index(
        "ix_law_change_reviews_latest",
        "law_change_reviews",
        ["organization_id", "change_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_law_change_reviews_organization_id"),
        "law_change_reviews",
        ["organization_id"],
        unique=False,
    )
    for statement in rls_v1.tenant_rls("law_change_reviews"):
        op.execute(statement)
    op.execute(rls_v1.grant("law_change_reviews", "SELECT", "INSERT"))
    for table, name, condition in (
        ("notification_preferences", "kind_optional", OPTIONAL),
        ("notification_deliveries", "kind", KINDS),
    ):
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
