"""Which channels and people are told what, and what happens to each message (chat-notices spec).

- **Queue:** the daily job, the clock job and the assignment job write one delivery per destination
  that asked for that type. The key makes a repeated job write nothing.
- **Deliver:** the worker opens a delivery (`open_delivery`), composes its text from current data,
  posts it with no transaction open and records the outcome (`finish_delivery`).
- At least once: a worker that dies between the two leaves the delivery pending until its lease
  ends, and the message is sent again.
"""

import json
import random
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from atesta_core.dates import local_day
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import (
    OrganizationProfile,
    Role,
    is_suspended,
    organization_profile,
    recipients,
)
from atesta_api.modules.notifications.chat_config import ChatConfig, chat_config, set_chat_config
from atesta_api.modules.notifications.chat_http import ChatOutcome
from atesta_api.modules.notifications.chat_seal import SealError
from atesta_api.modules.notifications.chat_text import (
    ACK_ACTION,
    ChatNotice,
    slack_message,
    teams_activity,
    teams_card,
    teams_with_ack,
    teams_with_assign,
)
from atesta_api.modules.notifications.clocks import IncidentClocks, notices_due
from atesta_api.modules.notifications.digest import DueItem, week_key
from atesta_api.modules.notifications.events import CHAT_PAUSED, queue_event
from atesta_api.modules.notifications.models import ChatDelivery, ChatDestination
from atesta_api.modules.notifications.texts import text
from atesta_api.platform.audit import AuditEvent, on_record, record
from atesta_api.platform.queue import defer

DELIVER_TASK = "atesta:deliver_chat"
ASSIGNED_TASK = "atesta:notify_assigned"
QUEUE = "notifications"
PRIORITY = -10  # as webhooks: a slow platform never holds up a scan or an email
RETRIES = (60, 300, 1800, 7200, 14400)  # seconds before each retry; a random tenth more
LEASE = timedelta(minutes=5)  # an attempt lasts seconds; past this its worker has died
ASSIGNED_WAIT = 120  # seconds: what is assigned together is told together
SETTLED = timedelta(seconds=30)  # an assignment this old is committed: a request takes less
CHANNEL_KINDS = ("due_digest", "incident_clock", "weekly_summary")
PERSON_KINDS = ("due_digest", "incident_clock", "assignment")
MANAGERS = frozenset({Role.OWNER, Role.ADMIN})
CONTRIBUTORS = MANAGERS | {Role.MEMBER}
ASSIGNED = "requirement.assigned"
NEVER_ARRIVED = ("failed", "cancelled")


def configure_chat(config: ChatConfig | None) -> None:
    """Once per process, the API and the worker alike: without it nothing is queued or sent."""
    set_chat_config(config)
    on_record(hear_assignment)


# --- queue --------------------------------------------------------------------------------------


def active(
    session: Session,
    organization_id: uuid.UUID,
    *,
    kind: str | None = None,
    scope: str | None = None,
    paused: bool = False,
) -> list[ChatDestination]:
    """Those that can be written to; `paused` adds the ones that could not be, first in the list."""
    where = [
        ChatDestination.organization_id == organization_id,
        ChatDestination.removed_at.is_(None),
    ]
    if not paused:
        where.append(ChatDestination.paused_at.is_(None))
    if kind is not None:
        where.append(ChatDestination.kinds.contains([kind]))
    if scope is not None:
        where.append(ChatDestination.scope == scope)
    order = (ChatDestination.paused_at.is_(None), ChatDestination.created_at, ChatDestination.id)
    return list(session.scalars(select(ChatDestination).where(*where).order_by(*order)))


def queue_message(
    session: Session, destination: ChatDestination, kind: str, dedupe_key: str
) -> uuid.UUID | None:
    """None when this destination already has this message. One that never arrived starts again."""
    unsent = {"status": "pending", "attempts": 0, "next_attempt_at": func.now()}
    delivery_id = session.scalar(
        pg_insert(ChatDelivery)
        .values(
            id=uuid.uuid4(),
            organization_id=destination.organization_id,
            destination_id=destination.id,
            kind=kind,
            dedupe_key=dedupe_key,
        )
        .on_conflict_do_update(
            index_elements=["organization_id", "destination_id", "kind", "dedupe_key"],
            set_={**unsent, "last_error": None, "finished_at": None},
            where=ChatDelivery.status.in_(NEVER_ARRIVED),
        )
        .returning(ChatDelivery.id)
    )
    if delivery_id is not None:
        _defer(session, destination.organization_id, delivery_id)
    return delivery_id


def _defer(
    session: Session, organization_id: uuid.UUID, delivery_id: uuid.UUID, seconds: int | None = None
) -> None:
    defer(
        session,
        DELIVER_TASK,
        queue=QUEUE,
        priority=PRIORITY,
        schedule_in_seconds=seconds,
        organization_id=str(organization_id),
        delivery_id=str(delivery_id),
    )


def _roles(session: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, Role]:
    return {p.user_id: p.role for p in recipients(session, organization_id, CONTRIBUTORS)}


def due_for(
    items: Sequence[DueItem], user_id: uuid.UUID | None, role: Role | None
) -> list[DueItem]:
    """As the email digest: a channel, an owner and an admin see every item, a member their own."""
    if user_id is None or role in MANAGERS:
        return list(items)
    return [i for i in items if i.owner_user_id == user_id]


def queue_due_chat(
    session: Session, organization_id: uuid.UUID, items: Sequence[DueItem], *, now: datetime
) -> None:
    if chat_config() is None or not items:
        return
    roles = _roles(session, organization_id)
    for destination in active(session, organization_id, kind="due_digest"):
        role = roles.get(destination.user_id) if destination.user_id else None
        if destination.user_id is not None and role is None:
            continue  # no longer in the organization, or an auditor now
        if due_for(items, destination.user_id, role):
            queue_message(session, destination, "due_digest", local_day(now).isoformat())


def queue_weekly_chat(session: Session, organization_id: uuid.UUID, *, now: datetime) -> None:
    """The week's summary, once per channel that asked for it (chat-desk spec)."""
    if chat_config() is None:
        return
    for destination in active(session, organization_id, kind="weekly_summary", scope="channel"):
        queue_message(session, destination, "weekly_summary", week_key(local_day(now)))


def queue_clock_chat(
    session: Session, organization_id: uuid.UUID, incident: IncidentClocks, *, now: datetime
) -> None:
    """What an incident starts together is one message, not one for each clock."""
    if chat_config() is None or incident.closed:
        return
    owed = owed_notices(incident, now)
    # One run at a time for an incident: each reads what the one before told.
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"{incident.incident_id}"))))
    roles = _roles(session, organization_id)
    for destination in active(session, organization_id, kind="incident_clock"):
        if destination.user_id is None or roles.get(destination.user_id) in MANAGERS:
            new = owed - _told(session, destination, incident.incident_id)
            if new:
                pairs = json.dumps(sorted(new), separators=(",", ":"))
                key = f"{incident.incident_id}:{pairs}"
                queue_message(session, destination, "incident_clock", key)


def owed_notices(incident: IncidentClocks, now: datetime) -> set[tuple[str, str]]:
    """Each clock and milestone to tell now: (ref, milestone)."""
    return {
        (clock.timing.ref, notice)
        for clock in incident.clocks
        for notice in notices_due(clock.timing, state=clock.state, now=now)
    }


def read_clock_key(key: str) -> tuple[uuid.UUID, set[tuple[str, str]]]:
    incident_id, _, pairs = key.partition(":")
    return uuid.UUID(incident_id), {(ref, notice) for ref, notice in json.loads(pairs)}


def _told(
    session: Session, destination: ChatDestination, incident_id: uuid.UUID
) -> set[tuple[str, str]]:
    keys = session.scalars(
        select(ChatDelivery.dedupe_key).where(
            ChatDelivery.organization_id == destination.organization_id,
            ChatDelivery.destination_id == destination.id,
            ChatDelivery.kind == "incident_clock",
            ChatDelivery.status.not_in(NEVER_ARRIVED),
            ChatDelivery.dedupe_key.startswith(f"{incident_id}:"),
        )
    )
    return {pair for key in keys for pair in read_clock_key(key)[1]}


def hear_assignment(session: Session, event: AuditEvent) -> None:
    """The audit log's listener: one job for all that is assigned in the next two minutes."""
    if chat_config() is None or event.action != ASSIGNED or not event.details.get("has_owner"):
        return
    if active(session, event.organization_id, kind="assignment", scope="person"):
        defer_assigned(session, event.organization_id)


def defer_assigned(session: Session, organization_id: uuid.UUID) -> None:
    try:
        with session.begin_nested():  # a refused insert must not abort the caller's transaction
            defer(
                session,
                ASSIGNED_TASK,
                queue=QUEUE,
                queueing_lock=f"assigned:{organization_id}",
                schedule_in_seconds=ASSIGNED_WAIT,
                organization_id=str(organization_id),
            )
    except AlreadyEnqueued:
        return


def assignment_windows(
    session: Session, organization_id: uuid.UUID, *, now: datetime
) -> list[tuple[ChatDestination, datetime, datetime]]:
    """For each linked person who asked, what was assigned since they were last told."""
    until = now - SETTLED
    return [
        (d, d.assigned_through, until)
        for d in active(session, organization_id, kind="assignment", scope="person")
        if d.assigned_through < until
    ]


def queue_assigned_chat(
    session: Session, destination: ChatDestination, since: datetime, until: datetime, found: bool
) -> None:
    if found:
        key = f"{since.astimezone(UTC).isoformat()}/{until.astimezone(UTC).isoformat()}"
        queue_message(session, destination, "assignment", key)
    destination.assigned_through = until


# --- deliver ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChatWork:
    """One delivery to compose now. The worker reads the facts its kind and key ask for."""

    organization_id: uuid.UUID
    delivery_id: uuid.UUID
    kind: str
    key: str
    user_id: uuid.UUID | None  # None for a channel
    role: Role | None
    profile: OrganizationProfile


@dataclass(frozen=True, slots=True)
class ChatRequest:
    """Everything needed to post with no transaction open. Its repr shows nothing."""

    platform: str
    message: dict[str, object]
    channel_url: str | None = None  # Slack's webhook for the channel
    token: str | None = None
    service_url: str | None = None
    workspace_id: str = ""
    conversation_id: str | None = None
    person: str | None = None

    def __repr__(self) -> str:
        return f"ChatRequest({self.platform})"


def _locked(
    session: Session, organization_id: uuid.UUID, delivery_id: uuid.UUID
) -> tuple[ChatDelivery, ChatDestination] | None:
    delivery = session.scalar(
        select(ChatDelivery)
        .where(ChatDelivery.organization_id == organization_id, ChatDelivery.id == delivery_id)
        .with_for_update()
    )
    if delivery is None:
        return None
    destination = session.scalar(
        select(ChatDestination).where(
            ChatDestination.organization_id == organization_id,
            ChatDestination.id == delivery.destination_id,
        )
    )
    return None if destination is None else (delivery, destination)


def _readers(kind: str) -> frozenset[Role]:
    """Checked again on sending: a message can wait for hours, and a role can change meanwhile."""
    return MANAGERS if kind == "incident_clock" else CONTRIBUTORS


def _end(delivery: ChatDelivery, status: str, now: datetime) -> None:
    delivery.status, delivery.next_attempt_at, delivery.finished_at = status, None, now


def open_delivery(
    session: Session, organization_id: uuid.UUID, delivery_id: uuid.UUID, *, now: datetime
) -> ChatWork | None:
    """The delivery to send now, or None: already ended, cancelled here, or not due yet."""
    found = _locked(session, organization_id, delivery_id)
    if found is None or found[0].status != "pending" or found[0].next_attempt_at is None:
        return None
    delivery, destination = found
    role = None
    if destination.user_id is not None:
        role = _roles(session, organization_id).get(destination.user_id)
    if (
        chat_config() is None
        or destination.paused_at is not None
        or destination.removed_at is not None
        or (destination.user_id is not None and role not in _readers(delivery.kind))
        or is_suspended(session, organization_id)
    ):
        _end(delivery, "cancelled", now)
        return None
    wait = (found[0].next_attempt_at - now).total_seconds()
    if wait > 0:  # a job retried after its worker died: wait for the lease to end
        _defer(session, organization_id, delivery_id, int(wait) + 1)
        return None
    delivery.attempts += 1
    delivery.next_attempt_at = now + LEASE
    return ChatWork(
        organization_id=organization_id,
        delivery_id=delivery_id,
        kind=delivery.kind,
        key=delivery.dedupe_key,
        user_id=destination.user_id,
        role=role,
        profile=organization_profile(session, organization_id),
    )


def credential_name(destination: ChatDestination) -> str:
    return f"credential:{destination.organization_id}:{destination.id}"


def slack_credential(config: ChatConfig, destination: ChatDestination) -> dict[str, str]:
    return config.seal.open(credential_name(destination), destination.credential or "")


def workspace_token(session: Session, config: ChatConfig, person: ChatDestination) -> str | None:
    """A person's direct message goes with the token of a channel of the same workspace. That the
    channel was archived does not stop it: Slack says whether the token still works."""
    for channel in reversed(active(session, person.organization_id, scope="channel", paused=True)):
        if channel.platform == "slack" and channel.workspace_id == person.workspace_id:
            try:
                return slack_credential(config, channel)["token"]
            except SealError:
                continue
    return None


def ack_token(config: ChatConfig, work: ChatWork, card: dict[str, object] | None = None) -> str:
    """The value of "Enterado". Teams does not send the card back, so its value holds the card."""
    payload: dict[str, object] = {"o": str(work.organization_id), "d": str(work.delivery_id)}
    if card is not None:
        payload["card"] = card
    return config.seal.seal(ACK_ACTION, payload)


def compose_request(
    session: Session, work: ChatWork, notice: ChatNotice | None, *, now: datetime
) -> ChatRequest | None:
    """None, and the delivery cancelled, when there is nothing left to say or nowhere to say it."""
    config = chat_config()
    found = _locked(session, work.organization_id, work.delivery_id)
    if config is None or found is None:
        return None
    delivery, destination = found
    request = None
    if notice is not None and destination.platform == "slack":
        request = _slack_request(session, config, work, destination, notice, now)
    elif notice is not None and config.teams is not None:
        card = teams_card(notice, config.web_base_url)
        if work.kind != "test":
            label = text(notice.locale, "chat.ack")
            if _assignable(work):
                card = teams_with_assign(card, notice.locale, work.organization_id)
            card = teams_with_ack(card, label, ack_token(config, work, card))
        request = ChatRequest(
            platform="teams",
            message=teams_activity(card, notice.title),
            service_url=destination.service_url,
            workspace_id=destination.workspace_id,
            conversation_id=destination.conversation_id,
            person=destination.external_address,
        )
    if request is None:
        _end(delivery, "cancelled", now)
    return request


def _assignable(work: ChatWork) -> bool:
    """What falls due can be given to somebody there: in a channel, where whoever presses is
    checked, and to an owner or admin."""
    return work.kind == "due_digest" and (work.user_id is None or work.role in MANAGERS)


def _slack_request(
    session: Session,
    config: ChatConfig,
    work: ChatWork,
    destination: ChatDestination,
    notice: ChatNotice,
    now: datetime,
) -> ChatRequest | None:
    ack = None if work.kind == "test" else ack_token(config, work)
    assign = work.organization_id if _assignable(work) else None
    message = slack_message(notice, config.web_base_url, ack, assign)
    if destination.scope == "channel":
        try:
            url = slack_credential(config, destination)["url"]
        except SealError:  # sealed with a key that is gone: only adding it again brings it back
            _pause(session, destination, now)
            return None
        return ChatRequest(platform="slack", message=message, channel_url=url)
    token = workspace_token(session, config, destination)
    if token is None:
        return None
    return ChatRequest(
        platform="slack", message=message, token=token, person=destination.external_user_id
    )


def send_chat(request: ChatRequest) -> ChatOutcome:
    config = chat_config()
    if config is None:
        return ChatOutcome("retry", "off")
    if request.platform == "slack":
        if request.channel_url is not None:
            return config.slack.post_to_channel(request.channel_url, request.message)
        return config.slack.post_to_person(
            request.token or "", request.person or "", request.message
        )
    if config.teams is None:
        return ChatOutcome("retry", "off")
    service, conversation = request.service_url or "", request.conversation_id
    opened = None
    if conversation is None:
        opened = config.teams.open_chat(service, request.workspace_id, request.person or "")
        if opened.conversation_id is None:
            return opened
        conversation = opened.conversation_id
    outcome = config.teams.post(service, conversation, request.message)
    if opened is None:
        return outcome
    return ChatOutcome(outcome.result, outcome.code, outcome.retry_after, conversation)


def finish_delivery(
    session: Session,
    organization_id: uuid.UUID,
    delivery_id: uuid.UUID,
    outcome: ChatOutcome,
    *,
    now: datetime,
) -> None:
    found = _locked(session, organization_id, delivery_id)
    if found is None or found[0].status != "pending":
        return
    delivery, destination = found
    if outcome.conversation_id is not None and destination.conversation_id is None:
        destination.conversation_id = outcome.conversation_id
    delivery.last_error = outcome.code
    if outcome.result == "sent":
        _end(delivery, "sent", now)
    elif outcome.result == "retry" and delivery.attempts <= len(RETRIES):
        base = max(RETRIES[delivery.attempts - 1], outcome.retry_after or 0)
        wait = base + random.randrange(base // 10 + 1)  # noqa: S311 - spreads retries
        delivery.next_attempt_at = now + timedelta(seconds=wait)
        _defer(session, organization_id, delivery_id, wait)
    else:
        _end(delivery, "failed", now)
        if outcome.result == "gone":
            _pause(session, destination, now)


def _pause(session: Session, destination: ChatDestination, now: datetime) -> None:
    """Its other pending messages cancel themselves when their jobs find it paused."""
    if destination.paused_at is not None or destination.removed_at is not None:
        return
    destination.paused_at = now
    event_id = record(
        session,
        organization_id=destination.organization_id,
        action=CHAT_PAUSED if destination.scope == "channel" else "chat.person_paused",
        target_type="chat",
        target_id=str(destination.id),
        metadata={"platform": destination.platform},
    )
    if destination.scope == "channel":
        queue_event(session, destination.organization_id, event_id, CHAT_PAUSED)
