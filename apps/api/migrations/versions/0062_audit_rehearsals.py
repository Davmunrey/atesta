"""Audit rehearsals: the sample and what it asks (audit-rehearsal spec, #688).

Tenant tables with the standard RLS policy. audit_rehearsals is append-only;
audit_rehearsal_questions is updated to answer a question and to name its corrective action.

Revision ID: 0062
Revises: 0061
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None

KINDS = (
    "kind IN ('unanswered', 'gap_without_plan', 'no_evidence', 'only_words', 'old_evidence',"
    " 'review_says_no', 'review_expired', 'check_fails', 'accounts_to_remove', 'training_reach',"
    " 'policy_unapproved', 'policy_review_due', 'supplier_unreviewed', 'supplier_review_due',"
    " 'supplier_not_acceptable', 'supplier_no_contract', 'supplier_document_expired',"
    " 'continuity_unapproved', 'continuity_untested', 'continuity_test_failed', 'risk_unaccepted',"
    " 'risk_review_due', 'incident_notice_late', 'audit_unanswered', 'one_person', 'expected')"
)


def _organization(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["organization_id"],
        ["organizations.id"],
        name=op.f(f"fk_{table}_organization_id_organizations"),
        ondelete="RESTRICT",
    )


def upgrade() -> None:
    op.create_table(
        "audit_rehearsals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("framework_key", sa.Text(), nullable=False),
        sa.Column("framework_version", sa.Text(), nullable=False),
        sa.Column("seed", sa.Uuid(), nullable=False),
        sa.Column("repeats_id", sa.Uuid(), nullable=True),
        sa.Column("sample", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("started_by", sa.Uuid(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(sample) = 'array'", name=op.f("ck_audit_rehearsals_sample_array")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "repeats_id"],
            ["audit_rehearsals.organization_id", "audit_rehearsals.id"],
            name="fk_audit_rehearsals_organization_id_repeats_id_audit_rehearsals",
            ondelete="RESTRICT",
        ),
        _organization("audit_rehearsals"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_rehearsals")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_audit_rehearsals_organization_id_id")
        ),
    )
    op.create_index(
        "ix_audit_rehearsals_framework",
        "audit_rehearsals",
        ["organization_id", "framework_key", "started_at"],
    )
    op.create_index(
        op.f("ix_audit_rehearsals_organization_id"), "audit_rehearsals", ["organization_id"]
    )
    op.create_table(
        "audit_rehearsal_questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rehearsal_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("requirement_code", sa.Text(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("answered_by", sa.Uuid(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("action_id", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(KINDS, name=op.f("ck_audit_rehearsal_questions_kind")),
        sa.CheckConstraint(
            "answer IN ('shown', 'missing')", name=op.f("ck_audit_rehearsal_questions_answer")
        ),
        sa.CheckConstraint(
            "num_nonnulls(answer, answered_by, answered_at) IN (0, 3)",
            name=op.f("ck_audit_rehearsal_questions_answered_together"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "rehearsal_id"],
            ["audit_rehearsals.organization_id", "audit_rehearsals.id"],
            name="fk_audit_rehearsal_questions_organization_id_rehearsal__5cd5",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            name="fk_audit_rehearsal_questions_organization_id_action_id__4980",
            ondelete="RESTRICT",
        ),
        _organization("audit_rehearsal_questions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_rehearsal_questions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_audit_rehearsal_questions_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id",
            "action_id",
            name=op.f("uq_audit_rehearsal_questions_organization_id_action_id"),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "rehearsal_id",
            "position",
            name="uq_audit_rehearsal_questions_organization_id_rehearsal__bbeb",
        ),
    )
    op.create_index(
        op.f("ix_audit_rehearsal_questions_organization_id"),
        "audit_rehearsal_questions",
        ["organization_id"],
    )
    for table in ("audit_rehearsals", "audit_rehearsal_questions"):
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    op.execute(rls_v1.grant("audit_rehearsals", "SELECT", "INSERT"))
    op.execute(rls_v1.grant("audit_rehearsal_questions", "SELECT", "INSERT", "UPDATE"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
