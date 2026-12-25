"""Committees, meetings and management reviews (governance spec): who meets, the minutes, what was
decided and who approved it.

A management review is a meeting with figures from the records. They are read live until the minutes
are approved, and kept as they were from then on. Atesta draws no conclusion from them (ADR-005).
Everything people write here is customer content: returned to members, never logged or copied into
audit metadata.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, cast

from atesta_core.dates import MADRID, add_months
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.audits import list_internal_audits
from atesta_api.modules.compliance.continuity import ContinuityTestOutcome, list_continuity
from atesta_api.modules.compliance.corrective import (
    ActionIn,
    ActionPlanIn,
    ActionStatus,
    actions_by_id,
    open_corrective_action,
)
from atesta_api.modules.compliance.incidents import list_incidents
from atesta_api.modules.compliance.management_facts import (
    ActionFacts,
    RegisterFacts,
    RiskFact,
    action_facts,
    register_facts,
    risk_facts,
)
from atesta_api.modules.compliance.models import (
    Committee,
    CommitteeVersion,
    Meeting,
    MeetingApproval,
    MeetingDecision,
    MeetingVersion,
)
from atesta_api.modules.compliance.objectives import (
    GOVERNANCE_CONTROL,
    ObjectiveSummary,
    objectives,
)
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.readiness import organization_readiness
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.compliance.suppliers import list_suppliers
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, person, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

FIRST_REVIEW_MONTHS = 12  # what a first management review looks back on
MAX_STATEMENT = 10000  # evidence_statements.statement

type MeetingKind = Literal["meeting", "management_review"]
type Reader = Annotated[Member, Depends(require_member)]
type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]
type Admin = Annotated[Member, Depends(require_role(Role.ADMIN))]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# --- what goes in --------------------------------------------------------------------------


class CommitteeIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    purpose: str = ""
    members: str
    active: bool = True

    _name = field_validator("name")(filled)

    @field_validator("purpose")
    @classmethod
    def purpose_text(cls, value: str) -> str:
        return _clean(value, 2000)

    @field_validator("members")
    @classmethod
    def members_text(cls, value: str) -> str:
        return _clean(value, 4000, 1)


class CommitteeChangeIn(CommitteeIn):
    version_id: uuid.UUID  # the one the form was opened on


class MeetingContent(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    held_on: date
    committee_id: uuid.UUID | None = None
    attendees: str = ""
    agenda: str = ""
    minutes: str = ""
    context_changes: str = ""
    feedback: str = ""
    improvements: str = ""
    cancelled_reason: str = Field(default="", max_length=1000)

    _title = field_validator("title")(filled)
    _reason = field_validator("cancelled_reason")(collapse)

    @field_validator("attendees")
    @classmethod
    def attendees_text(cls, value: str) -> str:
        return _clean(value, 4000)

    @field_validator("minutes")
    @classmethod
    def minutes_text(cls, value: str) -> str:
        return _clean(value, 20000)

    @field_validator("agenda", "context_changes", "feedback", "improvements")
    @classmethod
    def long_text(cls, value: str) -> str:
        return _clean(value, 5000)


class MeetingIn(MeetingContent):
    kind: MeetingKind = "meeting"

    @model_validator(mode="after")
    def new_ones_go_ahead(self) -> "MeetingIn":
        if self.cancelled_reason:
            raise ValueError("a new meeting is not cancelled")
        return self


class MeetingSaveIn(MeetingContent):
    version_id: uuid.UUID  # the one the form was opened on


class MeetingDecisionIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(default="", max_length=2000)

    # A decision can become a corrective action, so it holds only what an action accepts.
    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _clean(collapse(value), 200, 1)

    @field_validator("detail")
    @classmethod
    def detail_text(cls, value: str) -> str:
        return _clean(collapse(value), 2000)


class DecisionActionIn(ActionPlanIn):
    framework_key: str = Field(max_length=100)
    requirement_code: str | None = Field(default=None, max_length=100)


class MeetingApprovalIn(BaseModel):
    version_id: uuid.UUID  # the minutes that were read
    decision_ids: list[uuid.UUID] = Field(max_length=1000)  # and the decisions, withdrawn ones out
    approver_name: str = Field(min_length=1, max_length=200)
    approved_on: date
    next_on: date | None = None  # plans the next meeting with the same title and people

    _name = field_validator("approver_name")(filled)

    @model_validator(mode="after")
    def dates(self) -> "MeetingApprovalIn":
        if self.approved_on > local_today():
            raise ValueError("the approval is in the future")
        if self.next_on is not None and self.next_on <= local_today():
            raise ValueError("the next meeting is in the future")
        return self


# --- what goes out -------------------------------------------------------------------------


class CommitteeProfile(BaseModel):
    name: str
    purpose: str
    members: str
    active: bool


class CommitteeVersionOut(CommitteeProfile):
    recorded_at: datetime


class CommitteeOut(CommitteeProfile):
    id: uuid.UUID
    version_id: uuid.UUID
    versions: list[CommitteeVersionOut]  # latest first


class DecisionAction(BaseModel):
    """The corrective action a decision opened, as it stands in its framework."""

    id: uuid.UUID
    framework_key: str
    status: ActionStatus
    owner_user_id: uuid.UUID | None
    due_on: date | None


class DecisionOut(BaseModel):
    id: uuid.UUID
    title: str
    detail: str
    recorded_at: datetime
    withdrawn_at: datetime | None
    action: DecisionAction | None


class FrameworkFigure(BaseModel):
    key: str
    name: str
    total: int
    assessed: int
    implemented: int
    not_applicable: int
    overdue: int


class AuditFigure(BaseModel):
    title: str
    finished_on: date
    major: int
    minor: int
    observations: int
    without_action: int


class IncidentFigures(BaseModel):
    recorded: int
    closed: int
    open: int


class SupplierFigures(BaseModel):
    active: int
    critical: int
    unreviewed: int
    overdue: int


class EarlierDecision(BaseModel):
    title: str
    status: ActionStatus | None  # None: the decision opened no action
    due_on: date | None


class ContinuityFigure(BaseModel):
    name: str
    approved: bool  # the analysis and the plan as they are now
    tested_on: date | None
    outcome: ContinuityTestOutcome | None  # of that test, as a person chose it


class ReviewFigures(BaseModel):
    """What a management review is shown. An approval keeps it as JSON, so a field added later, here
    or in a model it holds, needs a default: test_a_kept_review_always_opens guards it."""

    since: date
    first: bool  # no review was approved before this one
    generated_at: datetime
    earlier_decisions: list[EarlierDecision]
    frameworks: list[FrameworkFigure]
    actions: ActionFacts
    audits: list[AuditFigure]
    incidents: IncidentFigures
    register_risks: RegisterFacts | None = None
    risks: list[RiskFact]
    suppliers: SupplierFigures
    continuity: list[ContinuityFigure]
    objectives: list[ObjectiveSummary]


class MeetingApprovalOut(BaseModel):
    approver_name: str
    approved_on: date
    recorded_at: datetime


class MeetingSummary(BaseModel):
    id: uuid.UUID
    kind: MeetingKind
    title: str
    held_on: date
    committee_id: uuid.UUID | None
    committee_name: str | None
    cancelled: bool
    approval: MeetingApprovalOut | None
    decisions: int  # not withdrawn
    open_actions: int


class MeetingChange(BaseModel):
    recorded_at: datetime
    fields: list[str]  # what changed since the version before; empty for the first one


class MeetingOut(MeetingSummary):
    version_id: uuid.UUID
    attendees: str
    agenda: str
    minutes: str
    context_changes: str
    feedback: str
    improvements: str
    cancelled_reason: str
    decision_rows: list[DecisionOut]
    figures: ReviewFigures | None  # management reviews: live, and kept once approved
    changes: list[MeetingChange]  # latest first


_CONTENT = tuple(MeetingContent.model_fields)
_COMMITTEE = tuple(CommitteeIn.model_fields)


# --- reading -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Row:
    meeting: Meeting
    content: MeetingVersion
    approval: MeetingApproval | None
    decisions: list[MeetingDecision]


def _rows(session: Session, org: uuid.UUID, only: uuid.UUID | None = None) -> list[_Row]:
    """Meetings with their current content, approval and decisions: the latest date first."""
    v, d, a = MeetingVersion, MeetingDecision, MeetingApproval
    meetings = select(Meeting).where(Meeting.organization_id == org)
    versions = (
        select(v)
        .where(v.organization_id == org)
        .ext(distinct_on(v.meeting_id))
        .order_by(v.meeting_id, v.recorded_at.desc(), v.id.desc())
    )
    approvals = select(a).where(a.organization_id == org)
    decisions = select(d).where(d.organization_id == org).order_by(d.recorded_at, d.id)
    if only is not None:
        meetings = meetings.where(Meeting.id == only)
        versions = versions.where(v.meeting_id == only)
        approvals = approvals.where(a.meeting_id == only)
        decisions = decisions.where(d.meeting_id == only)
    # Parents first: one recorded between two reads is then left out whole, never found in half.
    known = {m.id: m for m in session.scalars(meetings)}
    content = {x.meeting_id: x for x in session.scalars(versions) if x.meeting_id in known}
    approval = {x.meeting_id: x for x in session.scalars(approvals)}
    found: dict[uuid.UUID, list[MeetingDecision]] = {i: [] for i in content}
    for decision in session.scalars(decisions):
        if decision.meeting_id in found:
            found[decision.meeting_id].append(decision)
    rows = [_Row(m, content[m.id], approval.get(m.id), found[m.id]) for m in known.values()]
    return sorted(rows, key=lambda r: (r.content.held_on, str(r.meeting.id)), reverse=True)


def _row(session: Session, org: uuid.UUID, meeting_id: uuid.UUID) -> _Row:
    rows = _rows(session, org, meeting_id)
    if not rows:
        raise _error(404, "compliance.meeting_not_found")
    return rows[0]


def _lock(session: Session, target_id: uuid.UUID) -> None:
    """Changes to one meeting or committee run one at a time, each on the state the last one left:
    the lock is held until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"meeting:{target_id}"},
    )


def _open_row(
    session: Session, org: uuid.UUID, meeting_id: uuid.UUID, *, cancelled: bool = False
) -> _Row:
    """A meeting about to change; a cancelled one only when the caller can resume it."""
    _lock(session, meeting_id)
    row = _row(session, org, meeting_id)
    if row.approval is not None:
        raise _error(409, "compliance.meeting_approved")
    if row.content.cancelled_reason and not cancelled:
        raise _error(409, "compliance.meeting_cancelled")
    return row


def _committees(session: Session, org: uuid.UUID) -> list[CommitteeOut]:
    """By name, the ones that no longer meet last."""
    history: dict[uuid.UUID, list[CommitteeVersion]] = {}
    v = CommitteeVersion
    for version in session.scalars(
        select(v).where(v.organization_id == org).order_by(v.recorded_at.desc(), v.id.desc())
    ):
        history.setdefault(version.committee_id, []).append(version)
    out = [
        CommitteeOut(
            id=committee_id,
            version_id=versions[0].id,
            **{k: getattr(versions[0], k) for k in _COMMITTEE},
            versions=[
                CommitteeVersionOut.model_validate(x, from_attributes=True) for x in versions
            ],
        )
        for committee_id, versions in history.items()
    ]
    return sorted(out, key=lambda c: (not c.active, c.name.casefold(), str(c.id)))


def _names(session: Session, org: uuid.UUID) -> dict[uuid.UUID, str]:
    return {c.id: c.name for c in _committees(session, org)}


def _actions(
    session: Session, org: uuid.UUID, rows: Sequence[_Row]
) -> dict[uuid.UUID, DecisionAction]:
    ids = [d.action_id for r in rows for d in r.decisions if d.action_id]
    return {
        key: DecisionAction(
            framework_key=framework,
            **state.model_dump(include={"id", "status", "owner_user_id", "due_on"}),
        )
        for key, (framework, state) in actions_by_id(session, org, ids).items()
    }


def _summary(
    row: _Row, names: dict[uuid.UUID, str], actions: dict[uuid.UUID, DecisionAction]
) -> MeetingSummary:
    committee = row.content.committee_id
    return MeetingSummary(
        id=row.meeting.id,
        kind=cast(MeetingKind, row.meeting.kind),
        title=row.content.title,
        held_on=row.content.held_on,
        committee_id=committee,
        committee_name=names.get(committee) if committee else None,
        cancelled=bool(row.content.cancelled_reason),
        approval=MeetingApprovalOut.model_validate(row.approval, from_attributes=True)
        if row.approval
        else None,
        decisions=sum(d.withdrawn_at is None for d in row.decisions),
        open_actions=sum(
            d.action_id is not None and actions[d.action_id].status == "open" for d in row.decisions
        ),
    )


def meetings(session: Session, org: uuid.UUID) -> list[MeetingSummary]:
    rows = _rows(session, org)
    names, actions = _names(session, org), _actions(session, org, rows)
    return [_summary(row, names, actions) for row in rows]


def _changes(session: Session, org: uuid.UUID, meeting_id: uuid.UUID) -> list[MeetingChange]:
    v = MeetingVersion
    versions = session.scalars(
        select(v)
        .where(v.organization_id == org, v.meeting_id == meeting_id)
        .order_by(v.recorded_at.desc(), v.id.desc())
    ).all()
    earlier: list[MeetingVersion | None] = [*versions[1:], None]
    return [
        MeetingChange(
            recorded_at=now.recorded_at,
            fields=[k for k in _CONTENT if getattr(now, k) != getattr(before, k)] if before else [],
        )
        for now, before in zip(versions, earlier, strict=True)
    ]


def _out(session: Session, member: Member, meeting_id: uuid.UUID) -> MeetingOut:
    org = member.organization_id
    row = _row(session, org, meeting_id)
    actions = _actions(session, org, [row])
    figures = None
    if row.meeting.kind == "management_review":
        figures = (
            ReviewFigures.model_validate(row.approval.figures)
            if row.approval
            else _figures(session, member, row)
        )
    return MeetingOut(
        **_summary(row, _names(session, org), actions).model_dump(),
        version_id=row.content.id,
        **{
            k: getattr(row.content, k)
            for k in _CONTENT
            if k not in ("title", "held_on", "committee_id")
        },
        decision_rows=[
            DecisionOut(
                id=d.id,
                title=d.title,
                detail=d.detail,
                recorded_at=d.recorded_at,
                withdrawn_at=d.withdrawn_at,
                action=actions[d.action_id] if d.action_id else None,
            )
            for d in row.decisions
        ],
        figures=figures,
        changes=_changes(session, org, meeting_id),
    )


# --- the figures of a management review ------------------------------------------------------


def _figures(session: Session, member: Member, row: _Row) -> ReviewFigures:
    """The facts of every register since the previous approved review, as they are now."""
    org, today = member.organization_id, local_today()
    earlier = [
        r
        for r in _rows(session, org)
        if r.meeting.kind == "management_review"
        and r.approval is not None
        and r.content.held_on <= row.content.held_on
        and r.meeting.id != row.meeting.id
    ]
    previous = earlier[0] if earlier else None  # the latest date first
    since = (
        previous.content.held_on
        if previous
        else add_months(min(row.content.held_on, today), -FIRST_REVIEW_MONTHS)
    )
    start = datetime.combine(since, datetime.min.time(), MADRID)
    now = datetime.now(UTC)
    actions = _actions(session, org, [previous] if previous else [])
    incidents = list_incidents(member, session)
    suppliers = [s for s in list_suppliers(member, session) if s.ended_on is None]
    return ReviewFigures(
        since=since,
        first=previous is None,
        generated_at=now,
        earlier_decisions=[
            EarlierDecision(
                title=d.title,
                status=actions[d.action_id].status if d.action_id else None,
                due_on=actions[d.action_id].due_on if d.action_id else None,
            )
            for d in (previous.decisions if previous else [])
            if d.withdrawn_at is None
        ],
        frameworks=[
            FrameworkFigure.model_validate(f, from_attributes=True)
            for f in organization_readiness(session, org)
            if f.assessed > 0 or f.scope_defined
        ],
        actions=action_facts(
            session, org, today=today, start=start, end=now + timedelta(minutes=1)
        ),
        audits=[
            AuditFigure(
                title=a.title,
                finished_on=a.report.finished_on,
                major=a.major,
                minor=a.minor,
                observations=a.observations,
                without_action=a.without_action,
            )
            for a in list_internal_audits(member, session)
            if a.report is not None and a.report.finished_on >= since
        ],
        incidents=IncidentFigures(
            recorded=sum(i.created_at >= start for i in incidents),
            closed=sum(i.closed_at is not None and i.closed_at >= start for i in incidents),
            open=sum(i.closed_at is None for i in incidents),
        ),
        register_risks=register_facts(session, org),
        risks=risk_facts(session, org, today=today),
        suppliers=SupplierFigures(
            active=len(suppliers),
            critical=sum(s.criticality == "critical" for s in suppliers),
            unreviewed=sum(s.next_review_on is None for s in suppliers),
            overdue=sum(
                s.next_review_on is not None and s.next_review_on < today for s in suppliers
            ),
        ),
        continuity=[
            ContinuityFigure(
                name=s.name,
                approved=s.approval is not None,
                tested_on=s.last_test.tested_on if s.last_test else None,
                outcome=s.last_test.outcome if s.last_test else None,
            )
            for s in list_continuity(member, session)
            if s.ended_on is None
        ],
        objectives=[
            o for o in objectives(session, org) if o.closed_on is None or o.closed_on >= since
        ],
    )


# --- what falls due ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MeetingDue:
    meeting_id: uuid.UUID
    title: str
    due_on: date


def meeting_dues(session: Session, org: uuid.UUID) -> list[MeetingDue]:
    """Meetings neither approved nor cancelled, on their date; callers pick the window."""
    return [
        MeetingDue(row.meeting.id, row.content.title, row.content.held_on)
        for row in _rows(session, org)
        if row.approval is None and not row.content.cancelled_reason
    ]


# --- routes: committees --------------------------------------------------------------------


@router.get("/committees")
def list_committees(member: Reader, session: DbSession) -> list[CommitteeOut]:
    return _committees(session, member.organization_id)


def _committee(session: Session, org: uuid.UUID, committee_id: uuid.UUID) -> CommitteeOut:
    found = next((c for c in _committees(session, org) if c.id == committee_id), None)
    if found is None:
        raise _error(404, "compliance.committee_not_found")
    return found


def _save_committee(
    session: Session, member: Member, committee_id: uuid.UUID, body: CommitteeIn, verb: str
) -> CommitteeOut:
    org = member.organization_id
    session.add(
        CommitteeVersion(
            organization_id=org,
            committee_id=committee_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),
            **body.model_dump(include=set(_COMMITTEE)),
        )
    )
    session.flush()
    _record(session, member, "committee", committee_id, verb)
    return _committee(session, org, committee_id)


@router.post("/committees", status_code=201)
def create_committee(body: CommitteeIn, member: Admin, session: DbSession) -> CommitteeOut:
    committee = Committee(organization_id=member.organization_id, created_by=member.user_id)
    session.add(committee)
    session.flush()
    return _save_committee(session, member, committee.id, body, "created")


@router.put("/committees/{committee_id}")
def change_committee(
    committee_id: uuid.UUID, body: CommitteeChangeIn, member: Admin, session: DbSession
) -> CommitteeOut:
    """The whole committee, as a new version; saving without a change records nothing."""
    _lock(session, committee_id)
    now = _committee(session, member.organization_id, committee_id)
    if all(getattr(now, k) == getattr(body, k) for k in _COMMITTEE):
        return now
    if body.version_id != now.version_id:  # saving would undo what someone else changed
        raise _error(409, "compliance.committee_changed")
    return _save_committee(session, member, committee_id, body, "updated")


# --- routes: meetings ----------------------------------------------------------------------


def _record(
    session: Session,
    member: Member,
    target: Literal["committee", "meeting"],
    target_id: uuid.UUID,
    verb: str,
    **metadata: str,
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"{target}.{verb}",
        target_type=target,
        target_id=str(target_id),
        actor_user_id=member.user_id,
        metadata=dict(metadata),
    )


def _add_version(
    session: Session, member: Member, meeting_id: uuid.UUID, content: MeetingContent
) -> None:
    session.add(
        MeetingVersion(
            organization_id=member.organization_id,
            meeting_id=meeting_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last save is the latest
            **content.model_dump(include=set(_CONTENT)),
        )
    )
    session.flush()


def _plan(session: Session, member: Member, kind: str, content: MeetingContent) -> uuid.UUID:
    meeting = Meeting(organization_id=member.organization_id, kind=kind, created_by=member.user_id)
    session.add(meeting)
    session.flush()
    _add_version(session, member, meeting.id, content)
    _record(session, member, "meeting", meeting.id, "created", kind=kind)
    return meeting.id


@router.get("/meetings")
def list_meetings(member: Reader, session: DbSession) -> list[MeetingSummary]:
    return meetings(session, member.organization_id)


@router.get("/meetings/{meeting_id}")
def read_meeting(meeting_id: uuid.UUID, member: Reader, session: DbSession) -> MeetingOut:
    return _out(session, member, meeting_id)


@router.post("/meetings", status_code=201)
def plan_meeting(body: MeetingIn, member: Admin, session: DbSession) -> MeetingOut:
    if body.committee_id is not None:
        _committee(session, member.organization_id, body.committee_id)
    return _out(session, member, _plan(session, member, body.kind, body))


@router.put("/meetings/{meeting_id}")
def save_meeting(
    meeting_id: uuid.UUID, body: MeetingSaveIn, member: Contributor, session: DbSession
) -> MeetingOut:
    """The whole meeting, as a new version; saving without a change records nothing."""
    org = member.organization_id
    now = _open_row(session, org, meeting_id, cancelled=True).content
    changed = [k for k in _CONTENT if getattr(now, k) != getattr(body, k)]
    if changed and now.id != body.version_id:
        raise _error(409, "compliance.meeting_changed")
    if member.role not in (Role.OWNER, Role.ADMIN):
        if "cancelled_reason" in changed:
            raise _error(403, "compliance.meeting_admin_cancels")
        if {"title", "held_on", "committee_id"} & set(changed):
            raise _error(403, "compliance.meeting_admin_plans")
    if now.cancelled_reason and body.cancelled_reason and changed:
        raise _error(409, "compliance.meeting_cancelled")
    if "committee_id" in changed and body.committee_id is not None:
        _committee(session, org, body.committee_id)
    if changed:
        _add_version(session, member, meeting_id, body)
        _record(session, member, "meeting", meeting_id, "updated", fields=" ".join(changed))
    return _out(session, member, meeting_id)


@router.post("/meetings/{meeting_id}/decisions", status_code=201)
def record_decision(
    meeting_id: uuid.UUID, body: MeetingDecisionIn, member: Contributor, session: DbSession
) -> MeetingOut:
    org = member.organization_id
    _open_row(session, org, meeting_id)
    decision = MeetingDecision(
        organization_id=org,
        meeting_id=meeting_id,
        recorded_by=member.user_id,
        recorded_at=func.clock_timestamp(),
        **body.model_dump(),
    )
    session.add(decision)
    session.flush()
    _record(session, member, "meeting", meeting_id, "decision_recorded", decision=str(decision.id))
    return _out(session, member, meeting_id)


def _decision(row: _Row, decision_id: uuid.UUID) -> MeetingDecision:
    found = next((d for d in row.decisions if d.id == decision_id), None)
    if found is None:
        raise _error(404, "compliance.decision_not_found")
    if found.withdrawn_at is not None:
        raise _error(409, "compliance.decision_withdrawn")
    if found.action_id is not None:
        raise _error(409, "compliance.decision_has_action")
    return found


def _update_decision(session: Session, decision: MeetingDecision, **values: object) -> None:
    session.execute(
        update(MeetingDecision)
        .where(
            MeetingDecision.organization_id == decision.organization_id,
            MeetingDecision.id == decision.id,
        )
        .values(**values)
    )
    session.expire_all()


@router.post("/meetings/{meeting_id}/decisions/{decision_id}/withdraw")
def withdraw_decision(
    meeting_id: uuid.UUID, decision_id: uuid.UUID, member: Contributor, session: DbSession
) -> MeetingOut:
    decision = _decision(_open_row(session, member.organization_id, meeting_id), decision_id)
    _update_decision(session, decision, withdrawn_at=datetime.now(UTC), withdrawn_by=member.user_id)
    _record(session, member, "meeting", meeting_id, "decision_withdrawn", decision=str(decision_id))
    return _out(session, member, meeting_id)


@router.post("/meetings/{meeting_id}/decisions/{decision_id}/action", status_code=201)
def open_decision_action(
    meeting_id: uuid.UUID,
    decision_id: uuid.UUID,
    body: DecisionActionIn,
    member: Admin,
    session: DbSession,
) -> MeetingOut:
    """Before or after the approval: the work outlives the meeting."""
    _lock(session, meeting_id)
    decision = _decision(_row(session, member.organization_id, meeting_id), decision_id)
    framework_in_plan(body.framework_key, member, session)
    action = open_corrective_action(
        session,
        member,
        body.framework_key,
        ActionIn(
            title=decision.title,
            detail=decision.detail,
            requirement_code=body.requirement_code,
            owner_user_id=body.owner_user_id,
            starts_on=body.starts_on,
            due_on=body.due_on,
        ),
    )
    _update_decision(session, decision, action_id=action.id)
    _record(
        session,
        member,
        "meeting",
        meeting_id,
        "decision_actioned",
        decision=str(decision_id),
        corrective_action=str(action.id),
    )
    return _out(session, member, meeting_id)


def _statement(
    lang: Locale, row: _Row, committee: str | None, body: MeetingApprovalIn, email: str
) -> str:
    def say(key: str, **values: object) -> str:
        return message(lang, f"meetings.{key}").format(**values)

    held = [d.title for d in row.decisions if d.withdrawn_at is None]
    parts = [
        say(
            f"approved.{row.meeting.kind}",
            title=row.content.title,
            held=row.content.held_on.isoformat(),
            approver=body.approver_name,
            approved=body.approved_on.isoformat(),
            email=email,
        )
    ]
    if committee:
        parts.append(say("committee", name=committee))
    parts.append(say("attendees", text="; ".join(row.content.attendees.splitlines())))
    parts.append(say("decisions", text="; ".join(held)) if held else say("no_decisions"))
    statement = " ".join(parts)  # the meeting keeps the whole list; evidence has a limit
    return statement if len(statement) <= MAX_STATEMENT else f"{statement[: MAX_STATEMENT - 1]}…"


@router.post("/meetings/{meeting_id}/approve", status_code=201)
def approve_meeting(
    meeting_id: uuid.UUID, body: MeetingApprovalIn, member: Admin, session: DbSession
) -> MeetingOut:
    org = member.organization_id
    row = _open_row(session, org, meeting_id)
    content = row.content
    held = {d.id for d in row.decisions if d.withdrawn_at is None}
    if body.version_id != content.id or set(body.decision_ids) != held:  # not what was read
        raise _error(409, "compliance.minutes_changed")
    if content.held_on > local_today() or not content.attendees or not content.minutes:
        raise _error(409, "compliance.meeting_incomplete")
    if body.approved_on < content.held_on:
        raise _error(422, "compliance.meeting_approval_date")
    figures = None
    if row.meeting.kind == "management_review":
        figures = _figures(session, member, row).model_dump(mode="json")
    session.add(
        MeetingApproval(
            organization_id=org,
            meeting_id=meeting_id,
            approver_name=body.approver_name,
            approved_on=body.approved_on,
            figures=figures,
            recorded_by=member.user_id,
        )
    )
    session.flush()
    email, locale = person(session, member.user_id)
    lang = cast(Locale, locale if locale in ("es", "en") else "es")
    committee = _names(session, org).get(content.committee_id) if content.committee_id else None
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=GOVERNANCE_CONTROL,
        title=message(lang, f"meetings.title.{row.meeting.kind}").format(title=content.title),
        statement=_statement(lang, row, committee, body, email),
    )
    count = sum(d.withdrawn_at is None for d in row.decisions)
    _record(
        session,
        member,
        "meeting",
        meeting_id,
        "approved",
        kind=row.meeting.kind,
        decisions=str(count),
    )
    if body.next_on is not None:
        following = MeetingContent(
            title=content.title,
            held_on=body.next_on,
            committee_id=content.committee_id,
            attendees=content.attendees,
        )
        _plan(session, member, row.meeting.kind, following)
    return _out(session, member, meeting_id)
