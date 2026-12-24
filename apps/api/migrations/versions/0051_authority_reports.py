"""Reports for an authority (incident-reports spec, #571).

Two append-only tenant tables with the standard RLS policy: the reports and their versions.

Revision ID: 0051
Revises: 0050
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "authority_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("framework_key", sa.Text(), nullable=False),
        sa.Column("report_code", sa.Text(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"],
            name=op.f("fk_authority_reports_organization_id_incident_id_incidents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_authority_reports_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_authority_reports")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_authority_reports_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_authority_reports_organization_id"),
        "authority_reports",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "uq_authority_reports_incident",
        "authority_reports",
        ["organization_id", "incident_id", "framework_key", "report_code"],
        unique=True,
        postgresql_where=sa.text("incident_id IS NOT NULL"),
    )
    op.create_table(
        "authority_report_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(answers) = 'object'",
            name=op.f("ck_authority_report_versions_answers_object"),
        ),
        sa.CheckConstraint("number > 0", name=op.f("ck_authority_report_versions_number_positive")),
        sa.ForeignKeyConstraint(
            ["organization_id", "report_id"],
            ["authority_reports.organization_id", "authority_reports.id"],
            name=op.f("fk_authority_report_versions_organization_id_report_id_authority_reports"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_authority_report_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_authority_report_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_authority_report_versions_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id",
            "report_id",
            "number",
            name=op.f("uq_authority_report_versions_organization_id_report_id_number"),
        ),
    )
    op.create_index(
        op.f("ix_authority_report_versions_organization_id"),
        "authority_report_versions",
        ["organization_id"],
        unique=False,
    )
    for table in ("authority_reports", "authority_report_versions"):
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
