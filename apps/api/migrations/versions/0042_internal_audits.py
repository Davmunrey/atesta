"""Internal audits: programme, findings and conclusion (internal-audits spec, #597).

Tenant tables with the standard RLS policy. internal_audit_findings is updated once, to withdraw
a finding or to name its corrective action; the others are append-only.

Revision ID: 0042
Revises: 0041
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

APPEND_ONLY = ("internal_audits", "internal_audit_versions", "internal_audit_reports")

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "internal_audits",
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
            name=op.f("fk_internal_audits_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_internal_audits")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_internal_audits_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_internal_audits_organization_id"),
        "internal_audits",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "internal_audit_findings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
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
            "kind IN ('major', 'minor', 'observation')",
            name=op.f("ck_internal_audit_findings_kind"),
        ),
        sa.CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)",
            name=op.f("ck_internal_audit_findings_withdrawn_together"),
        ),
        sa.CheckConstraint(
            "length(btrim(detail)) BETWEEN 1 AND 2000",
            name=op.f("ck_internal_audit_findings_detail_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200",
            name=op.f("ck_internal_audit_findings_title_length"),
        ),
        sa.CheckConstraint(
            "withdrawn_at IS NULL OR action_id IS NULL",
            name=op.f("ck_internal_audit_findings_withdrawn_or_actioned"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            name=op.f("fk_internal_audit_findings_organization_id_action_id_co_0c33"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "audit_id"],
            ["internal_audits.organization_id", "internal_audits.id"],
            name=op.f("fk_internal_audit_findings_organization_id_audit_id_int_9046"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_internal_audit_findings_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_internal_audit_findings")),
        sa.UniqueConstraint(
            "organization_id",
            "action_id",
            name=op.f("uq_internal_audit_findings_organization_id_action_id"),
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_internal_audit_findings_organization_id_id")
        ),
    )
    op.create_index(
        "ix_internal_audit_findings_audit",
        "internal_audit_findings",
        ["organization_id", "audit_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_internal_audit_findings_organization_id"),
        "internal_audit_findings",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "internal_audit_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("finished_on", sa.Date(), nullable=False),
        sa.Column("auditor", sa.Text(), nullable=False),
        sa.Column("independence", sa.Text(), nullable=False),
        sa.Column("conclusion", sa.Text(), nullable=False),
        sa.Column("report_url", sa.Text(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "report_url IS NULL"
            " OR (left(report_url, 8) = 'https://' AND length(report_url) <= 2000)",
            name=op.f("ck_internal_audit_reports_report_https"),
        ),
        sa.CheckConstraint(
            "length(btrim(auditor)) BETWEEN 1 AND 200",
            name=op.f("ck_internal_audit_reports_auditor_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(conclusion)) BETWEEN 1 AND 3000",
            name=op.f("ck_internal_audit_reports_conclusion_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(independence)) BETWEEN 1 AND 1000",
            name=op.f("ck_internal_audit_reports_independence_length"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "audit_id"],
            ["internal_audits.organization_id", "internal_audits.id"],
            name=op.f("fk_internal_audit_reports_organization_id_audit_id_inte_37d3"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_internal_audit_reports_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_internal_audit_reports")),
        sa.UniqueConstraint(
            "organization_id",
            "audit_id",
            name=op.f("uq_internal_audit_reports_organization_id_audit_id"),
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_internal_audit_reports_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_internal_audit_reports_organization_id"),
        "internal_audit_reports",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "internal_audit_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("criteria", sa.Text(), nullable=False),
        sa.Column(
            "frameworks",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("auditor", sa.Text(), server_default="", nullable=False),
        sa.Column("planned_on", sa.Date(), nullable=False),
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
            "length(auditor) <= 200", name=op.f("ck_internal_audit_versions_auditor_length")
        ),
        sa.CheckConstraint(
            "length(btrim(criteria)) BETWEEN 1 AND 2000",
            name=op.f("ck_internal_audit_versions_criteria_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(scope)) BETWEEN 1 AND 2000",
            name=op.f("ck_internal_audit_versions_scope_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200",
            name=op.f("ck_internal_audit_versions_title_length"),
        ),
        sa.CheckConstraint(
            "length(cancelled_reason) <= 1000",
            name=op.f("ck_internal_audit_versions_cancelled_reason_length"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "audit_id"],
            ["internal_audits.organization_id", "internal_audits.id"],
            name=op.f("fk_internal_audit_versions_organization_id_audit_id_int_7f23"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_internal_audit_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_internal_audit_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_internal_audit_versions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_internal_audit_versions_latest",
        "internal_audit_versions",
        ["organization_id", "audit_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_internal_audit_versions_organization_id"),
        "internal_audit_versions",
        ["organization_id"],
        unique=False,
    )
    for table in (*APPEND_ONLY, "internal_audit_findings"):
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    for table in APPEND_ONLY:
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))
    op.execute(rls_v1.grant("internal_audit_findings", "SELECT", "INSERT", "UPDATE"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
