"""The plan (work-plan spec): every open piece of work of an organization, who has it and by when.

Read from what already exists each time, never stored: assigned measures, corrective actions,
tasks, what falls due in the records and the audit dates of the frameworks it follows.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal, cast

from atesta_core.dates import local_day
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import grants_framework
from atesta_api.modules.compliance.client_questionnaires import open_questionnaires
from atesta_api.modules.compliance.corrective import (
    action_givers,
    corrects,
    manages,
    open_actions,
    risk_titles,
    usable_frameworks,
)
from atesta_api.modules.compliance.due import record_dues
from atesta_api.modules.compliance.goals import followed_frameworks, goals
from atesta_api.modules.compliance.incidents import open_incidents
from atesta_api.modules.compliance.models import AccessReview
from atesta_api.modules.compliance.readiness import awaiting_confirmation
from atesta_api.modules.compliance.record_owners import (
    RecordKind,
    record_givers,
    record_owners,
)
from atesta_api.modules.compliance.register import _assessments, _assignments, _requirements
from atesta_api.modules.compliance.risk import open_drafts
from atesta_api.modules.compliance.routines import RECORD_OF, ClockLabel
from atesta_api.modules.compliance.routines import due_items as routines
from atesta_api.modules.identity.api import Member, Role, contributors, require_role
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])


class PlanRecord(BaseModel):
    kind: RecordKind
    id: uuid.UUID


class OwnedIn(BaseModel):
    kind: Literal["risk", "objective", "followup"]
    id: uuid.UUID  # for a follow-up, its supplier


class PlanItem(BaseModel):
    kind: str  # measure, task, corrective_action, risk_task, or a kind of what falls due
    title_es: str
    title_en: str | None = None
    owner_user_id: uuid.UUID | None  # who can still do it
    given_by: uuid.UUID | None = None  # who gave it to them
    starts_on: date | None = None  # when someone planned to begin
    since: date | None = None  # when it was given, for a measure or an action
    due_on: date | None
    may: Literal["set", "hand_on"] | None  # what the reader may change of who has it and when
    action_id: uuid.UUID | None = None
    framework_key: str | None = None
    framework_name: str | None = None
    code: str | None = None
    risk_id: uuid.UUID | None = None
    risk_title: str | None = None
    record: PlanRecord | None = None
    clock: ClockLabel | None = None  # which deadline of an incident
    due_at: datetime | None = None  # its exact time
    overdue: bool = False  # past that time; for the rest, `due_on` says it
    owned_in: OwnedIn | None = None  # what names its own person: there it is changed
    item_id: uuid.UUID | None = None  # which one, when its record can have several due


class Milestone(BaseModel):
    framework_key: str
    framework_name: str
    audit_on: date


class Plan(BaseModel):
    today: date  # in Madrid
    items: list[PlanItem]  # soonest first, and those without a date last
    milestones: list[Milestone]


def _day(moment: datetime) -> date:
    return local_day(moment)


def _record(ref: tuple[str, uuid.UUID] | None) -> PlanRecord | None:
    return PlanRecord(kind=cast(RecordKind, ref[0]), id=ref[1]) if ref else None


def _owned_in(ref: tuple[str, uuid.UUID] | None) -> OwnedIn | None:
    return OwnedIn.model_validate({"kind": ref[0], "id": ref[1]}) if ref else None


def _may(member: Member, owner: uuid.UUID | None, sets: bool) -> Literal["set", "hand_on"] | None:
    if sets:
        return "set"
    return "hand_on" if owner == member.user_id else None


def _measures(session: Session, member: Member) -> list[PlanItem]:
    """Measures given to someone or with a date, and not done: the rest wait in their framework."""
    org = member.organization_id
    frameworks = [
        f for f in followed_frameworks(session, org) if grants_framework(session, org, f.key)
    ]
    waiting = awaiting_confirmation(session, org, frameworks)
    items: list[PlanItem] = []
    for framework in frameworks:
        assigned = _assignments(session, org, framework.key)
        if not assigned:
            continue
        assessed = _assessments(session, org, framework.key)
        for requirement in _requirements(session, framework.key):
            given = assigned.get(requirement.code)
            state = assessed.get(requirement.code)
            done = state is not None and (
                state.applicability == "not_applicable" or state.implementation == "implemented"
            )
            if given is None or done or requirement.code in waiting.get(framework.key, ()):
                continue
            items.append(
                PlanItem(
                    kind="measure",
                    title_es=requirement.title_es,
                    title_en=requirement.title_en,
                    owner_user_id=given.owner_user_id,
                    given_by=given.assigned_by,
                    since=_day(given.assigned_at),
                    due_on=given.due_on,
                    may=_may(member, given.owner_user_id, member.role != Role.MEMBER),
                    framework_key=framework.key,
                    framework_name=framework.name,
                    code=requirement.code,
                )
            )
    return items


def _actions(session: Session, member: Member) -> list[PlanItem]:
    org = member.organization_id
    found = open_actions(session, org)
    names = usable_frameworks(session, org, {a.framework_key for a, _ in found})
    givers = action_givers(session, org, [a.id for a, _ in found])
    risks = risk_titles(session, org, [a.risk_id for a, _ in found if a.risk_id])
    return [
        PlanItem(
            kind="risk_task" if a.risk_id else "corrective_action" if corrects(a) else "task",
            title_es=a.title,
            owner_user_id=state.owner_user_id,
            given_by=givers.get(a.id),
            starts_on=state.starts_on,
            since=_day(a.created_at),
            due_on=state.due_on,
            may=_may(member, state.owner_user_id, manages(member, a)),
            action_id=a.id,
            framework_key=a.framework_key,
            framework_name=names.get(a.framework_key) if a.framework_key else None,
            code=a.requirement_code,
            risk_id=a.risk_id,
            risk_title=risks.get(a.risk_id) if a.risk_id else None,
        )
        for a, state in found
    ]


# What the digest does not list: incidents have their own notices, to the hour.
_ONLY_IN_ROUTINES = frozenset({"incident_clock"})
_RISK_ONLY = frozenset({"register_risk_unevaluated"})  # undated, and its risk names its owner


def _open_records(session: Session, member: Member, listed: set[uuid.UUID]) -> list[PlanItem]:
    """What is under way and nothing above lists: somebody can be put in charge from the start,
    not only once it is late."""
    org = member.organization_id
    sets = member.role != Role.MEMBER
    owners = record_owners(session, org)
    under_way: list[tuple[str, RecordKind, uuid.UUID, str, date | None]] = [
        ("access_review", "access_review", r.id, r.title, r.due_on)
        for r in session.scalars(
            select(AccessReview).where(
                AccessReview.organization_id == org, AccessReview.closed_at.is_(None)
            )
        )
    ]
    under_way += [
        ("incident_open", "incident", i.id, i.title, None) for i in open_incidents(session, org)
    ]
    under_way += [
        ("risk_analysis_open", "risk_analysis", a.id, a.title, None)
        for a in open_drafts(session, org)
    ]
    under_way += [
        ("client_questionnaire", "client_questionnaire", q.id, f"{q.client}: {q.title}", q.due_on)
        for q in open_questionnaires(session, org)
    ]
    return [
        PlanItem(
            kind=kind,
            title_es=title,
            owner_user_id=(owner := owners.get((record, id_))),
            due_on=due_on,
            may=_may(member, owner, sets),
            record=PlanRecord(kind=record, id=id_),
        )
        for kind, record, id_, title, due_on in under_way
        if id_ not in listed
    ]


def _records(session: Session, member: Member) -> list[PlanItem]:
    org = member.organization_id
    sets = member.role != Role.MEMBER
    givers = record_givers(session, org)
    items = [
        PlanItem(
            kind=d.kind,
            title_es=d.title_es,
            title_en=d.title_en,
            owner_user_id=d.owner_user_id,
            due_on=d.due_on,
            may=_may(member, d.owner_user_id, sets) if d.record else None,
            record=_record(d.record),
            owned_in=_owned_in(d.owned_in),
            item_id=d.item_id,
        )
        for d in record_dues(session, org)
    ]
    for r in routines(session, org):
        if r.kind == "control_worsened" or (r.due_on and r.kind not in _ONLY_IN_ROUTINES):
            continue
        kind = RECORD_OF.get(r.kind)
        items.append(
            PlanItem(
                kind=r.kind,
                title_es=r.title,
                title_en=r.title_en,
                owner_user_id=r.owner_user_id,
                due_on=_day(r.due_at) if r.due_at else r.due_on,
                clock=r.clock,
                due_at=r.due_at,
                overdue=r.due_at is not None and r.overdue,
                may=_may(member, r.owner_user_id, sets) if kind else None,
                record=_record((kind, r.id) if kind else None),
                owned_in=OwnedIn(kind="risk", id=r.id) if r.kind in _RISK_ONLY else None,
                item_id=r.item_id,
            )
        )
    items += _open_records(session, member, {i.record.id for i in items if i.record})
    for item in items:
        if item.record:
            item.given_by = givers.get((item.record.kind, item.record.id))
    return items


@router.get("/plan")
def read_plan(
    member: Annotated[Member, Depends(require_role(Role.MEMBER))], session: DbSession
) -> Plan:
    org = member.organization_id
    items = [*_measures(session, member), *_actions(session, member), *_records(session, member)]
    here = contributors(session, org, {i.owner_user_id for i in items if i.owner_user_id})
    for item in items:
        if item.owner_user_id not in here:
            item.owner_user_id = None
    items.sort(key=lambda i: (i.due_on or date.max, i.kind, i.framework_key or "", i.code or ""))
    dates = goals(session, org)
    milestones = [
        Milestone(framework_key=f.key, framework_name=f.name, audit_on=goal.audit_on)
        for f in followed_frameworks(session, org)
        if (goal := dates.get(f.key)) and goal.audit_on
    ]
    milestones.sort(key=lambda m: m.audit_on)
    return Plan(today=local_today(), items=items, milestones=milestones)
