"""Addresses for webhooks and their delivery log (api-integrators spec, part B; issue 580).

Owners and admins only, signed in: an API key can never add an address, so a leaked key cannot
arrange to keep being told. The secret appears in the answer that creates or rotates it.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import Member, Role, require_role
from atesta_api.modules.notifications.models import WebhookDelivery, WebhookEndpoint
from atesta_api.modules.notifications.webhook_send import WebhookKeys, checked_url
from atesta_api.modules.notifications.webhooks import (
    EVENT_TYPES,
    ROTATION,
    TEST_EVENT,
    EventType,
    host_of,
    probe_notice,
    queue_delivery,
    send_again,
    webhook_keys,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

MAX_ENDPOINTS = 5
SHOWN = 50

router = APIRouter(prefix="/api/v1/orgs/{org_id}/webhooks", tags=["notifications"])
Admin = Annotated[Member, Depends(require_role(Role.ADMIN))]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class WebhookIn(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    description: str = Field(min_length=1, max_length=100)
    events: list[EventType] = Field(min_length=1, max_length=len(EVENT_TYPES))

    @field_validator("url")
    @classmethod
    def reachable_by_name(cls, value: str) -> str:
        return checked_url(value.strip())

    @field_validator("description")
    @classmethod
    def tidy(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("the description is empty")
        return cleaned

    @field_validator("events")
    @classmethod
    def distinct(cls, value: list[EventType]) -> list[EventType]:
        if len(set(value)) != len(value):
            raise ValueError("an event is repeated")
        return sorted(value, key=EVENT_TYPES.index)


class WebhookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    url: str
    description: str
    events: list[EventType]
    created_at: datetime
    failing_since: datetime | None
    paused_at: datetime | None
    paused_reason: Literal["gone", "failing"] | None
    previous_secret_until: datetime | None


class Webhooks(BaseModel):
    enabled: bool  # False: Atesta has no webhook key, so nothing can be added or sent
    limit: int
    endpoints: list[WebhookOut]


class WebhookSecret(BaseModel):
    endpoint: WebhookOut
    secret: str  # shown once


class DeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    event_type: EventType | Literal["webhook.test"]
    occurred_at: datetime
    status: Literal["pending", "delivered", "failed", "cancelled"]
    attempts: int
    next_attempt_at: datetime | None
    last_status_code: int | None
    last_error: Literal["address", "connection", "tls", "timeout", "http_status"] | None
    finished_at: datetime | None


def _keys() -> WebhookKeys:
    keys = webhook_keys()
    if keys is None:
        raise _error(409, "notifications.webhooks_off")
    return keys


def _endpoint(session: Session, org: uuid.UUID, webhook_id: uuid.UUID) -> WebhookEndpoint:
    found = session.scalar(
        select(WebhookEndpoint)
        .where(
            WebhookEndpoint.organization_id == org,
            WebhookEndpoint.id == webhook_id,
            WebhookEndpoint.removed_at.is_(None),
        )
        .with_for_update()
    )
    if found is None:
        raise _error(404, "notifications.webhook_not_found")
    return found


def _record(session: Session, member: Member, endpoint: WebhookEndpoint, action: str) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="webhook",
        target_id=str(endpoint.id),
        actor_user_id=member.user_id,
        metadata={"host": host_of(endpoint.url), "events": " ".join(endpoint.events)},
    )


@router.get("")
def list_webhooks(member: Admin, session: DbSession) -> Webhooks:
    rows = session.scalars(
        select(WebhookEndpoint)
        .where(
            WebhookEndpoint.organization_id == member.organization_id,
            WebhookEndpoint.removed_at.is_(None),
        )
        .order_by(WebhookEndpoint.created_at, WebhookEndpoint.id)
    )
    return Webhooks(
        enabled=webhook_keys() is not None,
        limit=MAX_ENDPOINTS,
        endpoints=[WebhookOut.model_validate(row) for row in rows],
    )


@router.post("", status_code=201)
def create_webhook(body: WebhookIn, member: Admin, session: DbSession) -> WebhookSecret:
    keys = _keys()
    active = session.scalar(
        select(func.count()).where(
            WebhookEndpoint.organization_id == member.organization_id,
            WebhookEndpoint.removed_at.is_(None),
        )
    )
    if (active or 0) >= MAX_ENDPOINTS:
        raise _error(409, "notifications.webhook_limit")
    row = WebhookEndpoint(
        organization_id=member.organization_id,
        url=body.url,
        description=body.description,
        events=list(body.events),
        created_by=member.user_id,
    )
    session.add(row)
    session.flush()
    session.refresh(row)
    _record(session, member, row, "webhook.created")
    return WebhookSecret(
        endpoint=WebhookOut.model_validate(row), secret=keys.secret(row.id, row.secret_version)
    )


@router.delete("/{webhook_id}", status_code=204)
def remove_webhook(webhook_id: uuid.UUID, member: Admin, session: DbSession) -> Response:
    row = _endpoint(session, member.organization_id, webhook_id)
    row.removed_at = datetime.now(UTC)
    _record(session, member, row, "webhook.removed")
    return Response(status_code=204)


@router.post("/{webhook_id}/secret")
def rotate_secret(webhook_id: uuid.UUID, member: Admin, session: DbSession) -> WebhookSecret:
    """A new secret; for 24 hours notices carry the signatures of both."""
    keys = _keys()
    row = _endpoint(session, member.organization_id, webhook_id)
    now = datetime.now(UTC)
    if row.previous_secret_until is not None and row.previous_secret_until > now:
        raise _error(409, "notifications.webhook_rotating")  # a third secret would cut the first
    row.secret_version += 1
    row.previous_secret_until = now + ROTATION
    _record(session, member, row, "webhook.secret_rotated")
    return WebhookSecret(
        endpoint=WebhookOut.model_validate(row), secret=keys.secret(row.id, row.secret_version)
    )


@router.post("/{webhook_id}/resume")
def resume_webhook(webhook_id: uuid.UUID, member: Admin, session: DbSession) -> WebhookOut:
    row = _endpoint(session, member.organization_id, webhook_id)
    if row.paused_at is not None:
        row.paused_at = row.paused_reason = row.failing_since = None
        _record(session, member, row, "webhook.resumed")
    return WebhookOut.model_validate(row)


@router.post("/{webhook_id}/test", status_code=202)
def test_webhook(webhook_id: uuid.UUID, member: Admin, session: DbSession) -> DeliveryOut:
    """Queue a `webhook.test` notice; its result appears in the delivery log."""
    _keys()
    row = _endpoint(session, member.organization_id, webhook_id)
    if row.paused_at is not None:
        raise _error(409, "notifications.webhook_paused")
    waiting = session.scalar(
        select(WebhookDelivery.id)
        .where(
            WebhookDelivery.organization_id == member.organization_id,
            WebhookDelivery.endpoint_id == row.id,
            WebhookDelivery.event_type == TEST_EVENT,
            WebhookDelivery.status == "pending",
        )
        .limit(1)
    )
    if waiting is not None:
        raise _error(409, "notifications.webhook_pending")
    delivery = queue_delivery(session, probe_notice(row, datetime.now(UTC)))
    session.refresh(delivery)
    return DeliveryOut.model_validate(delivery)


@router.get("/{webhook_id}/deliveries")
def list_deliveries(webhook_id: uuid.UUID, member: Admin, session: DbSession) -> list[DeliveryOut]:
    """The latest 50, newest first."""
    row = _endpoint(session, member.organization_id, webhook_id)
    rows = session.scalars(
        select(WebhookDelivery)
        .where(
            WebhookDelivery.organization_id == member.organization_id,
            WebhookDelivery.endpoint_id == row.id,
        )
        .order_by(WebhookDelivery.created_at.desc(), WebhookDelivery.id)
        .limit(SHOWN)
    )
    return [DeliveryOut.model_validate(d) for d in rows]


@router.post("/{webhook_id}/deliveries/{delivery_id}/resend", status_code=202)
def resend(
    webhook_id: uuid.UUID, delivery_id: uuid.UUID, member: Admin, session: DbSession
) -> DeliveryOut:
    _keys()
    row = _endpoint(session, member.organization_id, webhook_id)
    if row.paused_at is not None:
        raise _error(409, "notifications.webhook_paused")
    delivery = session.scalar(
        select(WebhookDelivery).where(
            WebhookDelivery.organization_id == member.organization_id,
            WebhookDelivery.endpoint_id == row.id,
            WebhookDelivery.id == delivery_id,
        )
    )
    if delivery is None:
        raise _error(404, "notifications.webhook_not_found")
    if not send_again(session, delivery, datetime.now(UTC)):
        raise _error(409, "notifications.webhook_pending")
    session.refresh(delivery)
    return DeliveryOut.model_validate(delivery)
