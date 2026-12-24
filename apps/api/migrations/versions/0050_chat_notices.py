"""Notices in Slack and Teams (chat-notices spec, issues 629 and 630).

Three tenant tables with the standard policy (ADR-012 amendment 14). Slack's credentials are
stored sealed under a key that is not in the database (ADR-020) and erased on removal; deliveries
hold ids, times and states, never text; acknowledgements are append-only.

Revision ID: 0050
Revises: 0049
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def _at(name: str, **options: object) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), **options)  # type: ignore[arg-type]


def _tenant(table: str) -> tuple[sa.schema.SchemaItem, ...]:
    """The parts every tenant table has: its organization, its key and the pair others point at."""
    return (
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{table}_organization_id_id")),
    )


def upgrade() -> None:
    now = sa.text("now()")
    op.create_table(
        "chat_destinations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("workspace_id", sa.Text(), nullable=False),
        sa.Column("workspace_name", sa.Text(), nullable=False),
        sa.Column("conversation_id", sa.Text(), nullable=True),
        sa.Column("external_user_id", sa.Text(), nullable=True),
        sa.Column("external_address", sa.Text(), nullable=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("service_url", sa.Text(), nullable=True),
        sa.Column("credential", sa.Text(), nullable=True),
        sa.Column("kinds", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        _at("created_at", server_default=now, nullable=False),
        _at("assigned_through", server_default=now, nullable=False),
        _at("paused_at", nullable=True),
        _at("removed_at", nullable=True),
        sa.CheckConstraint(
            "platform IN ('slack', 'teams')", name=op.f("ck_chat_destinations_platform")
        ),
        sa.CheckConstraint(
            "scope IN ('channel', 'person')", name=op.f("ck_chat_destinations_scope")
        ),
        sa.CheckConstraint(
            "kinds <@ ARRAY['due_digest', 'incident_clock', 'assignment']::text[]",
            name=op.f("ck_chat_destinations_kinds_known"),
        ),
        sa.CheckConstraint(
            "(scope = 'person') = (user_id IS NOT NULL AND external_user_id IS NOT NULL)",
            name=op.f("ck_chat_destinations_person_named"),
        ),
        sa.CheckConstraint(
            "scope = 'person' OR conversation_id IS NOT NULL",
            name=op.f("ck_chat_destinations_channel_has_conversation"),
        ),
        sa.CheckConstraint(
            "removed_at IS NULL OR credential IS NULL",
            name=op.f("ck_chat_destinations_credential_erased"),
        ),
        *_tenant("chat_destinations"),
    )
    for name, columns, scope in (
        # Slack gives a channel shared between two workspaces one id: each connects it for itself.
        ("channel", ["workspace_id", "conversation_id"], "channel"),
        ("person", ["user_id"], "person"),
    ):
        op.create_index(
            f"uq_chat_destinations_{name}",
            "chat_destinations",
            ["organization_id", "platform", *columns],
            unique=True,
            postgresql_where=sa.column("removed_at").is_(None) & (sa.column("scope") == scope),
        )
    op.create_index(
        "uq_chat_destinations_account",
        "chat_destinations",
        ["organization_id", "platform", "workspace_id", "external_user_id"],
        unique=True,
        postgresql_where=sa.text("scope = 'person' AND removed_at IS NULL"),
    )
    op.create_table(
        "chat_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("destination_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("dedupe_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        _at("next_attempt_at", server_default=now, nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        _at("created_at", server_default=now, nullable=False),
        _at("finished_at", nullable=True),
        sa.CheckConstraint(
            "kind IN ('due_digest', 'incident_clock', 'assignment', 'test')",
            name=op.f("ck_chat_deliveries_kind"),
        ),
        sa.CheckConstraint(
            "char_length(dedupe_key) BETWEEN 1 AND 2000",
            name=op.f("ck_chat_deliveries_dedupe_key_length"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'cancelled')",
            name=op.f("ck_chat_deliveries_status"),
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (next_attempt_at IS NOT NULL)",
            name=op.f("ck_chat_deliveries_next_while_pending"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "destination_id"],
            ["chat_destinations.organization_id", "chat_destinations.id"],
            name="fk_chat_deliveries_destination",
            ondelete="RESTRICT",
        ),
        *_tenant("chat_deliveries"),
        sa.UniqueConstraint(
            "organization_id",
            "destination_id",
            "kind",
            "dedupe_key",
            name=op.f("uq_chat_deliveries_organization_id_destination_id_kind__2248"),
        ),
    )
    op.create_index(
        "ix_chat_deliveries_organization_id_destination_id_created_at",
        "chat_deliveries",
        ["organization_id", "destination_id", "created_at"],
    )
    op.create_table(
        "chat_acknowledgements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        _at("acknowledged_at", server_default=now, nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "delivery_id"],
            ["chat_deliveries.organization_id", "chat_deliveries.id"],
            name="fk_chat_acknowledgements_delivery",
            ondelete="RESTRICT",
        ),
        *_tenant("chat_acknowledgements"),
        sa.UniqueConstraint(
            "organization_id",
            "delivery_id",
            "user_id",
            name=op.f("uq_chat_acknowledgements_organization_id_delivery_id_user_id"),
        ),
    )
    for table, privileges in (
        ("chat_destinations", ("SELECT", "INSERT", "UPDATE")),
        ("chat_deliveries", ("SELECT", "INSERT", "UPDATE")),
        ("chat_acknowledgements", ("SELECT", "INSERT")),
    ):
        op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, *privileges))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
