"""Which changes are told to which address, and what happens to each notice (api-integrators
spec, part B; ADR-018).

- **Queue:** `publish` listens to the audit log in the transaction of the change. It writes one
  delivery per address that asked for the event, and defers its job.
- **Deliver:** the worker takes a delivery (`take_delivery`), posts it with no transaction open,
  and records the outcome (`finish_delivery`), which retries, ends it or pauses the address.
- At least once: a worker that dies between the two leaves the delivery pending until its lease
  ends, and it is sent again with the same id.
"""

import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, get_args
from urllib.parse import urlsplit

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import is_stopped
from atesta_api.modules.notifications.events import WEBHOOK_PAUSED, queue_event
from atesta_api.modules.notifications.models import WebhookDelivery, WebhookEndpoint
from atesta_api.modules.notifications.webhook_send import (
    WebhookKeys,
    WebhookOutcome,
    WebhookRequest,
    signed_request,
)
from atesta_api.platform.audit import AuditEvent, on_record, record
from atesta_api.platform.queue import defer

TASK = "atesta:deliver_webhook"
QUEUE = "webhooks"
PRIORITY = -10  # after every scan and email: a flood of notices delays only notices
# Seconds before each retry; a random tenth more spreads them.
RETRIES = (60, 300, 1800, 7200, 18000, 36000, 50400, 72000)
LEASE = timedelta(minutes=5)  # an attempt lasts seconds; past this its worker has died
ROTATION = timedelta(hours=24)
FAILING = timedelta(hours=48)

type EventType = Literal[
    "incident.created",
    "incident.updated",
    "incident.closed",
    "measure.assessed",
    "measure.assigned",
    "proposal.created",
    "proposal.decided",
    "evidence.recorded",
    "evidence.malware_found",
    "control.reviewed",
    "policy.approved",
    "access_review.created",
    "access_review.closed",
    "training.created",
    "training.closed",
    "scan.finished",
    "scan.failed",
    "connection.problem",
    "corrective_action.created",
    "corrective_action.closed",
]
EVENT_TYPES: tuple[str, ...] = get_args(EventType.__value__)
TEST_EVENT = "webhook.test"
# Audit codes are internal and may change; the names on the right are public and may not.
PUBLISHED: dict[str, EventType] = {
    "incident.created": "incident.created",
    "incident.note": "incident.updated",
    "incident.clock_met": "incident.updated",
    "incident.classified": "incident.updated",
    "incident.situation": "incident.updated",
    "incident.rated": "incident.updated",
    "incident.closed": "incident.closed",
    "requirement.assessed": "measure.assessed",
    "requirement.assigned": "measure.assigned",
    "assessment_proposal.created": "proposal.created",
    "assessment_proposal.confirmed": "proposal.decided",
    "assessment_proposal.rejected": "proposal.decided",
    "evidence.statement_recorded": "evidence.recorded",
    "evidence.ingested": "evidence.recorded",
    "evidence.file_uploaded": "evidence.recorded",
    "evidence.file_malware_found": "evidence.malware_found",
    "control.reviewed": "control.reviewed",
    "policy.approved": "policy.approved",
    "access_review.created": "access_review.created",
    "access_review.closed": "access_review.closed",
    "training.created": "training.created",
    "training.closed": "training.closed",
    "scan.succeeded": "scan.finished",
    "scan.partial": "scan.finished",
    "scan.failed": "scan.failed",
    "scan.blocked": "scan.failed",
    "connection.revoked": "connection.problem",
    "connection.over_privileged": "connection.problem",
    "corrective_action.created": "corrective_action.created",
    "corrective_action.closed": "corrective_action.closed",
}
_OBJECTS = {"requirement": "measure"}  # the public name where the audit log's differs

# Where a person reads what a notice is about; the organization's own page for the rest.
_PAGES = {
    "incident": "/app/incident?org={org}&id={id}",
    "corrective_action": "/app/plan?org={org}",
    "connection": "/app/connections?org={org}",
}

_keys: WebhookKeys | None = None
_web_base_url = ""


def configure_webhooks(keys: WebhookKeys | None, web_base_url: str = "") -> None:
    """Once per process, the API and the worker alike: without a key nothing is queued or sent.
    Without the web's address, notices carry no link."""
    global _keys, _web_base_url  # noqa: PLW0603 - process-wide settings, set at start-up
    _keys, _web_base_url = keys, web_base_url.rstrip("/")
    on_record(publish)


def webhook_keys() -> WebhookKeys | None:
    return _keys


def publish(session: Session, event: AuditEvent) -> None:
    """The audit log's listener: one delivery per active address that chose this event."""
    event_type = PUBLISHED.get(event.action)
    if _keys is None or event_type is None:
        return
    if event.target_type == "corrective_action" and not event.details.get("corrects"):
        return  # a general task, which corrects nothing (work-plan spec)
    endpoints = session.scalars(
        select(WebhookEndpoint.id).where(
            WebhookEndpoint.organization_id == event.organization_id,
            WebhookEndpoint.events.contains([event_type]),
            WebhookEndpoint.paused_at.is_(None),
            WebhookEndpoint.removed_at.is_(None),
        )
    ).all()
    for endpoint_id in endpoints:
        queue_delivery(
            session,
            WebhookDelivery(
                organization_id=event.organization_id,
                endpoint_id=endpoint_id,
                event_id=event.id,
                event_type=event_type,
                object_type=_OBJECTS.get(event.target_type, event.target_type),
                object_id=event.target_id,
                occurred_at=event.occurred_at,
            ),
        )


def queue_delivery(session: Session, delivery: WebhookDelivery) -> WebhookDelivery:
    session.add(delivery)
    session.flush()
    defer_delivery(session, delivery.organization_id, delivery.id)
    return delivery


def defer_delivery(
    session: Session, organization_id: uuid.UUID, delivery_id: uuid.UUID, seconds: int | None = None
) -> None:
    defer(
        session,
        TASK,
        queue=QUEUE,
        priority=PRIORITY,
        schedule_in_seconds=seconds,
        organization_id=str(organization_id),
        delivery_id=str(delivery_id),
    )


def notice_body(delivery: WebhookDelivery) -> bytes:
    """Ids only (ADR-018): the receiver reads the detail with its own key, and a person through
    the link, which holds the same ids and asks for a sign-in."""
    moment = delivery.occurred_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    data = {
        "object": delivery.object_type,
        "id": delivery.object_id,
        "organization_id": str(delivery.organization_id),
    }
    if _web_base_url:
        page = _PAGES.get(delivery.object_type, "/app/org?org={org}")
        path = page.format(org=delivery.organization_id, id=delivery.object_id)
        data["url"] = _web_base_url + path
    notice = {"type": delivery.event_type, "timestamp": moment, "data": data}
    return json.dumps(notice, separators=(",", ":")).encode()


def _locked(
    session: Session, organization_id: uuid.UUID, delivery_id: uuid.UUID
) -> tuple[WebhookDelivery, WebhookEndpoint] | None:
    """The address first, then its delivery: jobs of one address take turns on both."""
    endpoint = session.scalar(
        select(WebhookEndpoint)
        .join(WebhookDelivery, WebhookDelivery.endpoint_id == WebhookEndpoint.id)
        .where(
            WebhookDelivery.organization_id == organization_id,
            WebhookDelivery.id == delivery_id,
            WebhookEndpoint.organization_id == organization_id,
        )
        .with_for_update(of=WebhookEndpoint)
    )
    delivery = session.scalar(
        select(WebhookDelivery)
        .where(
            WebhookDelivery.organization_id == organization_id, WebhookDelivery.id == delivery_id
        )
        .with_for_update()
    )
    return None if endpoint is None or delivery is None else (delivery, endpoint)


def _end(delivery: WebhookDelivery, status: str, now: datetime) -> None:
    delivery.status, delivery.next_attempt_at, delivery.finished_at = status, None, now


def take_delivery(
    session: Session, organization_id: uuid.UUID, delivery_id: uuid.UUID, *, now: datetime
) -> WebhookRequest | None:
    """The request to send now, or None: already ended, cancelled here, or not due yet."""
    found = _locked(session, organization_id, delivery_id)
    if found is None or found[0].status != "pending" or found[0].next_attempt_at is None:
        return None
    delivery, endpoint = found
    if (
        _keys is None
        or endpoint.paused_at is not None
        or endpoint.removed_at is not None
        or is_stopped(session, organization_id)
    ):
        _end(delivery, "cancelled", now)
        return None
    wait = (found[0].next_attempt_at - now).total_seconds()
    if wait > 0:  # a job retried after its worker died: wait for the lease to end
        defer_delivery(session, organization_id, delivery_id, int(wait) + 1)
        return None
    delivery.attempts += 1
    delivery.next_attempt_at = now + LEASE
    versions = [endpoint.secret_version]
    if endpoint.previous_secret_until is not None and endpoint.previous_secret_until > now:
        versions.append(endpoint.secret_version - 1)
    return signed_request(
        _keys,
        endpoint.id,
        tuple(versions),
        url=endpoint.url,
        message_id=delivery.event_id,
        body=notice_body(delivery),
        now=now,
    )


def finish_delivery(
    session: Session,
    organization_id: uuid.UUID,
    delivery_id: uuid.UUID,
    outcome: WebhookOutcome,
    *,
    now: datetime,
) -> None:
    found = _locked(session, organization_id, delivery_id)
    if found is None or found[0].status != "pending":
        return
    delivery, endpoint = found
    delivery.last_status_code, delivery.last_error = outcome.status_code, outcome.error
    if outcome.error is None:
        _end(delivery, "delivered", now)
        endpoint.failing_since = None
        return
    endpoint.failing_since = endpoint.failing_since or now
    if outcome.status_code == 410:
        _end(delivery, "failed", now)
        _pause(session, endpoint, "gone", now)
    elif delivery.attempts > len(RETRIES):
        _end(delivery, "failed", now)
        if endpoint.failing_since <= now - FAILING:
            _pause(session, endpoint, "failing", now)
    else:
        base = RETRIES[delivery.attempts - 1]
        wait = base + random.randrange(base // 10 + 1)  # noqa: S311 - spreads retries
        delivery.next_attempt_at = now + timedelta(seconds=wait)
        defer_delivery(session, organization_id, delivery_id, wait)


def _pause(session: Session, endpoint: WebhookEndpoint, reason: str, now: datetime) -> None:
    """Pending notices cancel themselves when their jobs find the address paused."""
    if endpoint.paused_at is not None or endpoint.removed_at is not None:
        return
    endpoint.paused_at, endpoint.paused_reason = now, reason
    event_id = record(
        session,
        organization_id=endpoint.organization_id,
        action=WEBHOOK_PAUSED,
        target_type="webhook",
        target_id=str(endpoint.id),
        metadata={"host": host_of(endpoint.url), "reason": reason},
    )
    queue_event(session, endpoint.organization_id, event_id, WEBHOOK_PAUSED)


def host_of(url: str) -> str:
    """What may be written down of an address: its path and query can be a secret."""
    return urlsplit(url).hostname or ""


def probe_notice(endpoint: WebhookEndpoint, now: datetime) -> WebhookDelivery:
    return WebhookDelivery(
        organization_id=endpoint.organization_id,
        endpoint_id=endpoint.id,
        event_id=uuid.uuid4(),
        event_type=TEST_EVENT,
        object_type="webhook",
        object_id=str(endpoint.id),
        occurred_at=now,
    )


def send_again(session: Session, delivery: WebhookDelivery, now: datetime) -> bool:
    """A finished delivery starts over with the same id; False while one is still pending."""
    restarted = session.scalar(
        update(WebhookDelivery)
        .where(
            WebhookDelivery.organization_id == delivery.organization_id,
            WebhookDelivery.id == delivery.id,
            WebhookDelivery.status != "pending",
        )
        .values(status="pending", attempts=0, next_attempt_at=now, finished_at=None)
        .returning(WebhookDelivery.id)
    )
    if restarted is None:
        return False
    defer_delivery(session, delivery.organization_id, delivery.id)
    return True
