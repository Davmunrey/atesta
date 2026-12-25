"""People without an account: a list of employees, trainings in their name with guides, policies and
questions, and what they report (employee-training spec).

- training_campaigns: guides, policies, who it is for and its reminders; the link to material is
  now optional.
- training_people, training_recipients, training_attempts.
- employee_report_links, employee_reports, employee_report_decisions.
- training_acknowledgements: whether it came through the person's own link. Each email confirms once
  through each link, so what is typed in the shared one never stands in for the person's own.
- What an audit rehearsal asks about a training that some did not complete.
- The optional notice `employee_report`, in preferences and deliveries.

Attempts, reports and decisions are append-only for the application.

Revision ID: 0079
Revises: 0078
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None

APPEND_ONLY = ("training_attempts", "employee_reports", "employee_report_decisions")
UPDATED = ("training_people", "training_recipients", "employee_report_links")
OPTIONAL = (
    "kind IN ('control_worsened', 'scan_problem', 'work_assigned', 'auditor_question',"
    " 'employee_report', 'law_change', 'due_digest', 'weekly_summary', 'monthly_report')"
)
KINDS = (
    "kind IN ('connection_alert', 'evidence_malware', 'incident_clock', 'control_worsened',"
    " 'scan_problem', 'work_assigned', 'auditor_question', 'employee_report',"
    " 'law_change', 'due_digest', 'weekly_summary', 'monthly_report', 'service_notice')"
)
REHEARSAL = (
    "kind IN ('unanswered', 'gap_without_plan', 'no_evidence', 'only_words', 'old_evidence',"
    " 'review_says_no', 'review_expired', 'check_fails', 'accounts_to_remove', 'training_reach',"
    " 'training_missing',"
    " 'policy_unapproved', 'policy_review_due', 'supplier_unreviewed', 'supplier_review_due',"
    " 'supplier_not_acceptable', 'supplier_no_contract', 'supplier_document_expired',"
    " 'continuity_unapproved', 'continuity_untested', 'continuity_test_failed', 'risk_unaccepted',"
    " 'risk_review_due', 'incident_notice_late', 'audit_unanswered', 'one_person', 'expected')"
)
CONTENT = (
    "CASE WHEN jsonb_typeof(guides) = 'array' AND jsonb_typeof(policies) = 'array'"
    " THEN material_url IS NOT NULL OR jsonb_array_length(guides) > 0"
    " OR jsonb_array_length(policies) > 0 ELSE false END"
)


def _check(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    op.create_table(
        "employee_report_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(closed_at IS NULL) = (closed_by IS NULL)",
            name=op.f("ck_employee_report_links_closed_together"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_employee_report_links_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employee_report_links")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_employee_report_links_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_employee_report_links_organization_id"),
        "employee_report_links",
        ["organization_id"],
    )
    op.create_index(
        "uq_employee_report_links_open",
        "employee_report_links",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_table(
        "training_people",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("team", sa.Text(), server_default="", nullable=False),
        sa.Column("added_by", sa.Uuid(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(full_name)) BETWEEN 1 AND 200",
            name=op.f("ck_training_people_name_length"),
        ),
        sa.CheckConstraint(
            "length(email) BETWEEN 3 AND 320", name=op.f("ck_training_people_email_length")
        ),
        sa.CheckConstraint("length(team) <= 100", name=op.f("ck_training_people_team_length")),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_training_people_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_training_people")),
        sa.UniqueConstraint(
            "organization_id", "email", name=op.f("uq_training_people_organization_id_email")
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_training_people_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_training_people_organization_id"), "training_people", ["organization_id"]
    )
    op.create_table(
        "employee_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("what", sa.Text(), nullable=False),
        sa.Column("noticed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.Text(), server_default="", nullable=False),
        sa.Column("contact", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(what)) BETWEEN 1 AND 4000", name=op.f("ck_employee_reports_what_length")
        ),
        sa.CheckConstraint(
            "length(contact) <= 320", name=op.f("ck_employee_reports_contact_length")
        ),
        sa.CheckConstraint("length(name) <= 200", name=op.f("ck_employee_reports_name_length")),
        sa.ForeignKeyConstraint(
            ["organization_id", "link_id"],
            ["employee_report_links.organization_id", "employee_report_links.id"],
            name=op.f("fk_employee_reports_organization_id_link_id_employee_report_links"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_employee_reports_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employee_reports")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_employee_reports_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_employee_reports_organization_id"), "employee_reports", ["organization_id"]
    )
    op.create_table(
        "training_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("own_link", sa.Boolean(), nullable=False),
        sa.Column(
            "answered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "correct BETWEEN 0 AND total AND total > 0",
            name=op.f("ck_training_attempts_correct_of_total"),
        ),
        sa.CheckConstraint(
            "length(email) BETWEEN 3 AND 320", name=op.f("ck_training_attempts_email_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "campaign_id"],
            ["training_campaigns.organization_id", "training_campaigns.id"],
            name=op.f("fk_training_attempts_organization_id_campaign_id_training_campaigns"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_training_attempts_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_training_attempts")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_training_attempts_organization_id_id")
        ),
    )
    op.create_index(
        "ix_training_attempts_email",
        "training_attempts",
        ["organization_id", "campaign_id", "email"],
    )
    op.create_index(
        op.f("ix_training_attempts_organization_id"), "training_attempts", ["organization_id"]
    )
    op.create_table(
        "training_recipients",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("mails", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("mailed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(mails = 0) = (mailed_at IS NULL)", name=op.f("ck_training_recipients_mailed_together")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "campaign_id"],
            ["training_campaigns.organization_id", "training_campaigns.id"],
            name=op.f("fk_training_recipients_organization_id_campaign_id_training_campaigns"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "person_id"],
            ["training_people.organization_id", "training_people.id"],
            name=op.f("fk_training_recipients_organization_id_person_id_training_people"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_training_recipients_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_training_recipients")),
        sa.UniqueConstraint(
            "organization_id",
            "campaign_id",
            "person_id",
            name=op.f("uq_training_recipients_organization_id_campaign_id_person_id"),
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_training_recipients_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_training_recipients_organization_id"), "training_recipients", ["organization_id"]
    )
    op.create_table(
        "employee_report_decisions",
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=False),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(incident_id IS NULL) = (length(note) > 0)",
            name=op.f("ck_employee_report_decisions_incident_or_note"),
        ),
        sa.CheckConstraint(
            "length(note) <= 1000", name=op.f("ck_employee_report_decisions_note_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"],
            name=op.f("fk_employee_report_decisions_organization_id_incident_id_incidents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "report_id"],
            ["employee_reports.organization_id", "employee_reports.id"],
            name=op.f("fk_employee_report_decisions_organization_id_report_id_employee_reports"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_employee_report_decisions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "organization_id", "report_id", name=op.f("pk_employee_report_decisions")
        ),
    )
    op.create_index(
        op.f("ix_employee_report_decisions_organization_id"),
        "employee_report_decisions",
        ["organization_id"],
    )
    op.add_column(
        "training_campaigns",
        sa.Column(
            "guides", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
    )
    op.add_column(
        "training_campaigns",
        sa.Column(
            "policies", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
    )
    op.add_column(
        "training_campaigns",
        sa.Column("addressed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "training_campaigns",
        sa.Column(
            "teams", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
    )
    op.add_column(
        "training_campaigns", sa.Column("remind", sa.Text(), server_default="never", nullable=False)
    )
    op.alter_column("training_campaigns", "material_url", existing_type=sa.TEXT(), nullable=True)
    for name, condition in (
        ("has_content", CONTENT),
        ("teams_array", "jsonb_typeof(teams) = 'array'"),
        ("remind", "remind IN ('never', 'weekly', 'monthly')"),
    ):
        op.create_check_constraint(
            op.f(f"ck_training_campaigns_{name}"), "training_campaigns", condition
        )
    op.add_column(
        "training_acknowledgements",
        sa.Column("own_link", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.drop_constraint(
        op.f("uq_training_acknowledgements_organization_id_campaign_id_email"),
        "training_acknowledgements",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_training_acknowledgements_once",
        "training_acknowledgements",
        ["organization_id", "campaign_id", "email", "own_link"],
    )
    for table in (*APPEND_ONLY, *UPDATED):
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    for table in APPEND_ONLY:
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))
    for table in UPDATED:
        op.execute(rls_v1.grant(table, "SELECT", "INSERT", "UPDATE"))
    _check("notification_preferences", "kind_optional", OPTIONAL)
    _check("notification_deliveries", "kind", KINDS)
    _check("audit_rehearsal_questions", "kind", REHEARSAL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
