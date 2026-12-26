"""AI drafts: what each organization decided and what each draft cost (ai-drafts spec).

Tenant tables with the standard RLS policy. ai_settings is append-only. ai_requests is updated
once, to settle the cost that was reserved before calling the provider. Neither holds a text.

Revision ID: 0078
Revises: 0077
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0078"
down_revision = "0077"
branch_labels = None
depends_on = None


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


def upgrade() -> None:
    table = "ai_settings"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("set_by", sa.Uuid(), nullable=False),
        sa.Column(
            "set_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        *_keys(table),
    )
    op.create_index("ix_ai_settings_latest", table, ["organization_id", "set_at"])
    table = "ai_requests"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("passage_keys", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("tokens_in", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("tokens_out", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cost_micros", sa.BigInteger(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        _check(table, "purpose", "purpose IN ('policy', 'client_answer', 'audit')"),
        _check(
            table,
            "state",
            "state IN ('started', 'answered', 'insufficient', 'rejected', 'failed')",
        ),
        _check(table, "cost", "cost_micros >= 0"),
        _check(table, "settled", "(state = 'started') = (settled_at IS NULL)"),
        *_keys(table),
    )
    op.create_index("ix_ai_requests_month", table, ["organization_id", "created_at"])
    for table in ("ai_settings", "ai_requests"):
        op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    op.execute(rls_v1.grant("ai_settings", "SELECT", "INSERT"))  # append-only
    op.execute(rls_v1.grant("ai_requests", "SELECT", "INSERT", "UPDATE"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
