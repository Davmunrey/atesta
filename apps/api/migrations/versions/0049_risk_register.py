"""Risk register (risk-register spec, issue 603).

Append-only tenant tables with the standard RLS policy, and corrective actions that belong to a
risk instead of a framework.

Revision ID: 0049
Revises: 0048
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

TABLES = ("risks", "risk_versions", "risk_evaluations", "risk_appetites")

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "risk_appetites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("limits", postgresql.JSONB(), nullable=False),
        sa.Column("statement", sa.Text(), server_default="", nullable=False),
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
            name=op.f("ck_risk_appetites_approver_name_length"),
        ),
        sa.CheckConstraint(
            "length(statement) <= 2000", name=op.f("ck_risk_appetites_statement_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_risk_appetites_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_appetites")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_risk_appetites_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_risk_appetites_organization_id"), "risk_appetites", ["organization_id"]
    )
    op.create_table(
        "risks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_risks_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_risks_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risks")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_risks_organization_id_id")),
    )
    op.create_index(op.f("ix_risks_organization_id"), "risks", ["organization_id"])
    op.create_table(
        "risk_evaluations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("risk_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("impact", sa.Text(), nullable=False),
        sa.Column("likelihood", sa.Text(), nullable=False),
        sa.Column("residual_impact", sa.Text(), nullable=False),
        sa.Column("residual_likelihood", sa.Text(), nullable=False),
        sa.Column("treatment", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), server_default="", nullable=False),
        sa.Column("accepted_by", sa.Text(), nullable=True),
        sa.Column("evaluated_on", sa.Date(), nullable=False),
        sa.Column("review_on", sa.Date(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(treatment = 'accept') = (accepted_by IS NOT NULL)",
            name=op.f("ck_risk_evaluations_accepted_by_someone"),
        ),
        sa.CheckConstraint(
            "treatment IN ('mitigate', 'avoid', 'share', 'finance', 'accept')",
            name=op.f("ck_risk_evaluations_treatment"),
        ),
        sa.CheckConstraint(
            "length(btrim(accepted_by)) BETWEEN 1 AND 200",
            name=op.f("ck_risk_evaluations_accepted_by_length"),
        ),
        sa.CheckConstraint(
            "length(rationale) <= 2000", name=op.f("ck_risk_evaluations_rationale_length")
        ),
        sa.CheckConstraint(
            "review_on > evaluated_on", name=op.f("ck_risk_evaluations_review_after_evaluation")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "risk_id"],
            ["risks.organization_id", "risks.id"],
            name=op.f("fk_risk_evaluations_organization_id_risk_id_risks"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_risk_evaluations_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_evaluations")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_risk_evaluations_organization_id_id")
        ),
    )
    op.create_index(
        "ix_risk_evaluations_latest",
        "risk_evaluations",
        ["organization_id", "risk_id", "recorded_at"],
    )
    op.create_index(
        op.f("ix_risk_evaluations_organization_id"), "risk_evaluations", ["organization_id"]
    )
    op.create_table(
        "risk_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("risk_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "control_keys",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), nullable=False),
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
            "category IN ('legal', 'financial', 'operational', 'technology')",
            name=op.f("ck_risk_versions_category"),
        ),
        sa.CheckConstraint(
            "status = 'open' OR btrim(note) <> ''", name=op.f("ck_risk_versions_closed_with_note")
        ),
        sa.CheckConstraint("status IN ('open', 'closed')", name=op.f("ck_risk_versions_status")),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200", name=op.f("ck_risk_versions_title_length")
        ),
        sa.CheckConstraint(
            "length(description) <= 2000", name=op.f("ck_risk_versions_description_length")
        ),
        sa.CheckConstraint("length(note) <= 2000", name=op.f("ck_risk_versions_note_length")),
        sa.ForeignKeyConstraint(
            ["organization_id", "risk_id"],
            ["risks.organization_id", "risks.id"],
            name=op.f("fk_risk_versions_organization_id_risk_id_risks"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_risk_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_risk_versions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_risk_versions_latest", "risk_versions", ["organization_id", "risk_id", "recorded_at"]
    )
    op.create_index(op.f("ix_risk_versions_organization_id"), "risk_versions", ["organization_id"])
    op.add_column("corrective_actions", sa.Column("risk_id", sa.Uuid(), nullable=True))
    op.alter_column("corrective_actions", "framework_key", existing_type=sa.Text(), nullable=True)
    op.create_index(
        "ix_corrective_actions_risk", "corrective_actions", ["organization_id", "risk_id"]
    )
    op.create_foreign_key(
        op.f("fk_corrective_actions_organization_id_risk_id_risks"),
        "corrective_actions",
        "risks",
        ["organization_id", "risk_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_corrective_actions_one_parent"),
        "corrective_actions",
        "num_nonnulls(framework_key, risk_id) = 1",
    )
    op.create_check_constraint(
        op.f("ck_corrective_actions_code_of_framework"),
        "corrective_actions",
        "requirement_code IS NULL OR framework_key IS NOT NULL",
    )
    for table in TABLES:
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))  # append-only


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
