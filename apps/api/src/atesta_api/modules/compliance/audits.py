"""Audits (internal-audits and external-audits specs): the programme, what each one found, its
conclusion and the follow-up of its nonconformities.

One generic model: an audit names the frameworks it covers as data (rule 9). The conclusion of an
internal one writes an evidence statement on the common control. Atesta never grades a finding or
decides whether an auditor is independent or a correction worked (ADR-005): it records what a
person states. Titles, scopes, names and findings are customer content: returned to members, never
logged or copied into audit metadata.
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Literal, cast

from atesta_core.audit_cycle import FindingState, finding_state
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.corrective import (
    ActionIn,
    ActionNoteIn,
    ActionPlanIn,
    ActionStatus,
    CorrectiveActionOut,
    Parent,
    actions_by_id,
    open_corrective_action,
    reopen_action,
)
from atesta_api.modules.compliance.goals import not_followed, refresh_audit_dates
from atesta_api.modules.compliance.models import (
    InternalAudit,
    InternalAuditFinding,
    InternalAuditFollowup,
    InternalAuditReport,
    InternalAuditVersion,
)
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.text import collapse, filled, filled_lines, sentences
from atesta_api.modules.evidence.api import record_attestation, refuse_credential_link
from atesta_api.modules.identity.api import Member, Role, require_member, require_role, signer
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language, words

router = APIRouter(prefix="/api/v1/orgs/{org_id}/internal-audits", tags=["compliance"])

AUDIT_CONTROL = "ctl.internal_audit_review"

type AuditFindingKind = Literal["major", "minor", "observation"]
type ExternalKind = Literal["certification", "surveillance", "renewal"]
type AuditKind = Literal["internal"] | ExternalKind


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# Counting back from an audit of the first years of the calendar would leave it.
type AuditDate = Annotated[date, Field(ge=date(2000, 1, 1))]


class AuditPlanIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    scope: str = Field(min_length=1, max_length=2000)
    criteria: str = Field(min_length=1, max_length=2000)
    frameworks: list[Annotated[str, Field(max_length=100)]] = Field(
        default_factory=list, max_length=50
    )
    auditor: str = Field(default="", max_length=200)
    planned_on: AuditDate
    cancelled_reason: str = Field(default="", max_length=1000)

    _required = field_validator("title")(filled)
    _lines = field_validator("scope", "criteria")(filled_lines)
    _optional = field_validator("auditor", "cancelled_reason")(collapse)

    @field_validator("frameworks")
    @classmethod
    def each_once(cls, value: list[str]) -> list[str]:
        return sorted(set(value))


class AuditNewIn(AuditPlanIn):
    kind: AuditKind = "internal"


class AuditChangeIn(AuditPlanIn):
    version_id: uuid.UUID  # the one the form was opened on


class AuditFindingIn(BaseModel):
    kind: AuditFindingKind
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(min_length=1, max_length=2000)

    _required = field_validator("title")(filled)
    _lines = field_validator("detail")(filled_lines)


class AuditFindingActionIn(ActionPlanIn):
    framework_key: str = Field(max_length=100)
    requirement_code: str | None = Field(default=None, max_length=100)


class FindingCauseIn(BaseModel):
    cause: str = Field(min_length=1, max_length=2000)

    _lines = field_validator("cause")(filled_lines)


class FindingCheckIn(BaseModel):
    worked: bool
    note: str = Field(min_length=1, max_length=2000)  # what was looked at

    _lines = field_validator("note")(filled_lines)


class NextAuditIn(BaseModel):
    kind: ExternalKind
    title: str = Field(min_length=1, max_length=200)
    planned_on: AuditDate

    _required = field_validator("title")(filled)


class AuditReportIn(BaseModel):
    finished_on: AuditDate
    auditor: str = Field(min_length=1, max_length=200)
    independence: str = Field(default="", max_length=1000)  # an internal audit needs it
    conclusion: str = Field(min_length=1, max_length=3000)
    report_url: str | None = Field(
        default=None, min_length=9, max_length=2000, pattern=r"^https://\S+$"
    )
    # Of an external audit only, as whoever audited gave them.
    answers_due_on: date | None = None
    certificate_until: date | None = None
    next_audit: NextAuditIn | None = None

    _required = field_validator("auditor")(filled)
    _lines = field_validator("conclusion")(filled_lines)

    @field_validator("independence")
    @classmethod
    def independence_text(cls, value: str) -> str:
        return filled_lines(value) if value.strip() else ""

    @model_validator(mode="after")
    def later_dates(self) -> "AuditReportIn":
        after = (self.certificate_until, self.next_audit and self.next_audit.planned_on)
        if any(d and d <= self.finished_on for d in after) or (
            self.answers_due_on and self.answers_due_on < self.finished_on
        ):
            raise ValueError("what follows the audit is dated after it")
        return self

    @field_validator("finished_on")
    @classmethod
    def not_future(cls, value: date) -> date:
        if value > local_today():
            raise ValueError("the date is in the future")
        return value

    @field_validator("report_url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        return None if value is None else refuse_credential_link(value)


class AuditPlan(BaseModel):
    title: str
    scope: str
    criteria: str
    frameworks: list[str]
    auditor: str
    planned_on: date
    cancelled_reason: str


class AuditVersionOut(AuditPlan):
    recorded_at: datetime


class AuditFindingAction(BaseModel):
    """The corrective action a finding opened, as it stands in its framework."""

    id: uuid.UUID
    framework_key: str
    status: ActionStatus
    owner_user_id: uuid.UUID | None
    due_on: date | None


class AuditFindingFollowup(BaseModel):
    """The cause somebody gave, or a check of whether the correction worked."""

    kind: Literal["cause", "check"]
    note: str
    worked: bool | None
    recorded_at: datetime


class AuditFindingOut(BaseModel):
    id: uuid.UUID
    kind: AuditFindingKind
    title: str
    detail: str
    recorded_at: datetime
    withdrawn_at: datetime | None
    action: AuditFindingAction | None
    state: FindingState | None  # None for an observation or a withdrawn finding
    followups: list[AuditFindingFollowup]  # latest first


class AuditReportOut(BaseModel):
    finished_on: date
    auditor: str
    independence: str
    conclusion: str
    report_url: str | None
    answers_due_on: date | None
    certificate_until: date | None
    recorded_at: datetime


class InternalAuditSummary(AuditPlan):
    id: uuid.UUID
    kind: AuditKind
    version_id: uuid.UUID
    created_at: datetime
    report: AuditReportOut | None
    major: int  # findings not withdrawn
    minor: int
    observations: int
    without_action: int  # nonconformities nobody answered: no action or, if external, no cause
    to_check: int  # nonconformities whose correction is done and nobody checked
    not_closed: int  # nonconformities in any state but closed, the two above included


class InternalAuditOut(InternalAuditSummary):
    findings: list[AuditFindingOut]
    versions: list[AuditVersionOut]  # latest first


_PLAN = tuple(AuditPlan.model_fields)


@dataclass(frozen=True, slots=True)
class AuditRow:
    audit: InternalAudit
    plan: InternalAuditVersion
    report: InternalAuditReport | None
    findings: list[InternalAuditFinding]
    followups: dict[uuid.UUID, list[InternalAuditFollowup]]  # by finding, latest first
    actions: dict[uuid.UUID, tuple[str, CorrectiveActionOut]]

    @property
    def external(self) -> bool:
        return self.audit.kind != "internal"

    @property
    def open(self) -> bool:
        return self.report is None and not self.plan.cancelled_reason

    def covers(self, framework_key: str) -> bool:
        """An audit that names no framework is of all of them, as in the dossier."""
        return not self.plan.frameworks or framework_key in self.plan.frameworks

    def state(self, finding: InternalAuditFinding) -> FindingState | None:
        if finding.withdrawn_at is not None or finding.kind == "observation":
            return None
        action = self.actions[finding.action_id][1] if finding.action_id else None
        followups = self.followups.get(finding.id, [])
        return finding_state(
            needs_cause=self.external,
            has_cause=any(f.kind == "cause" for f in followups),
            action=action.status if action else None,
            action_changed_at=action.history[0].recorded_at if action else None,
            worked_at=next((f.recorded_at for f in followups if f.worked), None),
        )


def audit_rows(session: Session, org: uuid.UUID, only: uuid.UUID | None = None) -> list[AuditRow]:
    """Audits with their current plan, report and findings: the latest planned date first."""
    audits = select(InternalAudit).where(InternalAudit.organization_id == org)
    versions = (
        select(InternalAuditVersion)
        .where(InternalAuditVersion.organization_id == org)
        .ext(distinct_on(InternalAuditVersion.audit_id))
        .order_by(
            InternalAuditVersion.audit_id,
            InternalAuditVersion.recorded_at.desc(),
            InternalAuditVersion.id.desc(),
        )
    )
    reports = select(InternalAuditReport).where(InternalAuditReport.organization_id == org)
    findings = (
        select(InternalAuditFinding)
        .where(InternalAuditFinding.organization_id == org)
        .order_by(InternalAuditFinding.recorded_at, InternalAuditFinding.id)
    )
    if only is not None:
        audits = audits.where(InternalAudit.id == only)
        versions = versions.where(InternalAuditVersion.audit_id == only)
        reports = reports.where(InternalAuditReport.audit_id == only)
        findings = findings.where(InternalAuditFinding.audit_id == only)
    found_audits = session.scalars(audits).all()  # first: one planned meanwhile is not listed yet
    plan = {v.audit_id: v for v in session.scalars(versions)}
    report = {r.audit_id: r for r in session.scalars(reports)}
    found: dict[uuid.UUID, list[InternalAuditFinding]] = defaultdict(list)
    for finding in session.scalars(findings):
        found[finding.audit_id].append(finding)
    every = [f for rows in found.values() for f in rows]
    followups = _followups(session, org, [f.id for f in every])
    actions = actions_by_id(session, org, [f.action_id for f in every if f.action_id])
    rows = [
        AuditRow(a, plan[a.id], report.get(a.id), found[a.id], followups, actions)
        for a in found_audits
    ]
    return sorted(rows, key=lambda r: (r.plan.planned_on, r.audit.id), reverse=True)


def _followups(
    session: Session, org: uuid.UUID, findings: list[uuid.UUID]
) -> dict[uuid.UUID, list[InternalAuditFollowup]]:
    out: dict[uuid.UUID, list[InternalAuditFollowup]] = defaultdict(list)
    if findings:
        row = InternalAuditFollowup
        for followup in session.scalars(
            select(row)
            .where(row.organization_id == org, row.finding_id.in_(findings))
            .order_by(row.recorded_at.desc(), row.id.desc())
        ):
            out[followup.finding_id].append(followup)
    return out


def audit_row(session: Session, org: uuid.UUID, audit_id: uuid.UUID) -> AuditRow:
    rows = audit_rows(session, org, audit_id)
    if not rows:
        raise _error(404, "compliance.audit_not_found")
    return rows[0]


def _lock(session: Session, audit_id: uuid.UUID) -> None:
    """Changes to one audit run one at a time, each on the state the last one left: the lock is
    held until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"internal_audit:{audit_id}"},
    )


def _open_row(session: Session, org: uuid.UUID, audit_id: uuid.UUID) -> AuditRow:
    """An audit whose findings or conclusion are about to change."""
    _lock(session, audit_id)
    row = audit_row(session, org, audit_id)
    if row.report is not None:
        raise _error(409, "compliance.audit_concluded")
    if row.plan.cancelled_reason:
        raise _error(409, "compliance.audit_cancelled")
    return row


def _finding(row: AuditRow, finding_id: uuid.UUID) -> InternalAuditFinding:
    found = next((f for f in row.findings if f.id == finding_id), None)
    if found is None:
        raise _error(404, "compliance.audit_finding_not_found")
    if found.withdrawn_at is not None:
        raise _error(409, "compliance.audit_finding_withdrawn")
    if found.action_id is not None:
        raise _error(409, "compliance.audit_finding_has_action")
    return found


def _summary(row: AuditRow) -> InternalAuditSummary:
    kinds = Counter(f.kind for f in row.findings if f.withdrawn_at is None)
    states = Counter(state for f in row.findings if (state := row.state(f)))
    return InternalAuditSummary(
        id=row.audit.id,
        kind=cast(AuditKind, row.audit.kind),
        version_id=row.plan.id,
        created_at=row.audit.created_at,
        **{k: getattr(row.plan, k) for k in _PLAN},
        report=AuditReportOut.model_validate(row.report, from_attributes=True)
        if row.report
        else None,
        major=kinds["major"],
        minor=kinds["minor"],
        observations=kinds["observation"],
        without_action=states["unanswered"],
        to_check=states["to_check"],
        not_closed=states.total() - states["closed"],
    )


def _out(session: Session, org: uuid.UUID, audit_id: uuid.UUID) -> InternalAuditOut:
    row = audit_row(session, org, audit_id)

    def finding_out(f: InternalAuditFinding) -> AuditFindingOut:
        action = None
        if f.action_id is not None:
            framework, state = row.actions[f.action_id]
            action = AuditFindingAction(
                framework_key=framework,
                **state.model_dump(include={"id", "status", "owner_user_id", "due_on"}),
            )
        return AuditFindingOut(
            id=f.id,
            kind=cast(AuditFindingKind, f.kind),
            title=f.title,
            detail=f.detail,
            recorded_at=f.recorded_at,
            withdrawn_at=f.withdrawn_at,
            action=action,
            state=row.state(f),
            followups=[
                AuditFindingFollowup.model_validate(x, from_attributes=True)
                for x in row.followups.get(f.id, [])
            ],
        )

    versions = session.scalars(
        select(InternalAuditVersion)
        .where(
            InternalAuditVersion.organization_id == org, InternalAuditVersion.audit_id == audit_id
        )
        .order_by(InternalAuditVersion.recorded_at.desc(), InternalAuditVersion.id.desc())
    )
    return InternalAuditOut(
        **_summary(row).model_dump(),
        findings=[finding_out(f) for f in row.findings],
        versions=[AuditVersionOut.model_validate(v, from_attributes=True) for v in versions],
    )


# --- what falls due ------------------------------------------------------------------------


type AuditDueKind = Literal[
    "internal_audit",
    "external_audit",
    "audit_finding",
    "audit_finding_check",
    "audit_next",
    "audit_certificate",
]


@dataclass(frozen=True, slots=True)
class AuditDue:
    kind: AuditDueKind
    audit_id: uuid.UUID
    title: str
    due_on: date | None  # None for what has no date: it waits from the day it is known
    finding_id: uuid.UUID | None = None


def audit_dues(session: Session, org: uuid.UUID) -> list[AuditDue]:
    """Audits still to be done, on their planned date; nonconformities of concluded audits that
    nobody answered, or whose correction nobody checked; and, after an external audit, the next
    one and the end of the certificate. Callers pick the window, except for a nonconformity,
    which waits from the day it is known."""
    rows = audit_rows(session, org)
    out: list[AuditDue] = []
    for row in rows:
        if row.report is not None:
            for f in row.findings:
                state = row.state(f)
                if state == "unanswered":
                    answer_by = row.report.answers_due_on
                    out.append(AuditDue("audit_finding", row.audit.id, f.title, answer_by, f.id))
                elif state == "to_check":
                    out.append(AuditDue("audit_finding_check", row.audit.id, f.title, None, f.id))
        elif row.open:
            kind: AuditDueKind = "external_audit" if row.external else "internal_audit"
            out.append(AuditDue(kind, row.audit.id, row.plan.title, row.plan.planned_on))
    return out + _after_external(rows, not_followed(session, org))


def last_external(rows: list[AuditRow], framework_key: str) -> AuditRow | None:
    """The external audit of a framework that finished last."""
    done = [r for r in rows if r.external and r.report and framework_key in r.plan.frameworks]
    return max(
        done,
        key=lambda r: (r.report.finished_on, r.report.recorded_at) if r.report else (),
        default=None,
    )


def _after_external(rows: list[AuditRow], left: set[str]) -> list[AuditDue]:
    """What an external audit leaves for later, once per audit however many frameworks it covers.
    A framework the organization no longer follows asks for nothing."""
    keys = {k for r in rows if r.external for k in r.plan.frameworks} - left
    planned = {k for r in rows if r.external and r.open for k in r.plan.frameworks}
    out: dict[tuple[str, uuid.UUID], AuditDue] = {}
    for key in sorted(keys):
        last = last_external(rows, key)
        if last and key not in planned:
            out["next", last.audit.id] = AuditDue(
                "audit_next", last.audit.id, last.plan.title, None
            )
        # A renewal finished without its date ends the earlier certificate all the same.
        certified = [
            r
            for r in rows
            if r.audit.kind in ("certification", "renewal")
            or (r.report and r.report.certificate_until)
        ]
        holder = last_external(certified, key)
        if holder and holder.report and holder.report.certificate_until:
            out["certificate", holder.audit.id] = AuditDue(
                "audit_certificate",
                holder.audit.id,
                holder.plan.title,
                holder.report.certificate_until,
            )
    return list(out.values())


# --- routes --------------------------------------------------------------------------------


@router.get("")
def list_internal_audits(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[InternalAuditSummary]:
    return [_summary(row) for row in audit_rows(session, member.organization_id)]


@router.get("/{audit_id}")
def read_internal_audit(
    audit_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> InternalAuditOut:
    return _out(session, member.organization_id, audit_id)


def _add_version(session: Session, member: Member, audit_id: uuid.UUID, body: AuditPlanIn) -> None:
    session.add(
        InternalAuditVersion(
            organization_id=member.organization_id,
            audit_id=audit_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
            **body.model_dump(include=set(_PLAN)),
        )
    )
    session.flush()


def _record(
    session: Session, member: Member, audit: InternalAudit, verb: str, **metadata: str
) -> None:
    family = "internal_audit" if audit.kind == "internal" else "external_audit"
    record(
        session,
        organization_id=member.organization_id,
        action=f"{family}.{verb}",
        target_type="internal_audit",
        target_id=str(audit.id),
        actor_user_id=member.user_id,
        metadata=dict(metadata),
    )


@router.post("", status_code=201)
def plan_internal_audit(
    body: AuditNewIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> InternalAuditOut:
    for key in body.frameworks:
        framework_in_plan(key, member, session)
    audit_id = _plan(session, member, body.kind, body)
    return _out(session, member.organization_id, audit_id)


def _names_a_framework(kind: str, frameworks: list[str]) -> None:
    if kind != "internal" and not frameworks:  # its date is a framework's audit date
        raise _error(422, "compliance.audit_needs_framework")


def _plan(session: Session, member: Member, kind: AuditKind, body: AuditPlanIn) -> uuid.UUID:
    _names_a_framework(kind, body.frameworks)
    audit = InternalAudit(
        organization_id=member.organization_id, kind=kind, created_by=member.user_id
    )
    session.add(audit)
    session.flush()
    _add_version(session, member, audit.id, body)
    _record(session, member, audit, "created", kind=kind)
    if kind != "internal":
        refresh_audit_dates(session, member, body.frameworks)
    return audit.id


@router.put("/{audit_id}")
def change_internal_audit(
    audit_id: uuid.UUID,
    body: AuditChangeIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> InternalAuditOut:
    """The whole plan, as a new version; saving without a change records nothing."""
    org = member.organization_id
    _lock(session, audit_id)
    row = audit_row(session, org, audit_id)
    if row.report is not None:
        raise _error(409, "compliance.audit_concluded")
    if body.version_id != row.plan.id:  # saving would undo what someone else changed
        raise _error(409, "compliance.audit_changed")
    _names_a_framework(row.audit.kind, body.frameworks)
    for key in set(body.frameworks) - set(row.plan.frameworks):  # one the plan lost may stay named
        framework_in_plan(key, member, session)
    changed = [k for k in _PLAN if getattr(row.plan, k) != getattr(body, k)]
    if changed:
        _add_version(session, member, audit_id, body)
        _record(session, member, row.audit, "updated", fields=" ".join(changed))
        # One that stays cancelled leaves the date alone: it may have been set by hand since.
        if row.external and (row.open or not body.cancelled_reason):
            refresh_audit_dates(session, member, {*row.plan.frameworks, *body.frameworks})
    return _out(session, org, audit_id)


@router.post("/{audit_id}/findings", status_code=201)
def record_finding(
    audit_id: uuid.UUID,
    body: AuditFindingIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> InternalAuditOut:
    org = member.organization_id
    row = _open_row(session, org, audit_id)
    finding = InternalAuditFinding(
        organization_id=org, audit_id=audit_id, recorded_by=member.user_id, **body.model_dump()
    )
    session.add(finding)
    session.flush()
    _record(session, member, row.audit, "finding_recorded", kind=body.kind, finding=str(finding.id))
    return _out(session, org, audit_id)


@router.post("/{audit_id}/findings/{finding_id}/withdraw")
def withdraw_finding(
    audit_id: uuid.UUID,
    finding_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> InternalAuditOut:
    org = member.organization_id
    row = _open_row(session, org, audit_id)
    finding = _finding(row, finding_id)
    _update_finding(session, finding, withdrawn_at=datetime.now(UTC), withdrawn_by=member.user_id)
    _record(session, member, row.audit, "finding_withdrawn", finding=str(finding_id))
    return _out(session, org, audit_id)


def _update_finding(session: Session, finding: InternalAuditFinding, **values: object) -> None:
    session.execute(
        update(InternalAuditFinding)
        .where(
            InternalAuditFinding.organization_id == finding.organization_id,
            InternalAuditFinding.id == finding.id,
        )
        .values(**values)
    )
    session.expire_all()


@router.post("/{audit_id}/findings/{finding_id}/action", status_code=201)
def open_finding_action(
    audit_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: AuditFindingActionIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> InternalAuditOut:
    """Before or after the conclusion: the follow-up outlives the audit."""
    org = member.organization_id
    _lock(session, audit_id)
    row = audit_row(session, org, audit_id)
    finding = _finding(row, finding_id)
    framework_in_plan(body.framework_key, member, session)
    action = open_corrective_action(
        session,
        member,
        body.framework_key,
        ActionIn(
            title=finding.title,
            detail=finding.detail,
            requirement_code=body.requirement_code,
            owner_user_id=body.owner_user_id,
            starts_on=body.starts_on,
            due_on=body.due_on,
        ),
    )
    _update_finding(session, finding, action_id=action.id)
    _record(
        session,
        member,
        row.audit,
        "finding_actioned",
        finding=str(finding_id),
        corrective_action=str(action.id),
    )
    return _out(session, org, audit_id)


def _nonconformity(row: AuditRow, finding_id: uuid.UUID) -> InternalAuditFinding:
    """A finding with a cause and a correction to check: not withdrawn, nor an observation."""
    found = next((f for f in row.findings if f.id == finding_id), None)
    if found is None:
        raise _error(404, "compliance.audit_finding_not_found")
    if row.state(found) is None:
        raise _error(409, "compliance.audit_finding_no_followup")
    return found


def _follow_up(  # noqa: PLR0913 - one row: of what, by whom and what it says
    session: Session,
    member: Member,
    row: AuditRow,
    finding: InternalAuditFinding,
    note: str,
    worked: bool | None = None,
) -> None:
    kind = "cause" if worked is None else "check"
    session.add(
        InternalAuditFollowup(
            organization_id=member.organization_id,
            finding_id=finding.id,
            kind=kind,
            note=note,
            worked=worked,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last one is the latest
        )
    )
    session.flush()
    verb = "finding_cause" if worked is None else "finding_checked"
    result = {} if worked is None else {"worked": str(worked).lower()}
    _record(session, member, row.audit, verb, finding=str(finding.id), **result)


@router.post("/{audit_id}/findings/{finding_id}/cause", status_code=201)
def record_finding_cause(
    audit_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: FindingCauseIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> InternalAuditOut:
    """Before or after the conclusion. A new cause replaces the last one, and both are kept."""
    org = member.organization_id
    _lock(session, audit_id)
    row = audit_row(session, org, audit_id)
    _follow_up(session, member, row, _nonconformity(row, finding_id), body.cause)
    return _out(session, org, audit_id)


@router.post("/{audit_id}/findings/{finding_id}/check", status_code=201)
def check_finding(
    audit_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: FindingCheckIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> InternalAuditOut:
    """Whether the correction worked, once it is done. If it did not, the work opens again."""
    org = member.organization_id
    _lock(session, audit_id)
    row = audit_row(session, org, audit_id)
    finding = _nonconformity(row, finding_id)
    if row.state(finding) != "to_check" or finding.action_id is None:
        raise _error(409, "compliance.audit_finding_not_to_check")
    _follow_up(session, member, row, finding, body.note, body.worked)
    if not body.worked:
        framework = row.actions[finding.action_id][0]
        reopen_action(
            session, member, Parent(framework), finding.action_id, ActionNoteIn(note=body.note)
        )
    return _out(session, org, audit_id)


def _statement(
    lang: Language, summary: InternalAuditSummary, body: AuditReportIn, email: str
) -> str:
    def say(key: str, **values: object) -> str:
        return words(lang, f"internal_audits.{key}").format(**values)

    return sentences(
        [
            say(
                "concluded",
                title=summary.title,
                date=body.finished_on.isoformat(),
                email=email,
            ),
            say("scope", text=summary.scope),
            say("criteria", text=summary.criteria),
            say("auditor", name=body.auditor, independence=body.independence),
            say(
                "findings",
                major=summary.major,
                minor=summary.minor,
                observations=summary.observations,
            ),
            say("conclusion", text=body.conclusion),
        ]
    )


def _attest(
    session: Session, member: Member, summary: InternalAuditSummary, body: AuditReportIn
) -> None:
    """Only an internal audit is evidence: an external one is not what the control asks for."""
    email, lang = signer(session, member.organization_id, member.user_id)
    record_attestation(
        session,
        organization_id=member.organization_id,
        author=member.user_id,
        control_key=AUDIT_CONTROL,
        title=words(lang, "internal_audits.title").format(title=summary.title),
        statement=_statement(lang, summary, body, email),
        reference_url=body.report_url,
    )


def _plan_next(session: Session, member: Member, row: AuditRow, body: AuditReportIn) -> None:
    """The audit after this one, with the same scope: the cycle goes on without starting over."""
    if body.next_audit is None:
        return
    plan = AuditPlanIn(
        title=body.next_audit.title,
        scope=row.plan.scope,
        criteria=row.plan.criteria,
        frameworks=row.plan.frameworks,
        auditor=body.auditor,
        planned_on=body.next_audit.planned_on,
    )
    _plan(session, member, body.next_audit.kind, plan)


@router.post("/{audit_id}/conclude", status_code=201)
def conclude_internal_audit(
    audit_id: uuid.UUID,
    body: AuditReportIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> InternalAuditOut:
    org = member.organization_id
    row = _open_row(session, org, audit_id)
    if not row.external and not body.independence:
        raise _error(422, "compliance.audit_needs_independence")
    if not row.external and (body.answers_due_on or body.certificate_until or body.next_audit):
        raise _error(422, "compliance.audit_not_external")
    session.add(
        InternalAuditReport(
            organization_id=org,
            audit_id=audit_id,
            recorded_by=member.user_id,
            **body.model_dump(exclude={"next_audit"}),
        )
    )
    session.flush()
    summary = _summary(row)
    if row.external:
        if body.next_audit:
            _plan_next(session, member, row, body)
        refresh_audit_dates(session, member, row.plan.frameworks)
    else:
        _attest(session, member, summary, body)
    _record(
        session,
        member,
        row.audit,
        "concluded",
        major=str(summary.major),
        minor=str(summary.minor),
        observations=str(summary.observations),
    )
    return _out(session, org, audit_id)
