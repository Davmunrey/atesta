"""Policies written in Atesta (written-policies spec, issue 584).

- policies.location_url becomes optional and gains template_key.
- policy_texts: every saved text, append-only, numbered within its policy.
- policy_retirements: a policy taken off the register, once, append-only.
- policy_approvals.text_number: the exact text approved; NULL for a link.

Revision ID: 0099
Revises: 0038
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0099"
down_revision = "0038"
branch_labels = None
depends_on = None

NEW_TABLES = ("policy_texts", "policy_retirements")


def upgrade() -> None:
    op.alter_column("policies", "location_url", existing_type=sa.Text(), nullable=True)
    op.add_column("policies", sa.Column("template_key", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_policies_template_key"),
        "policies",
        "template_key IS NULL OR template_key ~ '^[a-z][a-z0-9_]{1,63}$'",
    )
    op.create_table(
        "policy_texts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("written_by", sa.Uuid(), nullable=False),
        sa.Column(
            "written_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("number >= 1", name=op.f("ck_policy_texts_number")),
        sa.CheckConstraint(
            "length(body) BETWEEN 1 AND 60001", name=op.f("ck_policy_texts_body_length")
        ),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name=op.f("ck_policy_texts_sha256_format")),
        sa.CheckConstraint("length(note) <= 500", name=op.f("ck_policy_texts_note_length")),
        sa.ForeignKeyConstraint(
            ["organization_id", "policy_id"],
            ["policies.organization_id", "policies.id"],
            name=op.f("fk_policy_texts_organization_id_policy_id_policies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_policy_texts_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_texts")),
        sa.UniqueConstraint(
            "organization_id",
            "policy_id",
            "number",
            name=op.f("uq_policy_texts_organization_id_policy_id_number"),
        ),
    )
    op.create_table(
        "policy_retirements",
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("retired_by", sa.Uuid(), nullable=False),
        sa.Column(
            "retired_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(reason)) BETWEEN 1 AND 500",
            name=op.f("ck_policy_retirements_reason_length"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "policy_id"],
            ["policies.organization_id", "policies.id"],
            name=op.f("fk_policy_retirements_organization_id_policy_id_policies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_policy_retirements_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("organization_id", "policy_id", name=op.f("pk_policy_retirements")),
    )
    for table in NEW_TABLES:
        op.create_index(
            op.f(f"ix_{table}_organization_id"), table, ["organization_id"], unique=False
        )
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))
    op.add_column("policy_approvals", sa.Column("text_number", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_policy_approvals_text"),
        "policy_approvals",
        "policy_texts",
        ["organization_id", "policy_id", "text_number"],
        ["organization_id", "policy_id", "number"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_policy_approvals_text_hashed"),
        "policy_approvals",
        "text_number IS NULL OR sha256 IS NOT NULL",
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
