"""Tasks given to a person, who is in charge of a record, and the notice of new work (work-plan
spec, issues 678 and 679).

- corrective_actions: one with neither framework nor risk is a task.
- corrective_action_updates.starts_on.
- record_owners: append-only, with the standard RLS policy.
- The optional notice `work_assigned`, in preferences and deliveries.

Revision ID: 0061
Revises: 0060
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None

OPTIONAL = (
    "kind IN ('control_worsened', 'scan_problem', 'work_assigned', 'auditor_question',"
    " 'law_change', 'due_digest', 'weekly_summary', 'monthly_report')"
)
KINDS = (
    "kind IN ('connection_alert', 'evidence_malware', 'incident_clock', 'control_worsened',"
    " 'scan_problem', 'work_assigned', 'auditor_question', 'law_change', 'due_digest',"
    " 'weekly_summary', 'monthly_report', 'service_notice')"
)


def _check(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    _check("corrective_actions", "one_parent", "num_nonnulls(framework_key, risk_id) <= 1")
    op.add_column("corrective_action_updates", sa.Column("starts_on", sa.Date(), nullable=True))
    op.create_check_constraint(
        op.f("ck_corrective_action_updates_starts_before_due"),
        "corrective_action_updates",
        "starts_on <= due_on",
    )
    op.create_table(
        "record_owners",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("record_kind", sa.Text(), nullable=False),
        sa.Column("record_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("set_by", sa.Uuid(), nullable=False),
        sa.Column(
            "set_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "record_kind IN ('policy', 'access_review', 'training', 'supplier', 'internal_audit',"
            " 'continuity', 'risk_analysis', 'incident', 'meeting', 'privacy_request',"
            " 'processing_activity')",
            name=op.f("ck_record_owners_record_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_record_owners_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_record_owners")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_record_owners_organization_id_id")
        ),
    )
    op.create_index(op.f("ix_record_owners_organization_id"), "record_owners", ["organization_id"])
    op.create_index(
        "ix_record_owners_latest",
        "record_owners",
        ["organization_id", "record_kind", "record_id", "set_at", "id"],
    )
    for statement in rls_v1.tenant_rls("record_owners"):
        op.execute(statement)
    op.execute(rls_v1.grant("record_owners", "SELECT", "INSERT"))  # append-only
    _check("notification_preferences", "kind_optional", OPTIONAL)
    _check("notification_deliveries", "kind", KINDS)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
