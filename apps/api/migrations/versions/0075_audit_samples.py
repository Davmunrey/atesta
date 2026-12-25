"""The external auditor's samples and conclusions (auditor-questions spec, #816).

- audit_samples: one request about several measures; append-only, standard RLS policy.
- audit_questions.sample_id: the sample a question belongs to, if any.
- audit_question_messages.conclusion: what the auditor concluded when they closed it.

Revision ID: 0075
Revises: 0074
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_samples",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("framework_key", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("drawn", sa.Boolean(), nullable=False),
        sa.Column("population", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200", name=op.f("ck_audit_samples_title_length")
        ),
        sa.CheckConstraint(
            "length(btrim(reason)) BETWEEN 1 AND 2000", name=op.f("ck_audit_samples_reason_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_audit_samples_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_samples")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_audit_samples_organization_id_id")
        ),
    )
    op.create_index(op.f("ix_audit_samples_organization_id"), "audit_samples", ["organization_id"])
    for statement in rls_v1.tenant_rls("audit_samples"):
        op.execute(statement)
    op.execute(rls_v1.grant("audit_samples", "SELECT", "INSERT"))

    op.add_column("audit_questions", sa.Column("sample_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_audit_questions_organization_id_sample_id_audit_samples"),
        "audit_questions",
        "audit_samples",
        ["organization_id", "sample_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    # A measure is once in a sample. It also finds the questions of one.
    op.create_index(
        "uq_audit_questions_sample_measure",
        "audit_questions",
        ["organization_id", "sample_id", "requirement_code"],
        unique=True,
        postgresql_where=sa.text("sample_id IS NOT NULL"),
    )
    op.add_column("audit_question_messages", sa.Column("conclusion", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_audit_question_messages_conclusion"),
        "audit_question_messages",
        "conclusion IS NULL OR (conclusion IN ('sufficient', 'insufficient')"
        " AND turn = 'accepted' AND char_length(body) > 0)",
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
