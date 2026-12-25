"""Requests from Slack and Teams (chat-notices spec, Receiving requests; ADR-020).

No session: the platform's signature says who sends it, and a value Atesta sealed says which
organization and message it is about. Pressing "Enterado" records that a person saw a message and
changes nothing else (ADR-005). What a linked person can do besides is in chat_slack_desk.py and
chat_teams_desk.py. Nothing here logs a body, a name or an address (rule 2).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import parse_qs

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import (
    ContextReason,
    enter_org_context,
    is_suspended,
    organization_profile,
    recipients,
)
from atesta_api.modules.notifications.chat import CONTRIBUTORS
from atesta_api.modules.notifications.chat_config import ChatConfig, chat_config
from atesta_api.modules.notifications.chat_http import json_object, mapping
from atesta_api.modules.notifications.chat_links import ChatLink, Platform, seal_link, tidy
from atesta_api.modules.notifications.chat_seal import SealError
from atesta_api.modules.notifications.chat_slack_desk import (
    slack_command,
    slack_home_opened,
    slack_interaction,
    slack_link_button,
)
from atesta_api.modules.notifications.chat_teams import (
    TeamsClient,
    TeamsRequestError,
    TeamsUnavailableError,
)
from atesta_api.modules.notifications.chat_teams_desk import (
    MESSAGE_ACTIONS,
    conversation_of,
    locale_of,
    teams_desk_press,
    teams_message,
    teams_message_action,
    teams_person,
)
from atesta_api.modules.notifications.chat_text import (
    ACK_ACTION,
    CARD,
    CONNECT_VERB,
    acknowledged_line,
    slack_acknowledged,
    slack_private,
    teams_acknowledged,
    teams_activity,
    teams_private,
    teams_welcome,
    teams_with_ack,
)
from atesta_api.modules.notifications.models import (
    ChatAcknowledgement,
    ChatDelivery,
    ChatDestination,
)
from atesta_api.modules.notifications.texts import text
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale

MAX_BODY = 256 * 1024

router = APIRouter(prefix="/api/v1/chat", tags=["notifications"])


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


async def _raw_body(request: Request) -> bytes:
    """The exact bytes that were signed, up to a limit read before anything is parsed."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise _error(413, "notifications.chat_too_large")
    return bytes(body)


Body = Annotated[bytes, Depends(_raw_body)]


@dataclass(frozen=True, slots=True)
class Press:
    platform: Platform
    workspace_id: str
    conversation_id: str
    external_user_id: str
    value: str  # what the button carried


@dataclass(frozen=True, slots=True)
class Answer:
    locale: Locale
    names: tuple[str, ...] = ()  # who has acknowledged it, when it was recorded
    unlinked_in: uuid.UUID | None = None  # the organization a link would be for
    card: dict[str, Any] | None = None


def acknowledge(session: Session, config: ChatConfig, press: Press, *, now: datetime) -> Answer:
    """Record it, or say why not: with neither names nor an organization, it cannot be recorded."""
    refused = Answer("es")
    try:
        data = config.seal.open(ACK_ACTION, press.value)
        organization_id, delivery_id = uuid.UUID(data["o"]), uuid.UUID(data["d"])
    except (SealError, KeyError, ValueError):
        return refused
    enter_org_context(session, organization_id, ContextReason.CHAT_ACTION)
    destination = session.scalar(
        select(ChatDestination)
        .join(ChatDelivery, ChatDelivery.destination_id == ChatDestination.id)
        .where(
            ChatDelivery.organization_id == organization_id,
            ChatDelivery.id == delivery_id,
            ChatDestination.organization_id == organization_id,
            ChatDestination.platform == press.platform,
            ChatDestination.workspace_id == press.workspace_id,
            ChatDestination.removed_at.is_(None),
        )
    )
    if destination is None or is_suspended(session, organization_id):
        return refused
    locale = organization_profile(session, organization_id).locale
    refused = Answer(locale)
    if destination.scope == "channel":
        if destination.conversation_id != press.conversation_id:
            return refused
    elif destination.external_user_id != press.external_user_id:
        return refused
    user_id = session.scalar(
        select(ChatDestination.user_id).where(
            ChatDestination.organization_id == organization_id,
            ChatDestination.scope == "person",
            ChatDestination.platform == press.platform,
            ChatDestination.workspace_id == press.workspace_id,
            ChatDestination.external_user_id == press.external_user_id,
            ChatDestination.removed_at.is_(None),
        )
    )
    members = {p.user_id for p in recipients(session, organization_id, CONTRIBUTORS)}
    if user_id not in members:  # nobody linked it, or whoever did has left: it can be linked
        return Answer(locale, unlinked_in=organization_id)
    new = session.scalar(
        pg_insert(ChatAcknowledgement)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            delivery_id=delivery_id,
            user_id=user_id,
            acknowledged_at=now,
        )
        .on_conflict_do_nothing()
        .returning(ChatAcknowledgement.id)
    )
    if new is not None:
        record(
            session,
            organization_id=organization_id,
            action="notification.acknowledged",
            target_type="chat_message",
            target_id=str(delivery_id),
            actor_user_id=user_id,
            metadata={"platform": press.platform},
        )
    names = _names(session, organization_id, delivery_id, press.platform)
    return Answer(locale, names=names, card=data.get("card"))


def _names(
    session: Session, organization_id: uuid.UUID, delivery_id: uuid.UUID, platform: str
) -> tuple[str, ...]:
    """As each person is called in that platform."""
    return tuple(
        session.scalars(
            select(ChatDestination.label)
            .join(ChatAcknowledgement, ChatAcknowledgement.user_id == ChatDestination.user_id)
            .where(
                ChatAcknowledgement.organization_id == organization_id,
                ChatAcknowledgement.delivery_id == delivery_id,
                ChatDestination.organization_id == organization_id,
                ChatDestination.scope == "person",
                ChatDestination.platform == platform,
                ChatDestination.removed_at.is_(None),
            )
            .order_by(ChatAcknowledgement.acknowledged_at, ChatAcknowledgement.id)
        )
    )


# --- Slack ----------------------------------------------------------------------------------------


def _slack_request(request: Request, body: bytes, now: datetime) -> ChatConfig:
    config = chat_config()
    if config is None or config.slack_app is None:
        raise _error(503, "notifications.chat_off")
    if not config.slack_app.signed(request.headers, body, now):
        raise _error(401, "notifications.chat_signature")
    return config


def _form(body: bytes) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}


@router.post("/slack/actions")
def slack_action(
    request: Request, body: Body, session: DbSession, tasks: BackgroundTasks
) -> dict[str, Any]:
    """A button, a form or an action on a message. Slack waits 3 seconds for this answer; the
    message changes after it."""
    now = datetime.now(UTC)
    config = _slack_request(request, body, now)
    payload = json_object(_form(body).get("payload", "{}"))
    actions = payload.get("actions")
    pressed = [
        a
        for a in map(mapping, actions if isinstance(actions, list) else [])
        if a.get("action_id") == ACK_ACTION
    ]
    if payload.get("type") != "block_actions" or not pressed:
        return slack_interaction(session, config, payload, tasks, now=now)
    user, team = mapping(payload.get("user")), mapping(payload.get("team"))
    press = Press(
        platform="slack",
        workspace_id=str(team.get("id", "")),
        conversation_id=str(mapping(payload.get("channel")).get("id", "")),
        external_user_id=str(user.get("id", "")),
        value=str(pressed[0].get("value", "")),
    )
    answer = acknowledge(session, config, press, now=now)
    message = _slack_answer(config, press, answer, payload, now)
    tasks.add_task(config.slack.respond, str(payload.get("response_url", "")), message)
    return {}


@router.post("/slack/commands", response_model=None)
def slack_command_received(
    request: Request, body: Body, session: DbSession, tasks: BackgroundTasks
) -> Response | dict[str, Any]:
    """`/atesta`: only the person who typed it sees the answer."""
    now = datetime.now(UTC)
    config = _slack_request(request, body, now)
    answer = slack_command(session, config, _form(body), tasks, now=now)
    return Response(status_code=200) if answer is None else answer


@router.post("/slack/events")
def slack_event(
    request: Request, body: Body, session: DbSession, tasks: BackgroundTasks
) -> dict[str, str]:
    """Slack's check of this address, and somebody opening the app's Home tab. The app is
    subscribed to nothing that people write."""
    now = datetime.now(UTC)
    config = _slack_request(request, body, now)
    payload = json_object(body)
    if payload.get("type") == "url_verification":
        return {"challenge": str(payload.get("challenge", ""))[:200]}
    slack_home_opened(session, config, payload, tasks, now=now)
    return {}


def _slack_answer(
    config: ChatConfig, press: Press, answer: Answer, payload: Mapping[str, Any], now: datetime
) -> dict[str, Any]:
    locale = answer.locale
    if answer.unlinked_in is not None:
        button = slack_link_button(
            config, payload, locale, now=now, organization_id=str(answer.unlinked_in)
        )
        return slack_private(text(locale, "chat.link_first"), button)
    if not answer.names:
        return slack_private(text(locale, "chat.unavailable"))
    message = mapping(payload.get("message"))
    blocks = message.get("blocks")
    if not isinstance(blocks, list) or not blocks:  # not in Slack's documentation of the payload
        return slack_private(text(locale, "chat.recorded"))
    return {
        "replace_original": True,
        "text": str(message.get("text", "")),
        "blocks": slack_acknowledged(blocks, acknowledged_line(locale, answer.names)),
    }


# --- Teams ----------------------------------------------------------------------------------------


@router.post("/teams/activities")
def teams_activity_received(
    request: Request, body: Body, session: DbSession, tasks: BackgroundTasks
) -> dict[str, Any]:
    """The bot's address: it was added somewhere, somebody wrote to it, or pressed a button."""
    config, now = chat_config(), datetime.now(UTC)
    if config is None or config.teams is None:
        raise _error(503, "notifications.chat_off")
    activity = json_object(body)
    try:
        config.teams.verify(request.headers.get("authorization"), activity)
    except TeamsRequestError:
        raise _error(403, "notifications.chat_signature") from None
    except TeamsUnavailableError:
        raise _error(503, "notifications.chat_unavailable") from None
    kind, name = activity.get("type"), activity.get("name")
    if kind == "installationUpdate" and str(activity.get("action")).lower() == "add":
        tasks.add_task(_welcome, config.teams, activity)
    elif kind == "message":
        teams_message(session, config, config.teams, activity, tasks, now=now)
    elif kind == "invoke" and name in MESSAGE_ACTIONS:
        return teams_message_action(session, config, activity, now=now)
    elif kind == "invoke" and name == "adaptiveCard/action":
        card = _teams_press(config, config.teams, activity, session, tasks, now)
        return {"statusCode": 200, "type": CARD, "value": card}
    return {}


def _welcome(teams: TeamsClient, activity: Mapping[str, Any]) -> None:
    conversation, personal = conversation_of(activity)
    data = mapping(activity.get("channelData"))
    names = {
        "team": tidy(mapping(data.get("team")).get("name"), ""),
        "channel": tidy(mapping(data.get("channel")).get("name"), ""),
    }
    locale = locale_of(activity)
    card = teams_welcome(locale, personal=personal, names=names)
    summary = text(locale, "chat.welcome.title")
    teams.post(str(activity["serviceUrl"]), conversation, teams_activity(card, summary))


def _teams_press(  # noqa: PLR0913 - one press: where it came from and what answers it
    config: ChatConfig,
    teams: TeamsClient,
    activity: Mapping[str, Any],
    session: Session,
    tasks: BackgroundTasks,
    now: datetime,
) -> dict[str, Any]:
    action = mapping(mapping(activity.get("value")).get("action"))
    data = mapping(action.get("data"))
    conversation, personal = conversation_of(activity)
    service = str(activity["serviceUrl"])
    person = teams_person(activity)
    if person is None or not conversation:
        return teams_private(text(locale_of(activity), "chat.unavailable"))
    if (card := teams_desk_press(session, config, activity, person, now=now)) is not None:
        return card
    tenant, account = person.workspace_id, str(person.external_user_id)
    if action.get("verb") == CONNECT_VERB:
        locale = locale_of(activity)
        link = person
        if not personal:
            link = ChatLink(
                platform="teams",
                scope="channel",
                workspace_id=tenant,
                workspace_name=tidy(data.get("team"), "Microsoft Teams"),
                label=tidy(data.get("channel"), tidy(data.get("team"), "Microsoft Teams")),
                conversation_id=conversation,
                service_url=service,
            )
        button = (text(locale, "chat.connect"), seal_link(config, link, now=now))
        return teams_private(text(locale, "chat.connect_here"), button)
    value = str(data.get("ack", ""))
    press = Press("teams", tenant, conversation, account, value)
    answer = acknowledge(session, config, press, now=now)
    locale = answer.locale
    if answer.unlinked_in is not None:
        person = replace(person, organization_id=str(answer.unlinked_in))
        button = (text(locale, "chat.link_button"), seal_link(config, person, now=now))
        return teams_private(text(locale, "chat.link_first"), button)
    if not answer.names or answer.card is None:
        return teams_private(text(locale, "chat.unavailable"))
    line = acknowledged_line(locale, answer.names)
    updated = teams_acknowledged(teams_with_ack(answer.card, text(locale, "chat.ack"), value), line)
    message_id = activity.get("replyToId")
    if isinstance(message_id, str) and message_id:  # everybody else sees it once it is updated
        changed = teams_activity(updated, line)
        tasks.add_task(teams.update, service, conversation, message_id, changed)
    return updated
