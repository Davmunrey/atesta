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

OPTIONAL_SQL = "kind IN ('scan_problem', 'auditor_question', 'due_digest', 'weekly_summary')"
KIND_SQL = (
    "kind IN ('connection_alert', 'evidence_malware', 'incident_clock', 'scan_problem',"
    " 'auditor_question', 'due_digest', 'weekly_summary', 'service_notice')"
)
SERVICE_NOTICE_KINDS_SQL = (
    "kind IN ('organization_suspended', 'organization_reactivated', 'export_requested',"
    " 'closure_started_by_operator')"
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
