"""Which frameworks an organization follows, and when their audit is (home-goals spec).

A framework it does not follow leaves the home, Mi trabajo and the digests. Nothing recorded is
deleted and no score changes (ADR-005): this only says what to show.
"""

import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import (
    FrameworkGoal,
    Incident,
    IncidentUpdate,
    InternalAudit,
    InternalAuditReport,
    InternalAuditVersion,
)
from atesta_api.modules.compliance.register import _framework
from atesta_api.modules.compliance.scoring import FrameworkInfo, active_frameworks
from atesta_api.modules.identity.api import Member, Role, require_role
from atesta_api.modules.notifications.api import schedule_clock_notices
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])


class GoalIn(BaseModel):
    followed: bool = True
    audit_on: date | None = None


def goals(session: Session, org: uuid.UUID) -> dict[str, FrameworkGoal]:
    """The current goal of each framework that has one."""
    rows = session.scalars(
        select(FrameworkGoal)
        .where(FrameworkGoal.organization_id == org)
        .ext(distinct_on(FrameworkGoal.framework_key))
        .order_by(FrameworkGoal.framework_key, FrameworkGoal.set_at.desc(), FrameworkGoal.id.desc())
    )
    return {g.framework_key: g for g in rows}


def not_followed(session: Session, org: uuid.UUID) -> set[str]:
    return not_followed_history(session, org)(None)


type NotFollowed = Callable[[datetime | None], set[str]]


def not_followed_history(session: Session, org: uuid.UUID) -> NotFollowed:
    """The frameworks not followed at a moment, or now for None: what is closed keeps the choice
    of the day it was closed. Whoever chose does not follow a pack that arrived later until
    someone chooses it (#840)."""
    rows = session.scalars(
        select(FrameworkGoal)
        .where(FrameworkGoal.organization_id == org)
        .order_by(FrameworkGoal.set_at, FrameworkGoal.id)
    ).all()
    chose = any(g.offered is not None for g in rows)
    active = {f.key for f in active_frameworks(session)} if chose else set()

    def at(moment: datetime | None) -> set[str]:
        known = [g for g in rows if moment is None or g.set_at <= moment]
        latest = {g.framework_key: g.followed for g in known}
        choices = [g.offered for g in known if g.offered is not None]
        later = active.difference(latest, *choices) if choices else set()
        return {key for key, followed in latest.items() if not followed} | later

    return at


def followed_frameworks(session: Session, org: uuid.UUID) -> list[FrameworkInfo]:
    hidden = not_followed(session, org)
    return [f for f in active_frameworks(session) if f.key not in hidden]


def _tell_open_incidents(session: Session, org: uuid.UUID) -> None:
    """One notify_clock job now per open incident, for the milestones passed while a framework was
    not followed. The later ones already have theirs, and each notice is sent once."""
    closed = select(IncidentUpdate.id).where(
        IncidentUpdate.organization_id == org,
        IncidentUpdate.incident_id == Incident.id,
        IncidentUpdate.kind == "closed",
    )
    found = select(Incident.id).where(Incident.organization_id == org, ~closed.exists())
    for incident_id in session.scalars(found).all():
        schedule_clock_notices(session, org, incident_id, (), now=datetime.now(UTC))


def record_goal(
    session: Session, member: Member, framework_key: str, body: GoalIn, *, chosen: bool = False
) -> None:
    """Changing whether it is followed is a choice, and so is what the caller says it is. A date
    alone is not. A choice keeps the frameworks there were, without those that wait to be chosen."""
    hidden = not_followed(session, member.organization_id)
    followed = framework_key not in hidden
    again = body.followed and not followed
    chosen = chosen or body.followed != followed
    session.add(
        FrameworkGoal(
            organization_id=member.organization_id,
            framework_key=framework_key,
            followed=body.followed,
            audit_on=body.audit_on,
            offered=[f.key for f in active_frameworks(session) if f.key not in hidden]
            if chosen
            else None,
            set_by=member.user_id,
            set_at=func.clock_timestamp(),  # after any lock, so the last one written is the latest
        )
    )
    session.flush()
    record(
        session,
        organization_id=member.organization_id,
        action="framework.goal_set",
        target_type="framework",
        target_id=framework_key,
        actor_user_id=member.user_id,
        metadata={"followed": body.followed, "has_audit_date": body.audit_on is not None},
    )
    if again:
        _tell_open_incidents(session, member.organization_id)


def open_external_audits(session: Session, org: uuid.UUID) -> dict[str, tuple[date, uuid.UUID]]:
    """The soonest external audit still to be finished of each framework that has one: its date
    is the framework's audit date (external-audits spec)."""
    plan, report = InternalAuditVersion, InternalAuditReport
    latest = (
        select(plan)
        .join(
            InternalAudit,
            (InternalAudit.organization_id == plan.organization_id)
            & (InternalAudit.id == plan.audit_id),
        )
        .where(
            plan.organization_id == org,
            InternalAudit.kind != "internal",
            ~select(report.id)
            .where(report.organization_id == org, report.audit_id == plan.audit_id)
            .exists(),
        )
        .ext(distinct_on(plan.audit_id))
        .order_by(plan.audit_id, plan.recorded_at.desc(), plan.id.desc())
    )
    soonest: dict[str, tuple[date, uuid.UUID]] = {}
    for row in session.scalars(latest):
        if row.cancelled_reason:
            continue
        for key in row.frameworks:
            found = (row.planned_on, row.audit_id)
            soonest[key] = min(soonest.get(key, found), found)
    return soonest


def lock_audit_dates(session: Session, org: uuid.UUID) -> None:
    """Whoever writes an audit date reads the audits after the writer before it has finished."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"audit_dates:{org}"},
    )


def refresh_audit_dates(session: Session, member: Member, keys: Iterable[str]) -> None:
    """After an external audit of these frameworks changed: their audit date follows it."""
    lock_audit_dates(session, member.organization_id)
    dates, current = (
        open_external_audits(session, member.organization_id),
        goals(session, member.organization_id),
    )
    hidden = not_followed(session, member.organization_id)
    for key in sorted(set(keys)):
        before = current.get(key)
        audit_on = dates[key][0] if key in dates else None
        if audit_on != (before.audit_on if before else None):
            goal = GoalIn(followed=key not in hidden, audit_on=audit_on)
            record_goal(session, member, key, goal)


def check_audit_date(
    session: Session, org: uuid.UUID, framework_key: str, audit_on: date | None
) -> None:
    """There is one audit date: while an external audit stands, it is changed there."""
    lock_audit_dates(session, org)
    standing = open_external_audits(session, org).get(framework_key)
    if standing and standing[0] != audit_on:
        raise HTTPException(409, detail={"code": "compliance.audit_date_in_register"})


# Outside the plan gate on purpose: choosing not to follow a framework never needs a plan.
@router.post("/frameworks/{framework_key}/goal", status_code=201)
def set_goal(
    framework_key: str,
    body: GoalIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> GoalIn:
    _framework(session, framework_key)  # 404 when there is none
    check_audit_date(session, member.organization_id, framework_key, body.audit_on)
    record_goal(session, member, framework_key, body)
    return body
