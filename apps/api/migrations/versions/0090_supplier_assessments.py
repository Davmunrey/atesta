"""Supplier assessments: questionnaires, links, answers, risk and follow-up (#601).

Tenant tables with the standard RLS policy. supplier_assessments also has the named read policy
assessment_token_read (ADR-012 amendment 13), and is updated to replace its link or cancel it.
The others are append-only for the application.

Revision ID: 0090
Revises: 0040
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

APPEND_ONLY = (
    "supplier_questionnaires",
    "supplier_questionnaire_versions",
    "supplier_responses",
    "supplier_evaluations",
    "supplier_followups",
    "supplier_followup_updates",
)
LINK_POLICY = (
    "CREATE POLICY assessment_token_read ON supplier_assessments FOR SELECT"
    " USING (token_sha256 = app_setting_text('app.assessment_token_sha256'))"
)

revision = "0090"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "supplier_questionnaires",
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
            name=op.f("fk_supplier_questionnaires_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_questionnaires")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_questionnaires_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_supplier_questionnaires_organization_id"),
        "supplier_questionnaires",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "supplier_questionnaire_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("questionnaire_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("intro", sa.Text(), server_default="", nullable=False),
        sa.Column("questions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("retired", sa.Boolean(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "CASE WHEN jsonb_typeof(questions) = 'array'"
            " THEN jsonb_array_length(questions) BETWEEN 1 AND 100 ELSE false END",
            name=op.f("ck_supplier_questionnaire_versions_questions_count"),
        ),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200",
            name=op.f("ck_supplier_questionnaire_versions_title_length"),
        ),
        sa.CheckConstraint(
            "length(intro) <= 2000", name=op.f("ck_supplier_questionnaire_versions_intro_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "questionnaire_id"],
            ["supplier_questionnaires.organization_id", "supplier_questionnaires.id"],
            name=op.f(
                "fk_supplier_questionnaire_versions_organization_id_questionnaire_id_supplier_questionnaires"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_questionnaire_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_questionnaire_versions")),
        sa.UniqueConstraint(
            "organization_id",
            "id",
            name=op.f("uq_supplier_questionnaire_versions_organization_id_id"),
        ),
    )
    op.create_index(
        "ix_supplier_questionnaire_versions_latest",
        "supplier_questionnaire_versions",
        ["organization_id", "questionnaire_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_questionnaire_versions_organization_id"),
        "supplier_questionnaire_versions",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "supplier_assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("token_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("answer_by", sa.Date(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "token_sha256 ~ '^[0-9a-f]{64}$'", name=op.f("ck_supplier_assessments_token_format")
        ),
        sa.CheckConstraint(
            "(cancelled_at IS NULL) = (cancelled_by IS NULL)",
            name=op.f("ck_supplier_assessments_cancelled_together"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_supplier_assessments_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "version_id"],
            [
                "supplier_questionnaire_versions.organization_id",
                "supplier_questionnaire_versions.id",
            ],
            name=op.f(
                "fk_supplier_assessments_organization_id_version_id_supplier_questionnaire_versions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_assessments_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_assessments")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_assessments_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_supplier_assessments_organization_id"),
        "supplier_assessments",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_supplier_assessments_supplier",
        "supplier_assessments",
        ["organization_id", "supplier_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_assessments_token_sha256"),
        "supplier_assessments",
        ["token_sha256"],
        unique=False,
    )
    op.create_table(
        "supplier_evaluations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("corrections", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("method_version", sa.Integer(), nullable=False),
        sa.Column("criticality", sa.Text(), nullable=False),
        sa.Column("personal_data", sa.Boolean(), nullable=False),
        sa.Column("exposure", sa.Integer(), nullable=False),
        sa.Column("gap_percent", sa.Double(), nullable=False),
        sa.Column("gap_level", sa.Integer(), nullable=False),
        sa.Column("raised_by_essential", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("contributions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(corrections) = 'array'",
            name=op.f("ck_supplier_evaluations_corrections_array"),
        ),
        sa.CheckConstraint(
            "level IN ('low', 'medium', 'high', 'very_high')",
            name=op.f("ck_supplier_evaluations_level"),
        ),
        sa.CheckConstraint(
            "criticality IN ('low', 'important', 'critical')",
            name=op.f("ck_supplier_evaluations_criticality"),
        ),
        sa.CheckConstraint(
            "exposure BETWEEN 1 AND 4", name=op.f("ck_supplier_evaluations_exposure_range")
        ),
        sa.CheckConstraint(
            "gap_level BETWEEN 1 AND 4", name=op.f("ck_supplier_evaluations_gap_level_range")
        ),
        sa.CheckConstraint(
            "gap_percent BETWEEN 0 AND 100", name=op.f("ck_supplier_evaluations_gap_percent_range")
        ),
        sa.CheckConstraint(
            "score = exposure * gap_level", name=op.f("ck_supplier_evaluations_score_product")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assessment_id"],
            ["supplier_assessments.organization_id", "supplier_assessments.id"],
            name=op.f("fk_supplier_evaluations_organization_id_assessment_id_supplier_assessments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "review_id"],
            ["supplier_reviews.organization_id", "supplier_reviews.id"],
            name=op.f("fk_supplier_evaluations_organization_id_review_id_supplier_reviews"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_evaluations_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_evaluations")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_evaluations_organization_id_id")
        ),
    )
    op.create_index(
        "ix_supplier_evaluations_latest",
        "supplier_evaluations",
        ["organization_id", "assessment_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_evaluations_organization_id"),
        "supplier_evaluations",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "supplier_followups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=True),
        sa.Column("question", sa.Integer(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "char_length(detail) <= 2000", name=op.f("ck_supplier_followups_detail")
        ),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200", name=op.f("ck_supplier_followups_title")
        ),
        sa.CheckConstraint(
            "question IS NULL OR (assessment_id IS NOT NULL AND question BETWEEN 1 AND 100)",
            name=op.f("ck_supplier_followups_question_of_assessment"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assessment_id"],
            ["supplier_assessments.organization_id", "supplier_assessments.id"],
            name=op.f("fk_supplier_followups_organization_id_assessment_id_supplier_assessments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_supplier_followups_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_followups_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_followups")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_followups_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_supplier_followups_organization_id"),
        "supplier_followups",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_supplier_followups_supplier",
        "supplier_followups",
        ["organization_id", "supplier_id"],
        unique=False,
    )
    op.create_table(
        "supplier_responses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("answers", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(answers) = 'array'", name=op.f("ck_supplier_responses_answers_array")
        ),
        sa.CheckConstraint(
            "length(btrim(full_name)) BETWEEN 1 AND 200",
            name=op.f("ck_supplier_responses_name_length"),
        ),
        sa.CheckConstraint(
            "length(email) BETWEEN 3 AND 320", name=op.f("ck_supplier_responses_email_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assessment_id"],
            ["supplier_assessments.organization_id", "supplier_assessments.id"],
            name=op.f("fk_supplier_responses_organization_id_assessment_id_supplier_assessments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_responses_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_responses")),
        sa.UniqueConstraint(
            "organization_id",
            "assessment_id",
            name=op.f("uq_supplier_responses_organization_id_assessment_id"),
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_responses_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_supplier_responses_organization_id"),
        "supplier_responses",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "supplier_followup_updates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("followup_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=True),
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
            "status = 'open' OR char_length(note) > 0",
            name=op.f("ck_supplier_followup_updates_closed_with_note"),
        ),
        sa.CheckConstraint(
            "status IN ('open', 'done', 'dropped')",
            name=op.f("ck_supplier_followup_updates_status"),
        ),
        sa.CheckConstraint(
            "char_length(note) <= 2000", name=op.f("ck_supplier_followup_updates_note")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "followup_id"],
            ["supplier_followups.organization_id", "supplier_followups.id"],
            name=op.f(
                "fk_supplier_followup_updates_organization_id_followup_id_supplier_followups"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_followup_updates_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_followup_updates")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_followup_updates_organization_id_id")
        ),
    )
    op.create_index(
        "ix_supplier_followup_updates_latest",
        "supplier_followup_updates",
        ["organization_id", "followup_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_followup_updates_organization_id"),
        "supplier_followup_updates",
        ["organization_id"],
        unique=False,
    )
    for table in (*APPEND_ONLY, "supplier_assessments"):
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    for table in APPEND_ONLY:
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))
    op.execute(rls_v1.grant("supplier_assessments", "SELECT", "INSERT", "UPDATE"))
    op.execute(LINK_POLICY)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
