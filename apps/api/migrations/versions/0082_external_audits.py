"""External audits in the register, and the follow-up of what they find (external-audits spec).

- internal_audits.kind: internal, or one of the three external kinds; fixed.
- internal_audit_reports: by when the findings are answered and until when the certificate is
  valid; an external audit states no independence, so it may be empty.
- internal_audit_followups: append-only, with the standard RLS policy.

Revision ID: 0082
Revises: 0081
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None

TABLE = "internal_audit_followups"


def upgrade() -> None:
    op.add_column(
        "internal_audits",
        sa.Column("kind", sa.Text(), server_default="internal", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_internal_audits_kind"),
        "internal_audits",
        "kind IN ('internal', 'certification', 'surveillance', 'renewal')",
    )
    op.add_column("internal_audit_reports", sa.Column("answers_due_on", sa.Date(), nullable=True))
    op.add_column(
        "internal_audit_reports", sa.Column("certificate_until", sa.Date(), nullable=True)
    )
    op.drop_constraint(
        op.f("ck_internal_audit_reports_independence_length"),
        "internal_audit_reports",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_internal_audit_reports_independence_length"),
        "internal_audit_reports",
        "length(independence) <= 1000",
    )
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("worked", sa.Boolean(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("kind IN ('cause', 'check')", name=op.f(f"ck_{TABLE}_kind")),
        sa.CheckConstraint(
            "length(btrim(note)) BETWEEN 1 AND 2000", name=op.f(f"ck_{TABLE}_note_length")
        ),
        sa.CheckConstraint(
            "(kind = 'check') = (worked IS NOT NULL)", name=op.f(f"ck_{TABLE}_check_has_result")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{TABLE}_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "finding_id"],
            ["internal_audit_findings.organization_id", "internal_audit_findings.id"],
            name=op.f(f"fk_{TABLE}_organization_id_finding_id_internal_audit_findings"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{TABLE}_organization_id_id")),
    )
    op.create_index(op.f(f"ix_{TABLE}_organization_id"), TABLE, ["organization_id"])
    op.create_index(
        "ix_internal_audit_followups_finding",
        TABLE,
        ["organization_id", "finding_id", "recorded_at"],
    )
    for statement in rls_v1.tenant_rls(TABLE):
        op.execute(statement)
    op.execute(rls_v1.grant(TABLE, "SELECT", "INSERT"))  # append-only


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
