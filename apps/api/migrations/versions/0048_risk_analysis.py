"""Risk analysis (risk-analysis spec, issue 558).

Tenant tables with the standard RLS policy. risk_analyses is updated once, to record who accepted
the residual risk; the revisions are append-only.

Revision ID: 0048
Revises: 0047
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

APPEND_ONLY = ("risk_asset_revisions", "risk_threat_revisions")

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "risk_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), server_default="", nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("copied_from", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("approver_name", sa.Text(), nullable=True),
        sa.Column("accepted_on", sa.Date(), nullable=True),
        sa.Column("review_on", sa.Date(), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200", name=op.f("ck_risk_analyses_title_length")
        ),
        sa.CheckConstraint("length(scope) <= 2000", name=op.f("ck_risk_analyses_scope_length")),
        sa.CheckConstraint(
            "num_nonnulls(approved_at, approved_by, approver_name, accepted_on, review_on)"
            " IN (0, 5)",
            name=op.f("ck_risk_analyses_approved_together"),
        ),
        sa.CheckConstraint(
            "review_on > accepted_on", name=op.f("ck_risk_analyses_review_after_acceptance")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "copied_from"],
            ["risk_analyses.organization_id", "risk_analyses.id"],
            name=op.f("fk_risk_analyses_organization_id_copied_from_risk_analyses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_risk_analyses_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_analyses")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_risk_analyses_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_risk_analyses_organization_id"), "risk_analyses", ["organization_id"], unique=False
    )
    op.create_table(
        "risk_asset_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("removed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("asset_type", sa.Text(), nullable=False),
        sa.Column("owner", sa.Text(), server_default="", nullable=False),
        sa.Column("values", postgresql.JSONB(), nullable=False),
        sa.Column("depends_on", postgresql.JSONB(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 200",
            name=op.f("ck_risk_asset_revisions_name_length"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "analysis_id"],
            ["risk_analyses.organization_id", "risk_analyses.id"],
            name=op.f("fk_risk_asset_revisions_organization_id_analysis_id_risk_analyses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_risk_asset_revisions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_asset_revisions")),
        sa.UniqueConstraint(
            "organization_id",
            "analysis_id",
            "asset_id",
            "revision",
            name=op.f("uq_risk_asset_revisions_organization_id_analysis_id_asset_id_revision"),
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_risk_asset_revisions_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_risk_asset_revisions_organization_id"),
        "risk_asset_revisions",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "risk_threat_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("threat", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("removed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("likelihood", sa.Text(), nullable=False),
        sa.Column("degradation", postgresql.JSONB(), nullable=False),
        sa.Column("safeguards", sa.Text(), server_default="", nullable=False),
        sa.Column("control_keys", postgresql.JSONB(), nullable=False),
        sa.Column("residual_likelihood", sa.Text(), nullable=True),
        sa.Column("residual_degradation", postgresql.JSONB(), nullable=True),
        sa.Column("treatment", sa.Text(), nullable=True),
        sa.Column("action", sa.Text(), server_default="", nullable=False),
        sa.Column("responsible", sa.Text(), server_default="", nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "treatment IS NULL OR treatment IN ('mitigate', 'avoid', 'share', 'finance', 'accept')",
            name=op.f("ck_risk_threat_revisions_treatment"),
        ),
        sa.CheckConstraint(
            "(residual_likelihood IS NULL) = (residual_degradation IS NULL)",
            name=op.f("ck_risk_threat_revisions_residual_together"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "analysis_id"],
            ["risk_analyses.organization_id", "risk_analyses.id"],
            name=op.f("fk_risk_threat_revisions_organization_id_analysis_id_risk_analyses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_risk_threat_revisions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_threat_revisions")),
        sa.UniqueConstraint(
            "organization_id",
            "analysis_id",
            "asset_id",
            "threat",
            "revision",
            name=op.f(
                "uq_risk_threat_revisions_organization_id_analysis_id_asset_id_threat_revision"
            ),
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_risk_threat_revisions_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_risk_threat_revisions_organization_id"),
        "risk_threat_revisions",
        ["organization_id"],
        unique=False,
    )

    for statement in rls_v1.tenant_rls("risk_analyses"):
        op.execute(statement)
    op.execute(rls_v1.grant("risk_analyses", "SELECT", "INSERT", "UPDATE"))  # accepting only
    for table in APPEND_ONLY:
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
