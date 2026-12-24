"""Five read scopes for API keys, and webhooks (api-integrators spec, issues 579 and 580).

- api_tokens.scopes may hold the new read scopes. No existing key changes.
- webhook_endpoints and webhook_deliveries: tenant tables with the standard policy (ADR-012
  amendment 13). The secret is derived, never stored (ADR-018); deliveries hold ids and times.

Revision ID: 0042
Revises: 0041
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None

SCOPES = (
    "compliance:read",
    "incidents:read",
    "evidence:read",
    "routines:read",
    "reports:read",
    "scans:read",
    "activity:read",
    "evidence:write",
    "assessment:propose",
    "routines:write",
)


def _at(name: str, **options: object) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), **options)  # type: ignore[arg-type]


def upgrade() -> None:
    known = ", ".join(f"'{s}'" for s in SCOPES)
    op.drop_constraint(op.f("ck_api_tokens_scopes_known"), "api_tokens")
    op.create_check_constraint(
        op.f("ck_api_tokens_scopes_known"),
        "api_tokens",
        f"cardinality(scopes) >= 1 AND scopes <@ ARRAY[{known}]::text[]",
    )
    now = sa.text("now()")
    op.create_table(
        "webhook_endpoints",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("events", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("secret_version", sa.Integer(), server_default="1", nullable=False),
        _at("previous_secret_until", nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        _at("created_at", server_default=now, nullable=False),
        _at("failing_since", nullable=True),
        _at("paused_at", nullable=True),
        sa.Column("paused_reason", sa.Text(), nullable=True),
        _at("removed_at", nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "url ~ '^https://' AND length(url) <= 2000", name=op.f("ck_webhook_endpoints_url_https")
        ),
        sa.CheckConstraint(
            "length(btrim(description)) BETWEEN 1 AND 100",
            name=op.f("ck_webhook_endpoints_description_length"),
        ),
        sa.CheckConstraint(
            "cardinality(events) >= 1", name=op.f("ck_webhook_endpoints_events_chosen")
        ),
        sa.CheckConstraint("secret_version >= 1", name=op.f("ck_webhook_endpoints_secret_version")),
        sa.CheckConstraint(
            "paused_reason IN ('gone', 'failing')", name=op.f("ck_webhook_endpoints_paused_reason")
        ),
        sa.CheckConstraint(
            "(paused_at IS NULL) = (paused_reason IS NULL)",
            name=op.f("ck_webhook_endpoints_paused_together"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_webhook_endpoints_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_endpoints")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_webhook_endpoints_organization_id_id")
        ),
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("endpoint_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("object_type", sa.Text(), nullable=False),
        sa.Column("object_id", sa.Text(), nullable=False),
        _at("occurred_at", nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        _at("next_attempt_at", server_default=now, nullable=True),
        sa.Column("last_status_code", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        _at("created_at", server_default=now, nullable=False),
        _at("finished_at", nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'delivered', 'failed', 'cancelled')",
            name=op.f("ck_webhook_deliveries_status"),
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (next_attempt_at IS NOT NULL)",
            name=op.f("ck_webhook_deliveries_next_while_pending"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "endpoint_id"],
            ["webhook_endpoints.organization_id", "webhook_endpoints.id"],
            name="fk_webhook_deliveries_endpoint",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_webhook_deliveries_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_deliveries")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_webhook_deliveries_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id",
            "endpoint_id",
            "event_id",
            name=op.f("uq_webhook_deliveries_organization_id_endpoint_id_event_id"),
        ),
    )
    op.create_index(
        "ix_webhook_deliveries_organization_id_endpoint_id_created_at",
        "webhook_deliveries",
        ["organization_id", "endpoint_id", "created_at"],
    )
    for table in ("webhook_endpoints", "webhook_deliveries"):
        op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, "SELECT", "INSERT", "UPDATE"))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
