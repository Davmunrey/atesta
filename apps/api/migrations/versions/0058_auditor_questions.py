"""The auditor's questions about a measure and the organization's answers (auditor-questions spec).

- audit_questions: which measure, who asked and when.
- audit_question_messages: one row per turn; the latest says who the question waits for.
- The optional notice `auditor_question`, in preferences and deliveries.

Both tables are append-only for the application: SELECT and INSERT.

Revision ID: 0058
Revises: 0057
"""

from typing import Any

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None

OPTIONAL = (
    "kind IN ('control_worsened', 'scan_problem', 'auditor_question', 'law_change', 'due_digest',"
    " 'weekly_summary', 'monthly_report')"
)
KINDS = (
    "kind IN ('connection_alert', 'evidence_malware', 'incident_clock', 'control_worsened',"
    " 'scan_problem', 'auditor_question', 'law_change', 'due_digest', 'weekly_summary',"
    " 'monthly_report', 'service_notice')"
)


def _tenant(table: str) -> list[Any]:
    return [
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{table}_organization_id_id")),
    ]


def _now(column: str) -> "sa.Column[Any]":
    return sa.Column(
        column, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _finish(table: str, index: str, columns: list[str]) -> None:
    op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
    op.create_index(index, table, ["organization_id", *columns])
    for statement in rls_v1.tenant_rls(table):
        op.execute(statement)
    op.execute(rls_v1.grant(table, "SELECT", "INSERT"))  # append-only


def upgrade() -> None:
    questions = "audit_questions"
    op.create_table(
        questions,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("framework_key", sa.Text(), nullable=False),
        sa.Column("requirement_code", sa.Text(), nullable=False),
        sa.Column("asked_by", sa.Uuid(), nullable=False),
        _now("asked_at"),
        *_tenant(questions),
    )
    _finish(questions, "ix_audit_questions_measure", ["framework_key", "requirement_code"])

    messages = "audit_question_messages"
    op.create_table(
        messages,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("turn", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), server_default="", nullable=False),
        sa.Column("written_by", sa.Uuid(), nullable=False),
        _now("written_at"),
        *_tenant(messages),
        sa.ForeignKeyConstraint(
            ["organization_id", "question_id"],
            ["audit_questions.organization_id", "audit_questions.id"],
            name=op.f("fk_audit_question_messages_organization_id_question_id__8509"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "turn IN ('question', 'answer', 'accepted')", name=op.f(f"ck_{messages}_turn")
        ),
        sa.CheckConstraint(
            "char_length(body) <= 4000 AND (turn = 'accepted' OR char_length(body) > 0)",
            name=op.f(f"ck_{messages}_body"),
        ),
    )
    _finish(messages, "ix_audit_question_messages_latest", ["question_id", "written_at"])

    for table, name, rule in (
        ("notification_preferences", "ck_notification_preferences_kind_optional", OPTIONAL),
        ("notification_deliveries", "ck_notification_deliveries_kind", KINDS),
    ):
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, rule)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
