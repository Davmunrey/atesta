"""Who prepares an organization's work: name, contact and logo (consultancy-brand spec, #645).

Revision ID: 0060
Revises: 0059
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    table = "organization_brands"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("contact", sa.Text(), nullable=False),
        sa.Column("logo", sa.LargeBinary(), nullable=True),
        sa.Column("set_by", sa.Uuid(), nullable=False),
        sa.Column(
            "set_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 80", name=op.f(f"ck_{table}_name_length")
        ),
        sa.CheckConstraint("char_length(contact) <= 120", name=op.f(f"ck_{table}_contact_length")),
        sa.CheckConstraint("octet_length(logo) <= 100000", name=op.f(f"ck_{table}_logo_size")),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{table}_organization_id_id")),
    )
    op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
    op.create_index(f"ix_{table}_latest", table, ["organization_id", "set_at"])
    for statement in rls_v1.tenant_rls(table):
        op.execute(statement)
    op.execute(rls_v1.grant(table, "SELECT", "INSERT"))  # append-only


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
