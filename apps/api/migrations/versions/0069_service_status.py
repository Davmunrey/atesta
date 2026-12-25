"""The service's own incidents (customer-experience spec, #721; ADR-012 amendment 17).

Two global tables about Atesta, never about a customer: which part has a problem since when, and
what the team wrote about it in both languages. Append-only. atesta_app reads them for the public
status page; atesta_operator reads and adds.

Revision ID: 0069
Revises: 0068
"""

from typing import Any

import operator_v1
import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None

INCIDENTS = "service_incidents"
UPDATES = "service_incident_updates"


def _moment(column: str) -> "sa.Column[Any]":
    now = sa.text("clock_timestamp()")
    return sa.Column(column, sa.DateTime(timezone=True), server_default=now, nullable=False)


def upgrade() -> None:
    op.create_table(
        INCIDENTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("part", sa.Text(), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False),
        _moment("started_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{INCIDENTS}")),
        sa.CheckConstraint(
            "part IN ('app', 'sign_in', 'files', 'scans', 'email', 'api')",
            name=op.f(f"ck_{INCIDENTS}_part"),
        ),
        sa.CheckConstraint("severity IN ('degraded', 'down')", name=op.f(f"ck_{INCIDENTS}_sev")),
    )
    op.create_table(
        UPDATES,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("body_es", sa.Text(), nullable=False),
        sa.Column("body_en", sa.Text(), nullable=False),
        _moment("written_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{UPDATES}")),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            [f"{INCIDENTS}.id"],
            name=op.f(f"fk_{UPDATES}_incident_id_{INCIDENTS}"),
        ),
        sa.CheckConstraint(
            "state IN ('investigating', 'fixing', 'solved')", name=op.f(f"ck_{UPDATES}_state")
        ),
        sa.CheckConstraint(
            "char_length(body_es) BETWEEN 1 AND 1000 AND char_length(body_en) BETWEEN 1 AND 1000",
            name=op.f(f"ck_{UPDATES}_body"),
        ),
    )
    op.create_index(op.f(f"ix_{UPDATES}_incident_id"), UPDATES, ["incident_id"])
    columns = {
        INCIDENTS: "id part severity started_at",
        UPDATES: "id incident_id state body_es body_en written_at",
    }
    for table, names in columns.items():
        op.execute(rls_v1.grant(table, "SELECT"))
        op.execute(operator_v1.grant(table, "SELECT", names))
        # The moment is the database's: the role cannot write another.
        written = " ".join(n for n in names.split() if n not in ("started_at", "written_at"))
        op.execute(operator_v1.grant(table, "INSERT", written))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
