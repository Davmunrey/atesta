"""Pause and the certificate of an erasure (customer-experience spec, #719; ADR-012 amendment 17).

- organizations.paused_at: an owner's pause. atesta_app may change it, like the closure columns.
- erasure_certificates: whom to email once an erasure is complete, their language and the name to
  print. No role but atesta_owner, the erasure command, has any privilege; the row is deleted
  once everybody has been emailed, and at the latest 30 days after the erasure.
- service_notices gains 'closure_cancelled_by_operator'.

Revision ID: 0067
Revises: 0066
"""

import organizations_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None

NOTICES = (
    "kind IN ('organization_suspended', 'organization_reactivated', 'export_requested',"
    " 'closure_started_by_operator', 'closure_cancelled_by_operator', 'support_answered')"
)


def upgrade() -> None:
    op.add_column(
        "organizations", sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(organizations_v1.app_update("paused_at"))

    table = "erasure_certificates"
    op.create_table(
        table,
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("organization_name", sa.Text(), nullable=False),
        sa.Column("locale", sa.Text(), nullable=False),
        sa.Column("recipients", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("request_id", name=op.f(f"pk_{table}")),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["erasure_requests.id"],
            name=op.f(f"fk_{table}_request_id_erasure_requests"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("locale IN ('es', 'en')", name=op.f(f"ck_{table}_locale")),
    )

    op.drop_constraint(op.f("ck_service_notices_kind"), "service_notices", type_="check")
    op.create_check_constraint(op.f("ck_service_notices_kind"), "service_notices", NOTICES)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
