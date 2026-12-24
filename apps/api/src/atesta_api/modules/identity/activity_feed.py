"""The activity log for an API key with activity:read (api-integrators spec, issue 579).

The rows an admin sees in Activity, with their id, so a SIEM can follow them. Never the event's
metadata. An event takes the time its transaction began, so a slower transaction can still place
one before a newer event: `after` holds back the last seconds rather than skip it.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import ColumnElement, select, tuple_
from sqlalchemy.orm import Session

from atesta_api.modules.identity.activity import ActivityEvent, _actor_kind
from atesta_api.modules.identity.api_tokens import ApiCaller, annotate_scopes, require_scope
from atesta_api.modules.identity.deps import error
from atesta_api.modules.identity.invitations import QueryFreeRoute
from atesta_api.modules.identity.models import Membership, User
from atesta_api.platform.audit import AuditEvent
from atesta_api.platform.db import DbSession

PAGE = 100
SETTLED = timedelta(seconds=30)

feed_router = APIRouter(prefix="/api/v1/activity", tags=["api-keys"], route_class=QueryFreeRoute)
ActivityReader = Annotated[ApiCaller, Depends(require_scope("activity:read"))]


class FeedEvent(ActivityEvent):
    id: uuid.UUID


def _events(
    session: Session, org: uuid.UUID, *where: ColumnElement[bool], oldest_first: bool = False
) -> list[FeedEvent]:
    members = (
        select(Membership.user_id, User.email)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == org)
        .subquery()
    )
    order = (AuditEvent.occurred_at, AuditEvent.id)
    rows = session.execute(
        select(AuditEvent, members.c.email)
        .outerjoin(members, members.c.user_id == AuditEvent.actor_user_id)
        .where(AuditEvent.organization_id == org, *where)
        .order_by(*(order if oldest_first else (c.desc() for c in order)))
        .limit(PAGE)
    ).all()
    return [
        FeedEvent(
            id=event.id,
            occurred_at=event.occurred_at,
            actor_email=email,
            actor_kind=_actor_kind(event),
            action=event.action,
            target_type=event.target_type,
            target_id=event.target_id,
        )
        for event, email in rows
    ]


def _position(session: Session, org: uuid.UUID, event_id: uuid.UUID) -> tuple[datetime, uuid.UUID]:
    at = session.scalar(
        select(AuditEvent.occurred_at).where(
            AuditEvent.organization_id == org, AuditEvent.id == event_id
        )
    )
    if at is None:
        raise error(404, "identity.activity_event_not_found")
    return at, event_id


@feed_router.get("")
def latest_activity(caller: ActivityReader, session: DbSession) -> list[FeedEvent]:
    """The latest 100 events, newest first."""
    return _events(session, caller.organization_id)


@feed_router.get("/after/{event_id}")
def activity_after(
    event_id: uuid.UUID, caller: ActivityReader, session: DbSession
) -> list[FeedEvent]:
    """Up to 100 events after one already read, oldest first."""
    org = caller.organization_id
    place = tuple_(AuditEvent.occurred_at, AuditEvent.id)
    return _events(
        session,
        org,
        place > _position(session, org, event_id),
        AuditEvent.occurred_at < datetime.now(UTC) - SETTLED,
        oldest_first=True,
    )


@feed_router.get("/before/{event_id}")
def activity_before(
    event_id: uuid.UUID, caller: ActivityReader, session: DbSession
) -> list[FeedEvent]:
    """Up to 100 events before one already read, newest first."""
    org = caller.organization_id
    place = tuple_(AuditEvent.occurred_at, AuditEvent.id)
    return _events(session, org, place < _position(session, org, event_id))


annotate_scopes(feed_router)
