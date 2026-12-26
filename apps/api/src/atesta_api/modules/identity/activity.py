"""Organization activity (insights spec): who did what, from the audit log.

Admins and owners only. Returns action, target, actor email and time, never event metadata.
"""

import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from atesta_core.dates import MADRID, local_day
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atesta_api.modules.identity.deps import Member, require_role
from atesta_api.modules.identity.models import Membership, Role, User
from atesta_api.modules.identity.org_profile import authors, outgoing_language
from atesta_api.platform.audit import AuditEvent
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language, words

router = APIRouter(prefix="/orgs/{org_id}/activity")  # mounted under /v1 by routes.py
LATEST = 50
PERIODS = (30, 90)


class DayCount(BaseModel):
    day: date
    count: int


class ActivityEvent(BaseModel):
    occurred_at: datetime
    actor_email: str | None  # None for system events or a user no longer in the org
    # `atesta`: an operator action, shown as the Atesta team, never naming the staff member.
    actor_kind: Literal["member", "system", "atesta"]
    action: str
    target_type: str
    target_id: str


class Activity(BaseModel):
    days: int
    daily: list[DayCount]
    events: list[ActivityEvent]


def is_member(session: Session, organization_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Whether the user belongs to the organization (for other modules, through api.py)."""
    return (
        session.scalar(
            select(Membership.user_id).where(
                Membership.organization_id == organization_id, Membership.user_id == user_id
            )
        )
        is not None
    )


def can_contribute(session: Session, organization_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Whether the user belongs to the organization with a role that writes: not an auditor."""
    role = session.scalar(
        select(Membership.role).where(
            Membership.organization_id == organization_id, Membership.user_id == user_id
        )
    )
    return role is not None and Role(role) is not Role.AUDITOR


def contributors(
    session: Session, organization_id: uuid.UUID, user_ids: Iterable[uuid.UUID]
) -> set[uuid.UUID]:
    """Those who can still do work in the organization: neither gone nor an auditor."""
    asked = set(user_ids)
    if not asked:
        return set()
    return set(
        session.scalars(
            select(Membership.user_id).where(
                Membership.organization_id == organization_id,
                Membership.user_id.in_(asked),
                Membership.role != Role.AUDITOR.value,
            )
        )
    )


def signer(
    session: Session, organization_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[str, Language]:
    """Who a record is written in the name of, and the language of what the organization shows
    outside: an auditor reads the record in its dossier (english-only spec). By name and role, as
    the dossier names everyone, and never by email."""
    lang = outgoing_language(session, organization_id)
    person = authors(session, organization_id, [user_id])[user_id]
    if person.role is None:
        raise LookupError("whoever records something is a member")
    role = words(lang, f"people.{person.role.value}")
    text = words(lang, "people.named" if person.name else "people.unnamed")
    return text.format(name=person.name, role=role), lang


def current_emails(session: Session, user_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Emails of those who are still members. Row-level security hides a person who left, so they
    are absent here: a record names them as someone no longer in the organization."""
    rows = session.execute(select(User.id, User.email).where(User.id.in_(set(user_ids))))
    return {row.id: str(row.email) for row in rows}


def _actor_kind(event: AuditEvent) -> Literal["member", "system", "atesta"]:
    if event.action.startswith("operator."):
        return "atesta"
    return "system" if event.actor_user_id is None else "member"


def chart_days(since: datetime, now: datetime) -> list[date]:
    """One bar per day in Spain, today included: a clock change can add or take one."""
    first = local_day(since)
    return [first + timedelta(days=i) for i in range((local_day(now) - first).days + 1)]


@router.get("")
def read_activity(
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
    days: Annotated[int, Query()] = 30,
) -> Activity:
    # A query string arrives as text, so the allowed periods are checked here, not as a Literal.
    if days not in PERIODS:
        raise HTTPException(422, detail={"code": "identity.period_invalid"})
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    where = (AuditEvent.organization_id == member.organization_id, AuditEvent.occurred_at >= since)
    local = func.date_trunc("day", func.timezone(MADRID.key, AuditEvent.occurred_at))
    counts = {
        d.date(): n
        for d, n in session.execute(select(local, func.count()).where(*where).group_by(local)).all()
    }
    daily = [DayCount(day=day, count=counts.get(day, 0)) for day in chart_days(since, now)]
    members = (
        select(Membership.user_id, User.email)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == member.organization_id)
        .subquery()
    )
    rows = session.execute(
        select(AuditEvent, members.c.email)
        .outerjoin(members, members.c.user_id == AuditEvent.actor_user_id)
        .where(*where)
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .limit(LATEST)
    ).all()
    events = [
        ActivityEvent(
            occurred_at=event.occurred_at,
            actor_email=email,
            actor_kind=_actor_kind(event),
            action=event.action,
            target_type=event.target_type,
            target_id=event.target_id,
        )
        for event, email in rows
    ]
    return Activity(days=days, daily=daily, events=events)
