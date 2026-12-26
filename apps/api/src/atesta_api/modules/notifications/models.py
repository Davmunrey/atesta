"""Preferences and the delivery log (notifications spec, PR 1; ADR-012 amendment 7)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from atesta_api.platform.db import Base, TenantMixin

OPTIONAL_SQL = (
    "kind IN ('control_worsened', 'scan_problem', 'work_assigned', 'auditor_question',"
    " 'employee_report', 'law_change', 'due_digest', 'weekly_summary', 'monthly_report')"
)
KIND_SQL = (
    "kind IN ('connection_alert', 'evidence_malware', 'incident_clock', 'control_worsened',"
    " 'scan_problem', 'work_assigned', 'auditor_question', 'employee_report',"
    " 'law_change', 'due_digest', 'weekly_summary', 'monthly_report', 'service_notice')"
)
SERVICE_NOTICE_KINDS_SQL = (
    "kind IN ('organization_suspended', 'organization_reactivated', 'export_requested',"
    " 'closure_started_by_operator', 'closure_cancelled_by_operator', 'support_answered')"
)


class NotificationPreference(TenantMixin, Base):
    """A person's choice for one optional type in one organization; no row means enabled."""

    __tablename__ = "notification_preferences"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", "user_id", "kind"),
        CheckConstraint(OPTIONAL_SQL, name="kind_optional"),
    )

    user_id: Mapped[uuid.UUID]  # users.id; no FK (ADR-008)
    kind: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NotificationDelivery(TenantMixin, Base):
    """One email to one person; the dedupe key makes a retried job send it once.

    No subject, body or address is stored (data minimization, rule 2).
    """

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "user_id", "kind", "dedupe_key"),
        CheckConstraint(KIND_SQL, name="kind"),
        CheckConstraint("status IN ('queued', 'sent', 'failed', 'suppressed')", name="status"),
        CheckConstraint("char_length(dedupe_key) BETWEEN 1 AND 200", name="dedupe_key_length"),
        CheckConstraint("(status = 'sent') = (sent_at IS NOT NULL)", name="sent_at_when_sent"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID]  # users.id; no FK (ADR-008)
    kind: Mapped[str] = mapped_column(Text)
    dedupe_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="queued")
    provider_message_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ServiceNotice(Base):
    """The service notice outbox (ADR-012 amendment 12): the operator service inserts, the worker
    sends. Ids and a kind only; no RLS and no organization foreign key, like the queue tables."""

    __tablename__ = "service_notices"
    __table_args__ = (
        CheckConstraint(SERVICE_NOTICE_KINDS_SQL, name="kind"),
        Index("ix_service_notices_pending", "created_at", postgresql_where=text("sent_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupportThread(TenantMixin, Base):
    """A conversation with the Atesta team (customer-experience spec, ADR-017 amendment 1). Its
    text and its state are its messages."""

    __tablename__ = "support_threads"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("page ~ '^/[a-z0-9/_-]{0,199}$'", name="page_is_a_path"),
        CheckConstraint("error_code ~ '^[a-z0-9_.]{1,100}$'", name="error_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    page: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    opened_by: Mapped[uuid.UUID]  # users.id; no FK (ADR-008)
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SupportMessage(TenantMixin, Base):
    """One turn. Append-only; the latest says who the conversation waits for. Only the operator's
    role can add an answer, and an answer has no author: the team signs as Atesta."""

    __tablename__ = "support_messages"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "thread_id"],
            ["support_threads.organization_id", "support_threads.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("turn IN ('question', 'answer', 'solved')", name="turn"),
        CheckConstraint(
            "char_length(body) <= 4000 AND (turn = 'solved' OR char_length(body) > 0)",
            name="body",
        ),
        CheckConstraint("(turn = 'answer') = (written_by IS NULL)", name="author"),
        Index("ix_support_messages_latest", "organization_id", "thread_id", "written_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID]
    turn: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, server_default="")
    written_by: Mapped[uuid.UUID | None]
    written_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class WebhookEndpoint(TenantMixin, Base):
    """An address the customer chose to be told of changes (api-integrators spec, ADR-018). It
    holds no secret: that is derived from the id and secret_version."""

    __tablename__ = "webhook_endpoints"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("url ~ '^https://' AND length(url) <= 2000", name="url_https"),
        CheckConstraint("length(btrim(description)) BETWEEN 1 AND 100", name="description_length"),
        CheckConstraint("cardinality(events) >= 1", name="events_chosen"),
        CheckConstraint("secret_version >= 1", name="secret_version"),
        CheckConstraint("paused_reason IN ('gone', 'failing')", name="paused_reason"),
        CheckConstraint("(paused_at IS NULL) = (paused_reason IS NULL)", name="paused_together"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    url: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    events: Mapped[list[str]] = mapped_column(ARRAY(Text))
    secret_version: Mapped[int] = mapped_column(Integer, server_default="1")
    # Until then notices also carry the signature of the version before (rotation).
    previous_secret_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID]  # users.id; no FK (ADR-008)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    failing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_reason: Mapped[str | None] = mapped_column(Text)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebhookDelivery(TenantMixin, Base):
    """One notice to one address: ids, times and its state, never customer content (rule 2)."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "endpoint_id", "event_id"),
        ForeignKeyConstraint(
            ["organization_id", "endpoint_id"],
            ["webhook_endpoints.organization_id", "webhook_endpoints.id"],
            name="fk_webhook_deliveries_endpoint",
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('pending', 'delivered', 'failed', 'cancelled')", name="status"),
        CheckConstraint(
            "(status = 'pending') = (next_attempt_at IS NOT NULL)", name="next_while_pending"
        ),
        Index(
            "ix_webhook_deliveries_organization_id_endpoint_id_created_at",
            "organization_id",
            "endpoint_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    endpoint_id: Mapped[uuid.UUID]
    event_id: Mapped[uuid.UUID]  # the audit event's id, or a new one for a test: `webhook-id`
    event_type: Mapped[str] = mapped_column(Text)
    object_type: Mapped[str] = mapped_column(Text)
    object_id: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_status_code: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatDestination(TenantMixin, Base):
    """A Slack or Teams channel, or one person's own chat, that receives notices (chat-notices
    spec, ADR-020). `credential` is what Slack gave, sealed; it is erased with the destination."""

    __tablename__ = "chat_destinations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("platform IN ('slack', 'teams')", name="platform"),
        CheckConstraint("scope IN ('channel', 'person')", name="scope"),
        CheckConstraint(
            "kinds <@ ARRAY['due_digest', 'incident_clock', 'weekly_summary', 'assignment']"
            "::text[]",
            name="kinds_known",
        ),
        CheckConstraint(
            "(scope = 'person') = (user_id IS NOT NULL AND external_user_id IS NOT NULL)",
            name="person_named",
        ),
        CheckConstraint(
            "scope = 'person' OR conversation_id IS NOT NULL", name="channel_has_conversation"
        ),
        CheckConstraint("removed_at IS NULL OR credential IS NULL", name="credential_erased"),
        Index(
            "uq_chat_destinations_channel",
            "organization_id",
            "platform",
            "workspace_id",
            "conversation_id",
            unique=True,
            postgresql_where=text("scope = 'channel' AND removed_at IS NULL"),
        ),
        Index(
            "uq_chat_destinations_person",
            "organization_id",
            "platform",
            "user_id",
            unique=True,
            postgresql_where=text("scope = 'person' AND removed_at IS NULL"),
        ),
        Index(
            "uq_chat_destinations_account",
            "organization_id",
            "platform",
            "workspace_id",
            "external_user_id",
            unique=True,
            postgresql_where=text("scope = 'person' AND removed_at IS NULL"),
        ),
        Index(  # policy chat_account_read, before the organization is known
            "ix_chat_destinations_account",
            "workspace_id",
            "external_user_id",
            postgresql_where=text("scope = 'person' AND removed_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    platform: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None]  # users.id; no FK (ADR-008)
    workspace_id: Mapped[str] = mapped_column(Text)  # a Slack team, or the customer's Entra tenant
    workspace_name: Mapped[str] = mapped_column(Text)
    conversation_id: Mapped[str | None] = mapped_column(Text)
    external_user_id: Mapped[str | None] = mapped_column(Text)
    external_address: Mapped[str | None] = mapped_column(Text)  # Teams: the person's id for the bot
    label: Mapped[str] = mapped_column(Text)
    service_url: Mapped[str | None] = mapped_column(Text)
    credential: Mapped[str | None] = mapped_column(Text)
    kinds: Mapped[list[str]] = mapped_column(ARRAY(Text))
    created_by: Mapped[uuid.UUID]  # users.id; no FK (ADR-008)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    assigned_through: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )  # assignments up to here were already told
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatDelivery(TenantMixin, Base):
    """One message to one destination: ids, times and a state. Its text is composed when sent."""

    __tablename__ = "chat_deliveries"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "destination_id", "kind", "dedupe_key"),
        ForeignKeyConstraint(
            ["organization_id", "destination_id"],
            ["chat_destinations.organization_id", "chat_destinations.id"],
            name="fk_chat_deliveries_destination",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "kind IN ('due_digest', 'incident_clock', 'weekly_summary', 'assignment', 'test')",
            name="kind",
        ),
        CheckConstraint("char_length(dedupe_key) BETWEEN 1 AND 2000", name="dedupe_key_length"),
        CheckConstraint("status IN ('pending', 'sent', 'failed', 'cancelled')", name="status"),
        CheckConstraint(
            "(status = 'pending') = (next_attempt_at IS NOT NULL)", name="next_while_pending"
        ),
        Index(
            "ix_chat_deliveries_organization_id_destination_id_created_at",
            "organization_id",
            "destination_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    destination_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    dedupe_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_error: Mapped[str | None] = mapped_column(Text)  # a code, never the platform's text
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatAcknowledgement(TenantMixin, Base):
    """A person pressed "Enterado" on a message. It says they saw it, and nothing else (ADR-005)."""

    __tablename__ = "chat_acknowledgements"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "delivery_id", "user_id"),
        ForeignKeyConstraint(
            ["organization_id", "delivery_id"],
            ["chat_deliveries.organization_id", "chat_deliveries.id"],
            name="fk_chat_acknowledgements_delivery",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    delivery_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]  # users.id; no FK (ADR-008)
    acknowledged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
