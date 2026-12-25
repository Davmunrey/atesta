"""What became of the accounts an access review decided to remove (recorded-routines spec, #815).

access_removals is append-only, with the standard RLS policy: the latest one of an account counts.

Revision ID: 0080
Revises: 0079
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0080"
down_revision = "0079"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "access_removals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("done_on", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("reference_url", sa.Text(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('removed', 'kept')", name=op.f("ck_access_removals_outcome")
        ),
        sa.CheckConstraint(
            "length(btrim(note)) BETWEEN 1 AND 1000", name=op.f("ck_access_removals_note_length")
        ),
        sa.CheckConstraint(
            "left(reference_url, 8) = 'https://' AND length(reference_url) <= 2000",
            name=op.f("ck_access_removals_reference_https"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "entry_id"],
            ["access_review_entries.organization_id", "access_review_entries.id"],
            name=op.f("fk_access_removals_organization_id_entry_id_access_review_entries"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_access_removals_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_access_removals")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_access_removals_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_access_removals_organization_id"), "access_removals", ["organization_id"]
    )
    op.create_index(
        "ix_access_removals_latest",
        "access_removals",
        ["organization_id", "entry_id", "recorded_at"],
    )
    for statement in rls_v1.tenant_rls("access_removals"):
        op.execute(statement)
    op.execute(rls_v1.grant("access_removals", "SELECT", "INSERT"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
