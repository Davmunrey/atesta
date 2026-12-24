"""Business continuity: impact analysis, plan, approvals and tests (business-continuity spec, #600).

Tenant tables with the standard RLS policy, append-only for the application.

Revision ID: 0045
Revises: 0044
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

TABLES = (
    "continuity_services",
    "continuity_service_versions",
    "continuity_approvals",
    "continuity_tests",
)


revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "continuity_services",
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
            name=op.f("fk_continuity_services_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_continuity_services")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_continuity_services_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_continuity_services_organization_id"),
        "continuity_services",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "continuity_service_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("impact_4h", sa.Text(), nullable=False),
        sa.Column("impact_1d", sa.Text(), nullable=False),
        sa.Column("impact_3d", sa.Text(), nullable=False),
        sa.Column("impact_1w", sa.Text(), nullable=False),
        sa.Column("tolerated_minutes", sa.Integer(), nullable=False),
        sa.Column("rto_minutes", sa.Integer(), nullable=False),
        sa.Column("rpo_minutes", sa.Integer(), nullable=False),
        sa.Column("depends_on", sa.Text(), server_default="", nullable=False),
        sa.Column("leader", sa.Text(), nullable=False),
        sa.Column("plan", sa.Text(), nullable=False),
        sa.Column("plan_url", sa.Text(), nullable=True),
        sa.Column("review_months", sa.Integer(), nullable=False),
        sa.Column("test_months", sa.Integer(), nullable=False),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "impact_1d IN ('none', 'low', 'moderate', 'severe')",
            name=op.f("ck_continuity_service_versions_impact_1d"),
        ),
        sa.CheckConstraint(
            "impact_1w IN ('none', 'low', 'moderate', 'severe')",
            name=op.f("ck_continuity_service_versions_impact_1w"),
        ),
        sa.CheckConstraint(
            "impact_3d IN ('none', 'low', 'moderate', 'severe')",
            name=op.f("ck_continuity_service_versions_impact_3d"),
        ),
        sa.CheckConstraint(
            "impact_4h IN ('none', 'low', 'moderate', 'severe')",
            name=op.f("ck_continuity_service_versions_impact_4h"),
        ),
        sa.CheckConstraint(
            "plan_url IS NULL OR (left(plan_url, 8) = 'https://' AND length(plan_url) <= 2000)",
            name=op.f("ck_continuity_service_versions_plan_https"),
        ),
        sa.CheckConstraint(
            "length(btrim(leader)) BETWEEN 1 AND 200",
            name=op.f("ck_continuity_service_versions_leader_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 200",
            name=op.f("ck_continuity_service_versions_name_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(plan)) BETWEEN 1 AND 4000",
            name=op.f("ck_continuity_service_versions_plan_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(purpose)) BETWEEN 1 AND 1000",
            name=op.f("ck_continuity_service_versions_purpose_length"),
        ),
        sa.CheckConstraint(
            "length(depends_on) <= 2000",
            name=op.f("ck_continuity_service_versions_depends_on_length"),
        ),
        sa.CheckConstraint(
            "review_months BETWEEN 1 AND 36",
            name=op.f("ck_continuity_service_versions_review_months"),
        ),
        sa.CheckConstraint(
            "rpo_minutes BETWEEN 0 AND 527040", name=op.f("ck_continuity_service_versions_rpo")
        ),
        sa.CheckConstraint(
            "rto_minutes BETWEEN 0 AND tolerated_minutes",
            name=op.f("ck_continuity_service_versions_rto"),
        ),
        sa.CheckConstraint(
            "test_months BETWEEN 1 AND 36", name=op.f("ck_continuity_service_versions_test_months")
        ),
        sa.CheckConstraint(
            "tolerated_minutes BETWEEN 0 AND 527040",
            name=op.f("ck_continuity_service_versions_tolerated"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "service_id"],
            ["continuity_services.organization_id", "continuity_services.id"],
            name=op.f("fk_continuity_service_versions_organization_id_service__cf91"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_continuity_service_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_continuity_service_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_continuity_service_versions_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id",
            "service_id",
            "id",
            name=op.f("uq_continuity_service_versions_organization_id_service_id_id"),
        ),
    )
    op.create_index(
        "ix_continuity_service_versions_latest",
        "continuity_service_versions",
        ["organization_id", "service_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_continuity_service_versions_organization_id"),
        "continuity_service_versions",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "continuity_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("approver_name", sa.Text(), nullable=False),
        sa.Column("approved_on", sa.Date(), nullable=False),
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
            name=op.f("ck_continuity_approvals_approver_length"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "service_id", "version_id"],
            [
                "continuity_service_versions.organization_id",
                "continuity_service_versions.service_id",
                "continuity_service_versions.id",
            ],
            name=op.f("fk_continuity_approvals_organization_id_service_id_vers_df81"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_continuity_approvals_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_continuity_approvals")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_continuity_approvals_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_continuity_approvals_organization_id"),
        "continuity_approvals",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_continuity_approvals_service",
        "continuity_approvals",
        ["organization_id", "service_id"],
        unique=False,
    )
    op.create_table(
        "continuity_tests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("tested_on", sa.Date(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("scenario", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("recovery_minutes", sa.Integer(), nullable=True),
        sa.Column("data_loss_minutes", sa.Integer(), nullable=True),
        sa.Column("improvements", sa.Text(), server_default="", nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind = 'desk' OR num_nulls(recovery_minutes, data_loss_minutes) = 0",
            name=op.f("ck_continuity_tests_measured_unless_desk"),
        ),
        sa.CheckConstraint(
            "kind IN ('restore', 'switch', 'desk')", name=op.f("ck_continuity_tests_kind")
        ),
        sa.CheckConstraint(
            "outcome = 'worked' OR btrim(improvements) <> ''",
            name=op.f("ck_continuity_tests_improvements_when_needed"),
        ),
        sa.CheckConstraint(
            "outcome IN ('worked', 'with_problems', 'failed')",
            name=op.f("ck_continuity_tests_outcome"),
        ),
        sa.CheckConstraint(
            "data_loss_minutes BETWEEN 0 AND 527040", name=op.f("ck_continuity_tests_data_loss")
        ),
        sa.CheckConstraint(
            "length(btrim(scenario)) BETWEEN 1 AND 2000",
            name=op.f("ck_continuity_tests_scenario_length"),
        ),
        sa.CheckConstraint(
            "length(improvements) <= 2000", name=op.f("ck_continuity_tests_improvements_length")
        ),
        sa.CheckConstraint(
            "recovery_minutes BETWEEN 0 AND 527040", name=op.f("ck_continuity_tests_recovery")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "service_id", "version_id"],
            [
                "continuity_service_versions.organization_id",
                "continuity_service_versions.service_id",
                "continuity_service_versions.id",
            ],
            name=op.f("fk_continuity_tests_organization_id_service_id_version__f23c"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_continuity_tests_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_continuity_tests")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_continuity_tests_organization_id_id")
        ),
    )
    op.create_index(
        "ix_continuity_tests_latest",
        "continuity_tests",
        ["organization_id", "service_id", "tested_on"],
        unique=False,
    )
    op.create_index(
        op.f("ix_continuity_tests_organization_id"),
        "continuity_tests",
        ["organization_id"],
        unique=False,
    )
    for table in TABLES:
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
