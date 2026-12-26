"""Channels and personal chats in the app (chat-notices spec, issues 629 and 630).

Owners and admins manage channels. Each member manages their own link, and nobody else's. An API key
opens none of this.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import (
    CurrentCaller,
    Member,
    Role,
    recipients,
    require_role,
)
from atesta_api.modules.notifications.chat import (
    CHANNEL_KINDS,
    CONTRIBUTORS,
    MANAGERS,
    PERSON_KINDS,
    queue_message,
)
from atesta_api.modules.notifications.chat_config import ChatConfig, chat_config
from atesta_api.modules.notifications.chat_links import (
    MAX_CHANNELS,
    STATE,
    STATE_LIFETIME,
    ChatLink,
    ChatLinkError,
    Platform,
    Scope,
    connect_channel,
    connect_slack,
    kept,
    leaving,
    link_person,
    open_link,
    remove,
)
from atesta_api.modules.notifications.chat_seal import SealError
from atesta_api.modules.notifications.chat_slack import (
    SlackApp,
    SlackInstallError,
    SlackUnavailableError,
)
from atesta_api.modules.notifications.chat_slack_desk import slack_forget
from atesta_api.modules.notifications.models import (
    ChatAcknowledgement,
    ChatDelivery,
    ChatDestination,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

SHOWN = 20

router = APIRouter(prefix="/api/v1/orgs/{org_id}/chat", tags=["notifications"])
link_router = APIRouter(prefix="/api/v1", tags=["notifications"])
Admin = Annotated[Member, Depends(require_role(Role.ADMIN))]
Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]
type ChatKind = Literal["due_digest", "incident_clock", "weekly_summary", "assignment"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class ChatDestinationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    platform: Platform
    scope: Scope
    workspace_name: str
    label: str
    kinds: list[ChatKind]
    created_at: datetime
    paused_at: datetime | None


class ChatOut(BaseModel):
    slack: bool  # whether this platform can be connected here
    teams: bool
    teams_install_url: str | None
    limit: int
    channels: list[ChatDestinationOut]
    mine: list[ChatDestinationOut]


class SlackAuthorizeOut(BaseModel):
    url: str


class SlackReturnIn(BaseModel):
    code: str = Field(min_length=1, max_length=500)
    state: str = Field(min_length=1, max_length=2000)


class ChatLinkIn(BaseModel):
    link: str = Field(min_length=1, max_length=4000)


class ChatLinkOut(BaseModel):
    """What the page shows before anything is connected."""

    platform: Platform
    scope: Scope
    workspace_name: str
    label: str
    organization_id: uuid.UUID | None


class ChatKindsIn(BaseModel):
    kinds: list[ChatKind] = Field(max_length=len(PERSON_KINDS))


class ChatDeliveryOut(BaseModel):
    id: uuid.UUID
    kind: ChatKind | Literal["test"]
    created_at: datetime
    status: Literal["pending", "sent", "failed", "cancelled"]
    acknowledged_by: list[str]  # emails, in the order they pressed


def _config() -> ChatConfig:
    config = chat_config()
    if config is None:
        raise _error(409, "notifications.chat_off")
    return config


def _slack_app(config: ChatConfig) -> SlackApp:
    if config.slack_app is None:
        raise _error(409, "notifications.chat_off")
    return config.slack_app


def _destination(session: Session, member: Member, destination_id: uuid.UUID) -> ChatDestination:
    """A channel for owners and admins, or the member's own link; anything else does not exist."""
    found = session.scalar(
        select(ChatDestination).where(
            ChatDestination.organization_id == member.organization_id,
            ChatDestination.id == destination_id,
            ChatDestination.removed_at.is_(None),
        )
    )
    channel_manager = member.role in MANAGERS
    if found is None or not (
        channel_manager if found.scope == "channel" else found.user_id == member.user_id
    ):
        raise _error(404, "notifications.chat_not_found")
    return found


def _record(
    session: Session,
    member: Member,
    destination: ChatDestination,
    action: str,
    **more: str,
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="chat",
        target_id=str(destination.id),
        actor_user_id=member.user_id,
        metadata={"platform": destination.platform, **more},
    )


@router.get("")
def read_chat(member: Contributor, session: DbSession) -> ChatOut:
    config = chat_config()
    out = ChatDestinationOut.model_validate
    people = kept(session, member.organization_id, "person")
    return ChatOut(
        slack=config is not None and config.slack_app is not None,
        teams=config is not None and config.teams is not None,
        teams_install_url=config.teams_install_url if config else None,
        limit=MAX_CHANNELS,
        channels=[out(d) for d in kept(session, member.organization_id, "channel")],
        mine=[out(d) for d in people if d.user_id == member.user_id],
    )


@router.post("/slack/authorize")
def authorize_slack(member: Admin) -> SlackAuthorizeOut:
    """Slack's own page, where the admin picks the workspace and the channel."""
    config = _config()
    state = config.seal.seal(
        STATE,
        {"o": str(member.organization_id), "u": str(member.user_id)},
        now=datetime.now(UTC),
        lifetime=STATE_LIFETIME,
    )
    return SlackAuthorizeOut(url=config.slack.authorize_url(_slack_app(config), state))


@router.post("/slack", status_code=201)
def finish_slack(body: SlackReturnIn, member: Admin, session: DbSession) -> ChatDestinationOut:
    config = _config()
    app = _slack_app(config)
    try:
        state = config.seal.open(STATE, body.state, now=datetime.now(UTC))
    except SealError:
        raise _error(400, "notifications.chat_link_invalid") from None
    if state != {"o": str(member.organization_id), "u": str(member.user_id)}:
        raise _error(400, "notifications.chat_link_invalid")
    try:
        install = config.slack.install(app, body.code)
    except SlackInstallError:
        raise _error(400, "notifications.chat_refused") from None
    except SlackUnavailableError:
        raise _error(503, "notifications.chat_unavailable") from None
    try:
        found = connect_slack(
            session, config, member.organization_id, member.user_id, install, now=datetime.now(UTC)
        )
    except ChatLinkError as refused:
        raise _refused(refused) from None
    _record(session, member, found, "chat.channel_connected")
    return ChatDestinationOut.model_validate(found)


def _refused(error: ChatLinkError) -> HTTPException:
    known = {
        "notifications.chat_limit": _error(409, "notifications.chat_limit"),
        "notifications.chat_workspace_unknown": _error(409, "notifications.chat_workspace_unknown"),
        "notifications.chat_account_taken": _error(409, "notifications.chat_account_taken"),
    }
    return known[error.code]


def _opened(value: str) -> ChatLink:
    link = open_link(_config(), value, now=datetime.now(UTC))
    if link is None:
        raise _error(400, "notifications.chat_link_invalid")
    return link


@link_router.post("/chat/link")
def read_link(body: ChatLinkIn, caller: CurrentCaller) -> ChatLinkOut:
    """What a link would connect; changes nothing."""
    link = _opened(body.link)
    return ChatLinkOut(
        platform=link.platform,
        scope=link.scope,
        workspace_name=link.workspace_name,
        label=link.label,
        organization_id=uuid.UUID(link.organization_id) if link.organization_id else None,
    )


@router.post("/links", status_code=201)
def connect_link(
    body: ChatLinkIn, member: Contributor, session: DbSession, tasks: BackgroundTasks
) -> ChatDestinationOut:
    link = _opened(body.link)
    if link.organization_id not in (None, str(member.organization_id)):
        raise _error(400, "notifications.chat_link_invalid")
    if link.scope == "channel" and member.role not in MANAGERS:
        raise _error(403, "identity.forbidden")
    if link.scope == "person":  # it takes the place of the account linked before, if another
        old = [
            p
            for p in kept(session, member.organization_id, "person")
            if (p.user_id, p.platform) == (member.user_id, link.platform)
            and (p.workspace_id, p.external_user_id) != (link.workspace_id, link.external_user_id)
        ]
        slack_forget(session, _config(), old, tasks)
    connect = connect_channel if link.scope == "channel" else link_person
    try:
        found = connect(session, member.organization_id, member.user_id, link)
    except ChatLinkError as refused:
        raise _refused(refused) from None
    action = "chat.channel_connected" if link.scope == "channel" else "chat.person_linked"
    _record(session, member, found, action)
    return ChatDestinationOut.model_validate(found)


@router.put("/{destination_id}")
def change_kinds(
    destination_id: uuid.UUID, body: ChatKindsIn, member: Contributor, session: DbSession
) -> ChatDestinationOut:
    found = _destination(session, member, destination_id)
    offered = CHANNEL_KINDS if found.scope == "channel" else PERSON_KINDS
    if not set(body.kinds) <= set(offered):
        raise _error(409, "notifications.not_available")
    if "assignment" in body.kinds and "assignment" not in found.kinds:
        found.assigned_through = datetime.now(UTC)  # nothing from while it was off
    found.kinds = [k for k in offered if k in body.kinds]
    _record(session, member, found, "chat.kinds_changed", kinds=" ".join(found.kinds))
    return ChatDestinationOut.model_validate(found)


@router.delete("/{destination_id}", status_code=204)
def remove_destination(
    destination_id: uuid.UUID, member: Contributor, session: DbSession, tasks: BackgroundTasks
) -> Response:
    found = _destination(session, member, destination_id)
    if (config := chat_config()) is not None:
        slack_forget(session, config, [found, *leaving(session, found)], tasks)
    people = remove(session, found, now=datetime.now(UTC))
    action = "chat.channel_removed" if found.scope == "channel" else "chat.person_unlinked"
    _record(session, member, found, action)
    for person in people:
        _record(session, member, person, "chat.person_unlinked")
    return Response(status_code=204)


@router.post("/{destination_id}/test", status_code=202)
def send_test(
    destination_id: uuid.UUID, member: Contributor, session: DbSession
) -> ChatDestinationOut:
    """A test message; it also brings back a paused destination, which pauses again if it fails."""
    _config()
    found = _destination(session, member, destination_id)
    waiting = session.scalar(
        select(ChatDelivery.id)
        .where(
            ChatDelivery.organization_id == member.organization_id,
            ChatDelivery.destination_id == found.id,
            ChatDelivery.kind == "test",
            ChatDelivery.status == "pending",
        )
        .limit(1)
    )
    if waiting is not None:
        raise _error(409, "notifications.chat_pending")
    found.paused_at = None
    session.flush()
    queue_message(session, found, "test", str(uuid.uuid4()))
    return ChatDestinationOut.model_validate(found)


@router.get("/{destination_id}/deliveries")
def list_messages(
    destination_id: uuid.UUID, member: Contributor, session: DbSession
) -> list[ChatDeliveryOut]:
    """The latest 20, newest first, and who said they had seen each."""
    found = _destination(session, member, destination_id)
    rows = session.scalars(
        select(ChatDelivery)
        .where(
            ChatDelivery.organization_id == member.organization_id,
            ChatDelivery.destination_id == found.id,
        )
        .order_by(ChatDelivery.created_at.desc(), ChatDelivery.id)
        .limit(SHOWN)
    ).all()
    everyone = recipients(session, member.organization_id, CONTRIBUTORS, even_shut_out=True)
    emails = {p.user_id: p.email for p in everyone}
    seen: dict[uuid.UUID, list[str]] = {}
    for ack in session.scalars(
        select(ChatAcknowledgement)
        .where(
            ChatAcknowledgement.organization_id == member.organization_id,
            ChatAcknowledgement.delivery_id.in_([r.id for r in rows]),
        )
        .order_by(ChatAcknowledgement.acknowledged_at, ChatAcknowledgement.id)
    ):
        if ack.user_id in emails:  # somebody who left stays in the audit log only
            seen.setdefault(ack.delivery_id, []).append(emails[ack.user_id])
    return [
        ChatDeliveryOut(
            id=r.id,
            kind=r.kind,  # type: ignore[arg-type]  # held by the table's CHECK
            created_at=r.created_at,
            status=r.status,  # type: ignore[arg-type]  # held by the table's CHECK
            acknowledged_by=seen.get(r.id, []),
        )
        for r in rows
    ]
