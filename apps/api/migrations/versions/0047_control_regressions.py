"""Controls that passed and stopped passing, and their notice (control-regressions spec, #615).

A tenant table with the standard RLS policy: the application inserts a row and closes it, never
deletes it. Both notification tables accept the new optional type `control_worsened`.

Revision ID: 0047
Revises: 0046
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

KINDS = {
    "ck_notification_preferences_kind_optional": (
        "kind IN ('control_worsened', 'scan_problem', 'due_digest', 'weekly_summary')"
    ),
    "ck_notification_deliveries_kind": (
        "kind IN ('connection_alert', 'evidence_malware', 'incident_clock', 'control_worsened',"
        " 'scan_problem', 'due_digest', 'weekly_summary', 'service_notice')"
    ),
}


def upgrade() -> None:
    op.create_table(
        "control_regressions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("control_key", sa.Text(), nullable=False),
        sa.Column("scan_id", sa.Uuid(), nullable=False),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("ended_scan_id", sa.Uuid(), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('passed', 'manual', 'disconnected')",
            name=op.f("ck_control_regressions_outcome"),
        ),
        sa.CheckConstraint(
            "num_nonnulls(outcome, ended_scan_id, ended_at) IN (0, 3)",
            name=op.f("ck_control_regressions_closed_whole"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ended_scan_id"],
            ["scans.organization_id", "scans.id"],
            name=op.f("fk_control_regressions_organization_id_ended_scan_id_scans"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "scan_id"],
            ["scans.organization_id", "scans.id"],
            name=op.f("fk_control_regressions_organization_id_scan_id_scans"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_control_regressions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_control_regressions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_control_regressions_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_control_regressions_organization_id"),
        "control_regressions",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "uq_control_regressions_one_open",
        "control_regressions",
        ["organization_id", "control_key"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    for statement in rls_v1.tenant_rls("control_regressions"):
        op.execute(statement)
    op.execute(rls_v1.grant("control_regressions", "SELECT", "INSERT", "UPDATE"))  # closing only
    for name, kinds in KINDS.items():
        table = name.removeprefix("ck_").partition("_kind")[0]
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, kinds)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
