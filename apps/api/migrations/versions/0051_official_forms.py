"""Official forms (official-forms spec, #569).

Two append-only tenant tables with the standard RLS policy: the rows of a form and their versions.

Revision ID: 0051
Revises: 0050
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "form_rows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("framework_key", sa.Text(), nullable=False),
        sa.Column("table_code", sa.Text(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("position", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "num_nonnulls(supplier_id, document_id) <= 1", name=op.f("ck_form_rows_one_origin")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["supplier_documents.organization_id", "supplier_documents.id"],
            name=op.f("fk_form_rows_organization_id_document_id_supplier_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_form_rows_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_form_rows_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_form_rows")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_form_rows_organization_id_id")),
    )
    op.create_index(
        op.f("ix_form_rows_organization_id"), "form_rows", ["organization_id"], unique=False
    )
    op.create_index(
        "ix_form_rows_form", "form_rows", ["organization_id", "framework_key"], unique=False
    )
    op.create_table(
        "form_row_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("row_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("cells", postgresql.JSONB(), nullable=False),
        sa.Column("removed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(cells) = 'object'", name=op.f("ck_form_row_versions_cells_object")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "row_id"],
            ["form_rows.organization_id", "form_rows.id"],
            name=op.f("fk_form_row_versions_organization_id_row_id_form_rows"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_form_row_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_form_row_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_form_row_versions_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_form_row_versions_organization_id"),
        "form_row_versions",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_form_row_versions_latest",
        "form_row_versions",
        ["organization_id", "row_id", "number"],
        unique=False,
    )
    for table in ("form_rows", "form_row_versions"):
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
