"""Conversations with the Atesta team (customer-experience spec, #718; ADR-017 amendment 1,
ADR-012 amendment 17).

- support_threads and support_messages: tenant tables, append-only for the application. The latest
  turn says who the conversation waits for.
- atesta_operator reads both, except who wrote, and may only add an answer. atesta_app may add
  anything but an answer. Restrictive policies hold both rules in the database.
- service_notices gains 'support_answered', whose id is the answer's own.

Revision ID: 0066
Revises: 0065
"""

from typing import Any

import operator_v1
import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0066"
down_revision = "0065"
branch_labels = None
depends_on = None

NOTICES = (
    "kind IN ('organization_suspended', 'organization_reactivated', 'export_requested',"
    " 'closure_started_by_operator', 'support_answered')"
)
ANSWER = "turn = 'answer' AND written_by IS NULL"
POLICIES = (
    *(
        f"CREATE POLICY operator_support_read ON {t} FOR SELECT TO atesta_operator USING (true)"
        for t in ("support_threads", "support_messages")
    ),
    "CREATE POLICY operator_support_answer ON support_messages FOR INSERT TO atesta_operator"
    f" WITH CHECK ({ANSWER})",
    "CREATE POLICY operator_only_answers ON support_messages AS RESTRICTIVE FOR INSERT"
    f" TO atesta_operator WITH CHECK ({ANSWER})",
    "CREATE POLICY customer_never_answers ON support_messages AS RESTRICTIVE FOR INSERT"
    " TO atesta_app WITH CHECK (turn <> 'answer')",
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


def _moment(column: str) -> "sa.Column[Any]":
    return sa.Column(
        column,
        sa.DateTime(timezone=True),
        server_default=sa.text("clock_timestamp()"),
        nullable=False,
    )


def _finish(table: str) -> None:
    op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
    for statement in rls_v1.tenant_rls(table):
        op.execute(statement)
    op.execute(rls_v1.grant(table, "SELECT", "INSERT"))  # append-only


def upgrade() -> None:
    threads = "support_threads"
    op.create_table(
        threads,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("page", sa.Text(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("opened_by", sa.Uuid(), nullable=False),
        _moment("opened_at"),
        *_tenant(threads),
        sa.CheckConstraint(
            "page ~ '^/[a-z0-9/_-]{0,199}$'", name=op.f(f"ck_{threads}_page_is_a_path")
        ),
        sa.CheckConstraint(
            "error_code ~ '^[a-z0-9_.]{1,100}$'", name=op.f(f"ck_{threads}_error_code")
        ),
    )
    _finish(threads)

    messages = "support_messages"
    op.create_table(
        messages,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("turn", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), server_default="", nullable=False),
        sa.Column("written_by", sa.Uuid(), nullable=True),
        _moment("written_at"),
        *_tenant(messages),
        sa.ForeignKeyConstraint(
            ["organization_id", "thread_id"],
            ["support_threads.organization_id", "support_threads.id"],
            name=op.f("fk_support_messages_organization_id_thread_id_support_threads"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "turn IN ('question', 'answer', 'solved')", name=op.f(f"ck_{messages}_turn")
        ),
        sa.CheckConstraint(
            "char_length(body) <= 4000 AND (turn = 'solved' OR char_length(body) > 0)",
            name=op.f(f"ck_{messages}_body"),
        ),
        # The customer's side is always a person of theirs; an answer never names who wrote it.
        sa.CheckConstraint(
            "(turn = 'answer') = (written_by IS NULL)", name=op.f(f"ck_{messages}_author")
        ),
    )
    op.create_index(
        "ix_support_messages_latest", messages, ["organization_id", "thread_id", "written_at"]
    )
    _finish(messages)

    op.execute(operator_v1.grant(threads, "SELECT", "id organization_id page error_code opened_at"))
    op.execute(
        operator_v1.grant(messages, "SELECT", "id organization_id thread_id turn body written_at")
    )
    op.execute(operator_v1.grant(messages, "INSERT", "id organization_id thread_id turn body"))
    for statement in POLICIES:
        op.execute(statement)

    op.drop_constraint(op.f("ck_service_notices_kind"), "service_notices", type_="check")
    op.create_check_constraint(op.f("ck_service_notices_kind"), "service_notices", NOTICES)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
