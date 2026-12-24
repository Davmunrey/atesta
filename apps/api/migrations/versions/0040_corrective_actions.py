"""Corrective actions with an owner, a due date and a history (requirement-register spec).

- corrective_actions: what has to be corrected, fixed once written.
- corrective_action_updates: one row per change; the latest is the current state.

Both are append-only for the application: SELECT and INSERT.

Revision ID: 0040
Revises: 0037
"""

from typing import Any

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0040"
down_revision = "0037"
branch_labels = None
depends_on = None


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
    actions = "corrective_actions"
    op.create_table(
        actions,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("framework_key", sa.Text(), nullable=False),
        sa.Column("requirement_code", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        _now("created_at"),
        *_tenant(actions),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200", name=op.f(f"ck_{actions}_title")
        ),
        sa.CheckConstraint("char_length(detail) <= 2000", name=op.f(f"ck_{actions}_detail")),
    )
    _finish(actions, "ix_corrective_actions_framework", ["framework_key"])

    updates = "corrective_action_updates"
    op.create_table(
        updates,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        _now("recorded_at"),
        *_tenant(updates),
        sa.ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            name=op.f("fk_corrective_action_updates_organization_id_action_id__41d6"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'done', 'dropped')", name=op.f(f"ck_{updates}_status")
        ),
        sa.CheckConstraint("char_length(note) <= 2000", name=op.f(f"ck_{updates}_note")),
        sa.CheckConstraint(
            "status = 'open' OR char_length(note) > 0", name=op.f(f"ck_{updates}_closed_with_note")
        ),
    )
    _finish(updates, "ix_corrective_action_updates_latest", ["action_id", "recorded_at"])


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
