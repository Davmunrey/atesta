"""Security questionnaires that clients send, their questions and the answers
(client-questionnaires spec, #727).

Tenant tables with the standard RLS policy. client_questionnaires is updated (names, date and
state), client_questions only to keep the topic a person chose, and client_answers is append-only.
A questionnaire can have a person in charge.

Revision ID: 0070
Revises: 0069
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None

VALUES = "IN ('yes', 'partly', 'no', 'not_applicable')"
RECORD_KINDS = (
    "record_kind IN ('policy', 'access_review', 'training', 'supplier', 'internal_audit',"
    " 'continuity', 'risk_analysis', 'incident', 'meeting', 'privacy_request',"
    " 'processing_activity', 'client_questionnaire')"
)


def _keys(table: str) -> list[sa.Constraint]:
    return [
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{table}_organization_id_id")),
    ]


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _text(name: str) -> sa.Column[str]:
    return sa.Column(name, sa.Text(), server_default=sa.text("''"), nullable=False)


def upgrade() -> None:
    table = "client_questionnaires"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("lang", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column("sent_on", sa.Date(), nullable=True),
        sa.Column("file", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        _check(table, "client_length", "char_length(client) BETWEEN 1 AND 200"),
        _check(table, "title_length", "char_length(title) BETWEEN 1 AND 200"),
        _check(table, "lang", "lang IN ('es', 'en')"),
        _check(table, "status", "status IN ('open', 'sent', 'dropped')"),
        _check(table, "sent_together", "(status = 'sent') = (sent_on IS NOT NULL)"),
        _check(table, "file_object", "file IS NULL OR jsonb_typeof(file) = 'object'"),
        *_keys(table),
    )
    table = "client_questions"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("questionnaire_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        _text("section"),
        _text("reference"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("place", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("given_value", sa.Text(), nullable=True),
        _text("given_text"),
        sa.Column("topic", sa.Text(), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        _check(table, "text_length", "char_length(text) BETWEEN 1 AND 4000"),
        _check(table, "given_value", f"given_value {VALUES}"),
        sa.ForeignKeyConstraint(
            ["organization_id", "questionnaire_id"],
            ["client_questionnaires.organization_id", "client_questionnaires.id"],
            name="fk_client_questions_organization_id_questionnaire_id_cl_3d03",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "questionnaire_id",
            "position",
            name=op.f("uq_client_questions_organization_id_questionnaire_id_position"),
        ),
        *_keys(table),
    )
    table = "client_answers"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        _text("text"),
        sa.Column("answered_by", sa.Uuid(), nullable=False),
        sa.Column(
            "answered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        _check(table, "value", f"value {VALUES}"),
        _check(table, "says_something", "value IS NOT NULL OR text <> ''"),
        _check(table, "text_length", "char_length(text) <= 4000"),
        sa.ForeignKeyConstraint(
            ["organization_id", "question_id"],
            ["client_questions.organization_id", "client_questions.id"],
            name=op.f("fk_client_answers_organization_id_question_id_client_questions"),
            ondelete="RESTRICT",
        ),
        *_keys(table),
    )
    op.create_index(
        "ix_client_answers_latest",
        "client_answers",
        ["organization_id", "question_id", "answered_at", "id"],
    )
    for table in ("client_questionnaires", "client_questions", "client_answers"):
        op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    op.execute(rls_v1.grant("client_questionnaires", "SELECT", "INSERT", "UPDATE"))
    op.execute(rls_v1.grant("client_questions", "SELECT", "INSERT", "UPDATE"))
    op.execute(rls_v1.grant("client_answers", "SELECT", "INSERT"))
    op.drop_constraint(op.f("ck_record_owners_record_kind"), "record_owners", type_="check")
    op.create_check_constraint(op.f("ck_record_owners_record_kind"), "record_owners", RECORD_KINDS)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
