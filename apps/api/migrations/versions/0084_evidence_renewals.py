"""When to upload again what was uploaded by hand (manual-evidence-guides spec, #766).

evidence_renewals is append-only, with the standard RLS policy: one row per upload.

Revision ID: 0084
Revises: 0083
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evidence_renewals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("service", sa.Text(), nullable=False),
        sa.Column("document", sa.Text(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("renew_on", sa.Date(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "num_nulls(evidence_id, renew_on) IN (0, 2)",
            name=op.f("ck_evidence_renewals_renewed_or_stopped"),
        ),
        sa.CheckConstraint(
            "service ~ '^[a-z][a-z0-9]{1,31}$'", name=op.f("ck_evidence_renewals_service_format")
        ),
        sa.CheckConstraint(
            "document ~ '^[a-z][a-z0-9_]{0,39}$'",
            name=op.f("ck_evidence_renewals_document_format"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "evidence_id"],
            ["evidence.organization_id", "evidence.id"],
            name=op.f("fk_evidence_renewals_organization_id_evidence_id_evidence"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_evidence_renewals_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_renewals")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_evidence_renewals_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_evidence_renewals_organization_id"), "evidence_renewals", ["organization_id"]
    )
    op.create_index(
        "ix_evidence_renewals_latest",
        "evidence_renewals",
        ["organization_id", "service", "document", "recorded_at"],
    )
    for statement in rls_v1.tenant_rls("evidence_renewals"):
        op.execute(statement)
    op.execute(rls_v1.grant("evidence_renewals", "SELECT", "INSERT"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
