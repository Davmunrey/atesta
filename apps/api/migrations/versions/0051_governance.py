"""Governance: objectives, committees, meetings and management reviews (#604 to #606), and the
monthly report email (#607).

Tenant tables with the standard RLS policy. meeting_decisions is updated once, to withdraw a
decision or to name its corrective action; the others are append-only.

Revision ID: 0051
Revises: 0050
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

APPEND_ONLY = (
    "objectives",
    "objective_versions",
    "objective_measurements",
    "committees",
    "committee_versions",
    "meetings",
    "meeting_versions",
    "meeting_approvals",
)
OPTIONAL_KINDS = (
    "kind IN ('control_worsened', 'scan_problem', 'due_digest', 'weekly_summary', 'monthly_report')"
)
KINDS = (
    "kind IN ('connection_alert', 'evidence_malware', 'incident_clock', 'control_worsened',"
    " 'scan_problem', 'due_digest', 'weekly_summary', 'monthly_report', 'service_notice')"
)

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "committees",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_committees_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_committees")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_committees_organization_id_id")),
    )
    op.create_index(
        op.f("ix_committees_organization_id"), "committees", ["organization_id"], unique=False
    )
    op.create_table(
        "meetings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('meeting', 'management_review')", name=op.f("ck_meetings_kind")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_meetings_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meetings")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_meetings_organization_id_id")),
    )
    op.create_index(
        op.f("ix_meetings_organization_id"), "meetings", ["organization_id"], unique=False
    )
    op.create_table(
        "objectives",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_objectives_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_objectives")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_objectives_organization_id_id")),
    )
    op.create_index(
        op.f("ix_objectives_organization_id"), "objectives", ["organization_id"], unique=False
    )
    op.create_table(
        "committee_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("committee_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), server_default="", nullable=False),
        sa.Column("members", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(members)) BETWEEN 1 AND 4000",
            name=op.f("ck_committee_versions_members_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 200", name=op.f("ck_committee_versions_name_length")
        ),
        sa.CheckConstraint(
            "length(purpose) <= 2000", name=op.f("ck_committee_versions_purpose_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "committee_id"],
            ["committees.organization_id", "committees.id"],
            name=op.f("fk_committee_versions_organization_id_committee_id_committees"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_committee_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_committee_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_committee_versions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_committee_versions_latest",
        "committee_versions",
        ["organization_id", "committee_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_committee_versions_organization_id"),
        "committee_versions",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "meeting_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("approver_name", sa.Text(), nullable=False),
        sa.Column("approved_on", sa.Date(), nullable=False),
        sa.Column(
            "figures", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(approver_name)) BETWEEN 1 AND 200",
            name=op.f("ck_meeting_approvals_approver_length"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "meeting_id"],
            ["meetings.organization_id", "meetings.id"],
            name=op.f("fk_meeting_approvals_organization_id_meeting_id_meetings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_meeting_approvals_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_approvals")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_meeting_approvals_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id",
            "meeting_id",
            name=op.f("uq_meeting_approvals_organization_id_meeting_id"),
        ),
    )
    op.create_index(
        op.f("ix_meeting_approvals_organization_id"),
        "meeting_approvals",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "meeting_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_by", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)",
            name=op.f("ck_meeting_decisions_withdrawn_together"),
        ),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200", name=op.f("ck_meeting_decisions_title_length")
        ),
        sa.CheckConstraint(
            "length(detail) <= 2000", name=op.f("ck_meeting_decisions_detail_length")
        ),
        sa.CheckConstraint(
            "withdrawn_at IS NULL OR action_id IS NULL",
            name=op.f("ck_meeting_decisions_withdrawn_or_actioned"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            name=op.f("fk_meeting_decisions_organization_id_action_id_corrective_actions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "meeting_id"],
            ["meetings.organization_id", "meetings.id"],
            name=op.f("fk_meeting_decisions_organization_id_meeting_id_meetings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_meeting_decisions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_decisions")),
        sa.UniqueConstraint(
            "organization_id",
            "action_id",
            name=op.f("uq_meeting_decisions_organization_id_action_id"),
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_meeting_decisions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_meeting_decisions_meeting",
        "meeting_decisions",
        ["organization_id", "meeting_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_meeting_decisions_organization_id"),
        "meeting_decisions",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "meeting_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("committee_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("held_on", sa.Date(), nullable=False),
        sa.Column("attendees", sa.Text(), server_default="", nullable=False),
        sa.Column("agenda", sa.Text(), server_default="", nullable=False),
        sa.Column("minutes", sa.Text(), server_default="", nullable=False),
        sa.Column("context_changes", sa.Text(), server_default="", nullable=False),
        sa.Column("feedback", sa.Text(), server_default="", nullable=False),
        sa.Column("improvements", sa.Text(), server_default="", nullable=False),
        sa.Column("cancelled_reason", sa.Text(), server_default="", nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(agenda) <= 5000", name=op.f("ck_meeting_versions_agenda_length")
        ),
        sa.CheckConstraint(
            "length(attendees) <= 4000", name=op.f("ck_meeting_versions_attendees_length")
        ),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200", name=op.f("ck_meeting_versions_title_length")
        ),
        sa.CheckConstraint(
            "length(cancelled_reason) <= 1000",
            name=op.f("ck_meeting_versions_cancelled_reason_length"),
        ),
        sa.CheckConstraint(
            "length(context_changes) <= 5000",
            name=op.f("ck_meeting_versions_context_changes_length"),
        ),
        sa.CheckConstraint(
            "length(feedback) <= 5000", name=op.f("ck_meeting_versions_feedback_length")
        ),
        sa.CheckConstraint(
            "length(improvements) <= 5000", name=op.f("ck_meeting_versions_improvements_length")
        ),
        sa.CheckConstraint(
            "length(minutes) <= 20000", name=op.f("ck_meeting_versions_minutes_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "committee_id"],
            ["committees.organization_id", "committees.id"],
            name=op.f("fk_meeting_versions_organization_id_committee_id_committees"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "meeting_id"],
            ["meetings.organization_id", "meetings.id"],
            name=op.f("fk_meeting_versions_organization_id_meeting_id_meetings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_meeting_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_meeting_versions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_meeting_versions_latest",
        "meeting_versions",
        ["organization_id", "meeting_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_meeting_versions_organization_id"),
        "meeting_versions",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "objective_measurements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("objective_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("measured_on", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(note) <= 1000", name=op.f("ck_objective_measurements_note_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "objective_id"],
            ["objectives.organization_id", "objectives.id"],
            name=op.f("fk_objective_measurements_organization_id_objective_id_objectives"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_objective_measurements_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_objective_measurements")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_objective_measurements_organization_id_id")
        ),
    )
    op.create_index(
        "ix_objective_measurements_latest",
        "objective_measurements",
        ["organization_id", "objective_id", "measured_on"],
        unique=False,
    )
    op.create_index(
        op.f("ix_objective_measurements_organization_id"),
        "objective_measurements",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "objective_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("objective_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("indicator", sa.Text(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("framework_key", sa.Text(), nullable=True),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("target", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("check_months", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("outcome_note", sa.Text(), server_default="", nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(source = 'manual') = (framework_key IS NULL)",
            name=op.f("ck_objective_versions_framework_if_read"),
        ),
        sa.CheckConstraint(
            "check_months IS NULL OR (source = 'manual' AND check_months BETWEEN 1 AND 12)",
            name=op.f("ck_objective_versions_check_months"),
        ),
        sa.CheckConstraint(
            "direction IN ('at_least', 'at_most')", name=op.f("ck_objective_versions_direction")
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('achieved', 'not_achieved', 'dropped')",
            name=op.f("ck_objective_versions_outcome"),
        ),
        sa.CheckConstraint(
            "source IN ('manual', 'implemented', 'assessed')",
            name=op.f("ck_objective_versions_source"),
        ),
        sa.CheckConstraint(
            "length(btrim(indicator)) BETWEEN 1 AND 300",
            name=op.f("ck_objective_versions_indicator_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200",
            name=op.f("ck_objective_versions_title_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(unit)) BETWEEN 1 AND 30", name=op.f("ck_objective_versions_unit_length")
        ),
        sa.CheckConstraint(
            "length(outcome_note) <= 1000", name=op.f("ck_objective_versions_outcome_note_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "objective_id"],
            ["objectives.organization_id", "objectives.id"],
            name=op.f("fk_objective_versions_organization_id_objective_id_objectives"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_objective_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_objective_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_objective_versions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_objective_versions_latest",
        "objective_versions",
        ["organization_id", "objective_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_objective_versions_organization_id"),
        "objective_versions",
        ["organization_id"],
        unique=False,
    )
    for table in (*APPEND_ONLY, "meeting_decisions"):
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    for table in APPEND_ONLY:
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))
    op.execute(rls_v1.grant("meeting_decisions", "SELECT", "INSERT", "UPDATE"))
    for table, name, kinds in (
        ("notification_preferences", "ck_notification_preferences_kind_optional", OPTIONAL_KINDS),
        ("notification_deliveries", "ck_notification_deliveries_kind", KINDS),
    ):
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, kinds)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
