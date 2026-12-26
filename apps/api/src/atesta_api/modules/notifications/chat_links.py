"""Connecting a channel and linking a person (chat-notices spec, Connecting).

A link is a sealed value that a platform's signed request produced: which conversation or account it
is. Whoever opens it, signed in, decides to connect it to their organization.
"""

import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import Connection, func, select, update
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import recipients
from atesta_api.modules.notifications.chat import (
    CHANNEL_KINDS,
    CONTRIBUTORS,
    PERSON_KINDS,
    credential_name,
    slack_credential,
)
from atesta_api.modules.notifications.chat_config import ChatConfig
from atesta_api.modules.notifications.chat_seal import SealError
from atesta_api.modules.notifications.chat_slack import SlackInstall
from atesta_api.modules.notifications.models import ChatDestination
from atesta_api.platform.audit import record

LINK = "chat-link"
STATE = "slack-state"
LINK_LIFETIME = timedelta(hours=1)
STATE_LIFETIME = timedelta(minutes=15)
MAX_CHANNELS = 5
_NAME = 200  # characters kept of a name that comes from a platform

type Platform = Literal["slack", "teams"]
type Scope = Literal["channel", "person"]


class ChatLinkError(Exception):
    """`code` says why the destination cannot be connected."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class ChatLink:
    platform: Platform
    scope: Scope
    workspace_id: str
    workspace_name: str
    label: str
    conversation_id: str | None = None
    external_user_id: str | None = None
    external_address: str | None = None
    service_url: str | None = None
    organization_id: str | None = None  # known when it answers a message of that organization


def seal_link(config: ChatConfig, link: ChatLink, *, now: datetime) -> str:
    """The page that asks before connecting. The value goes in the fragment: no server logs it."""
    value = config.seal.seal(LINK, asdict(link), now=now, lifetime=LINK_LIFETIME)
    return f"{config.web_base_url}/app/chat#link={value}"


def open_link(config: ChatConfig, value: str, *, now: datetime) -> ChatLink | None:
    try:
        return ChatLink(**config.seal.open(LINK, value, now=now))
    except (SealError, TypeError):
        return None


def tidy(value: object, fallback: str) -> str:
    cleaned = " ".join(str(value).split())[:_NAME] if value else ""
    return cleaned or fallback


def _alone(session: Session, organization_id: uuid.UUID) -> None:
    """One change at a time to an organization's destinations: the limit and the keys hold."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"chat:{organization_id}"))))


def kept(session: Session, organization_id: uuid.UUID, scope: Scope) -> list[ChatDestination]:
    """Every destination not removed, paused ones included."""
    return list(
        session.scalars(
            select(ChatDestination)
            .where(
                ChatDestination.organization_id == organization_id,
                ChatDestination.scope == scope,
                ChatDestination.removed_at.is_(None),
            )
            .order_by(ChatDestination.created_at, ChatDestination.id)
        )
    )


def _in_workspace(
    rows: list[ChatDestination], platform: str, workspace: str
) -> list[ChatDestination]:
    return [d for d in rows if d.platform == platform and d.workspace_id == workspace]


def _channel(
    session: Session, organization_id: uuid.UUID, user_id: uuid.UUID, link: ChatLink
) -> ChatDestination:
    _alone(session, organization_id)
    channels = kept(session, organization_id, "channel")
    found = next(
        (
            d
            for d in _in_workspace(channels, link.platform, link.workspace_id)
            if d.conversation_id == link.conversation_id
        ),
        None,
    )
    if found is None:
        if len(channels) >= MAX_CHANNELS:
            raise ChatLinkError("notifications.chat_limit")
        found = ChatDestination(
            id=uuid.uuid4(),
            organization_id=organization_id,
            platform=link.platform,
            scope="channel",
            workspace_id=link.workspace_id,
            conversation_id=link.conversation_id,
            kinds=list(CHANNEL_KINDS),
            created_by=user_id,
        )
        session.add(found)
    found.workspace_name, found.label = link.workspace_name, link.label
    found.service_url, found.paused_at = link.service_url, None
    # The workspace works again, so do its people.
    for person in _in_workspace(
        kept(session, organization_id, "person"), link.platform, link.workspace_id
    ):
        person.paused_at = None
    return found


def connect_slack(
    session: Session,
    config: ChatConfig,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    install: SlackInstall,
    *,
    now: datetime,
) -> ChatDestination:
    link = ChatLink(
        platform="slack",
        scope="channel",
        workspace_id=install.workspace_id,
        workspace_name=tidy(install.workspace_name, "Slack"),
        label=tidy(install.channel_name, "Slack"),
        conversation_id=install.channel_id,
    )
    found = _channel(session, organization_id, user_id, link)
    others = _in_workspace(kept(session, organization_id, "channel"), "slack", link.workspace_id)
    # One token serves the workspace, and this is the latest: its other channels keep it too.
    for channel in {d.id: d for d in (*others, found)}.values():
        url = install.webhook_url
        if channel.id != found.id:
            try:
                url = slack_credential(config, channel)["url"]
            except SealError:  # its key is gone: it stays paused until somebody adds it again
                channel.paused_at = channel.paused_at or now
                continue
        channel.credential = config.seal.seal(
            credential_name(channel), {"url": url, "token": install.token}
        )
    session.flush()
    session.refresh(found)
    return found


def connect_channel(
    session: Session, organization_id: uuid.UUID, user_id: uuid.UUID, link: ChatLink
) -> ChatDestination:
    found = _channel(session, organization_id, user_id, link)
    session.flush()
    session.refresh(found)
    return found


def link_person(
    session: Session, organization_id: uuid.UUID, user_id: uuid.UUID, link: ChatLink
) -> ChatDestination:
    _alone(session, organization_id)
    channels = kept(session, organization_id, "channel")
    if not _in_workspace(channels, link.platform, link.workspace_id):
        raise ChatLinkError("notifications.chat_workspace_unknown")
    people = kept(session, organization_id, "person")
    members = {p.user_id for p in recipients(session, organization_id, CONTRIBUTORS)}
    for person in _in_workspace(people, link.platform, link.workspace_id):
        if person.external_user_id == link.external_user_id and person.user_id != user_id:
            if person.user_id in members:
                raise ChatLinkError("notifications.chat_account_taken")
            # Whoever linked it has left: the account is free again.
            person.removed_at = datetime.now(UTC)
            session.flush()
            record(
                session,
                organization_id=organization_id,
                action="chat.person_unlinked",
                target_type="chat",
                target_id=str(person.id),
                actor_user_id=user_id,
                metadata={"platform": person.platform},
            )
    found = next((p for p in people if p.user_id == user_id and p.platform == link.platform), None)
    if found is None:
        found = ChatDestination(
            id=uuid.uuid4(),
            organization_id=organization_id,
            platform=link.platform,
            scope="person",
            user_id=user_id,
            kinds=list(PERSON_KINDS),
            created_by=user_id,
        )
        session.add(found)
    same = (found.workspace_id, found.external_user_id) == (
        link.workspace_id,
        link.external_user_id,
    )
    found.workspace_id, found.external_user_id = link.workspace_id, str(link.external_user_id)
    found.workspace_name, found.label = link.workspace_name, link.label
    # A link made from a channel does not know the personal chat; keep the one already open.
    if link.conversation_id is not None or not same:
        found.conversation_id = link.conversation_id
    found.external_address, found.service_url = link.external_address, link.service_url
    found.paused_at = None
    session.flush()
    session.refresh(found)
    return found


def leaving(session: Session, destination: ChatDestination) -> list[ChatDestination]:
    """Who goes with it: without a channel in their workspace, people receive nothing."""
    if destination.scope == "person":
        return []
    organization_id = destination.organization_id
    where = (destination.platform, destination.workspace_id)
    channels = _in_workspace(kept(session, organization_id, "channel"), *where)
    if any(c.id != destination.id for c in channels):
        return []
    return _in_workspace(kept(session, organization_id, "person"), *where)


def remove(
    session: Session, destination: ChatDestination, *, now: datetime
) -> list[ChatDestination]:
    """The people who went with it."""
    _alone(session, destination.organization_id)
    people = leaving(session, destination)
    destination.removed_at, destination.credential = now, None
    for person in people:
        person.removed_at = now
    session.flush()
    return people


def forget_person(conn: Connection, user_id: uuid.UUID) -> None:
    """The Slack or Teams account of a person whose Atesta account is deleted, in every
    organization (account-deletion spec). As atesta_owner. The row stays for what was sent there."""
    conn.execute(
        update(ChatDestination)
        .where(ChatDestination.user_id == user_id, ChatDestination.external_user_id != "")
        .values(
            external_user_id="",
            external_address=None,
            conversation_id=None,
            label="",
            credential=None,
            removed_at=func.coalesce(ChatDestination.removed_at, func.now()),
        )
    )
