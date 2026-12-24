"""Internal audits (internal-audits spec): the programme, what each audit found and its conclusion.

One generic model: an audit names the frameworks it covers as data (rule 9). The conclusion writes
an evidence statement on the common control. Atesta never grades a finding or decides whether an
auditor is independent (ADR-005): it records what a person states. Titles, scopes, names and
findings are customer content: returned to members, never logged or copied into audit metadata.
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.corrective import (
    ActionIn,
    ActionPlanIn,
    ActionStatus,
    actions_by_id,
    open_corrective_action,
)
from atesta_api.modules.compliance.models import (
    InternalAudit,
    InternalAuditFinding,
    InternalAuditReport,
    InternalAuditVersion,
)
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.suppliers import MADRID
from atesta_api.modules.compliance.text import collapse, filled, filled_lines, sentences
from atesta_api.modules.evidence.api import record_attestation, refuse_credential_link
from atesta_api.modules.identity.api import Member, Role, person, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(prefix="/api/v1/orgs/{org_id}/internal-audits", tags=["compliance"])

AUDIT_CONTROL = "ctl.internal_audit_review"

type AuditFindingKind = Literal["major", "minor", "observation"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _today() -> date:
    return datetime.now(MADRID).date()


class AuditPlanIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    scope: str = Field(min_length=1, max_length=2000)
    criteria: str = Field(min_length=1, max_length=2000)
    frameworks: list[Annotated[str, Field(max_length=100)]] = Field(
        default_factory=list, max_length=50
    )
    auditor: str = Field(default="", max_length=200)
    planned_on: date
    cancelled_reason: str = Field(default="", max_length=1000)

    _required = field_validator("title")(filled)
    _lines = field_validator("scope", "criteria")(filled_lines)
    _optional = field_validator("auditor", "cancelled_reason")(collapse)

    @field_validator("frameworks")
    @classmethod
    def each_once(cls, value: list[str]) -> list[str]:
        return sorted(set(value))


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


class AuditReportIn(BaseModel):
    finished_on: date
    auditor: str = Field(min_length=1, max_length=200)
    independence: str = Field(min_length=1, max_length=1000)
    conclusion: str = Field(min_length=1, max_length=3000)
    report_url: str | None = Field(
        default=None, min_length=9, max_length=2000, pattern=r"^https://\S+$"
    )

    _required = field_validator("auditor")(filled)
    _lines = field_validator("independence", "conclusion")(filled_lines)

    @field_validator("finished_on")
    @classmethod
    def not_future(cls, value: date) -> date:
        if value > _today():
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


class AuditFindingOut(BaseModel):
    id: uuid.UUID
    kind: AuditFindingKind
    title: str
    detail: str
    recorded_at: datetime
    withdrawn_at: datetime | None
    action: AuditFindingAction | None


class AuditReportOut(BaseModel):
    finished_on: date
    auditor: str
    independence: str
    conclusion: str
    report_url: str | None
    recorded_at: datetime


class InternalAuditSummary(AuditPlan):
    id: uuid.UUID
    version_id: uuid.UUID
    created_at: datetime
    report: AuditReportOut | None
    major: int  # findings not withdrawn
    minor: int
    observations: int
    without_action: int  # nonconformities with no corrective action


class InternalAuditOut(InternalAuditSummary):
    findings: list[AuditFindingOut]
    versions: list[AuditVersionOut]  # latest first


_PLAN = tuple(AuditPlan.model_fields)


def _unanswered(finding: InternalAuditFinding) -> bool:
    return (
        finding.withdrawn_at is None and finding.kind != "observation" and finding.action_id is None
    )


@dataclass(frozen=True, slots=True)
class _Row:
    audit: InternalAudit
    plan: InternalAuditVersion
    report: InternalAuditReport | None
    findings: list[InternalAuditFinding]


def _rows(session: Session, org: uuid.UUID, only: uuid.UUID | None = None) -> list[_Row]:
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
    rows = [_Row(a, plan[a.id], report.get(a.id), found[a.id]) for a in found_audits]
    return sorted(rows, key=lambda r: (r.plan.planned_on, r.audit.id), reverse=True)


def _row(session: Session, org: uuid.UUID, audit_id: uuid.UUID) -> _Row:
    rows = _rows(session, org, audit_id)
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


def _open_row(session: Session, org: uuid.UUID, audit_id: uuid.UUID) -> _Row:
    """An audit whose findings or conclusion are about to change."""
    _lock(session, audit_id)
    row = _row(session, org, audit_id)
    if row.report is not None:
        raise _error(409, "compliance.audit_concluded")
    if row.plan.cancelled_reason:
        raise _error(409, "compliance.audit_cancelled")
    return row


def _finding(row: _Row, finding_id: uuid.UUID) -> InternalAuditFinding:
    found = next((f for f in row.findings if f.id == finding_id), None)
    if found is None:
        raise _error(404, "compliance.audit_finding_not_found")
    if found.withdrawn_at is not None:
        raise _error(409, "compliance.audit_finding_withdrawn")
    if found.action_id is not None:
        raise _error(409, "compliance.audit_finding_has_action")
    return found


def _summary(row: _Row) -> InternalAuditSummary:
    kinds = Counter(f.kind for f in row.findings if f.withdrawn_at is None)
    return InternalAuditSummary(
        id=row.audit.id,
        version_id=row.plan.id,
        created_at=row.audit.created_at,
        **{k: getattr(row.plan, k) for k in _PLAN},
        report=AuditReportOut.model_validate(row.report, from_attributes=True)
        if row.report
        else None,
        major=kinds["major"],
        minor=kinds["minor"],
        observations=kinds["observation"],
        without_action=sum(_unanswered(f) for f in row.findings),
    )


def _out(session: Session, org: uuid.UUID, audit_id: uuid.UUID) -> InternalAuditOut:
    row = _row(session, org, audit_id)
    actions = actions_by_id(session, org, [f.action_id for f in row.findings if f.action_id])

    def finding_out(f: InternalAuditFinding) -> AuditFindingOut:
        action = None
        if f.action_id is not None:
            framework, state = actions[f.action_id]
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


@dataclass(frozen=True, slots=True)
class AuditDue:
    kind: Literal["internal_audit", "audit_finding"]
    audit_id: uuid.UUID
    title: str
    due_on: date | None  # None only for a finding with no corrective action
    finding_id: uuid.UUID | None = None


def audit_dues(session: Session, org: uuid.UUID) -> list[AuditDue]:
    """Audits still to be done, on their planned date, and nonconformities of concluded audits
    that nobody turned into a corrective action; callers pick the window."""
    out: list[AuditDue] = []
    for row in _rows(session, org):
        if row.report is not None:
            out += [
                AuditDue("audit_finding", row.audit.id, f.title, None, f.id)
                for f in row.findings
                if _unanswered(f)
            ]
        elif not row.plan.cancelled_reason:
            out.append(
                AuditDue("internal_audit", row.audit.id, row.plan.title, row.plan.planned_on)
            )
    return out


# --- routes --------------------------------------------------------------------------------


@router.get("")
def list_internal_audits(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[InternalAuditSummary]:
    return [_summary(row) for row in _rows(session, member.organization_id)]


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
    session: Session, member: Member, audit_id: uuid.UUID, verb: str, **metadata: str
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"internal_audit.{verb}",
        target_type="internal_audit",
        target_id=str(audit_id),
        actor_user_id=member.user_id,
        metadata=dict(metadata),
    )


@router.post("", status_code=201)
def plan_internal_audit(
    body: AuditPlanIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> InternalAuditOut:
    for key in body.frameworks:
        framework_in_plan(key, member, session)
    audit = InternalAudit(organization_id=member.organization_id, created_by=member.user_id)
    session.add(audit)
    session.flush()
    _add_version(session, member, audit.id, body)
    _record(session, member, audit.id, "created")
    return _out(session, member.organization_id, audit.id)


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
    row = _row(session, org, audit_id)
    if row.report is not None:
        raise _error(409, "compliance.audit_concluded")
    if body.version_id != row.plan.id:  # saving would undo what someone else changed
        raise _error(409, "compliance.audit_changed")
    for key in set(body.frameworks) - set(row.plan.frameworks):  # one the plan lost may stay named
        framework_in_plan(key, member, session)
    changed = [k for k in _PLAN if getattr(row.plan, k) != getattr(body, k)]
    if changed:
        _add_version(session, member, audit_id, body)
        _record(session, member, audit_id, "updated", fields=" ".join(changed))
    return _out(session, org, audit_id)


@router.post("/{audit_id}/findings", status_code=201)
def record_finding(
    audit_id: uuid.UUID,
    body: AuditFindingIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> InternalAuditOut:
    org = member.organization_id
    _open_row(session, org, audit_id)
    finding = InternalAuditFinding(
        organization_id=org, audit_id=audit_id, recorded_by=member.user_id, **body.model_dump()
    )
    session.add(finding)
    session.flush()
    _record(session, member, audit_id, "finding_recorded", kind=body.kind, finding=str(finding.id))
    return _out(session, org, audit_id)


@router.post("/{audit_id}/findings/{finding_id}/withdraw")
def withdraw_finding(
    audit_id: uuid.UUID,
    finding_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> InternalAuditOut:
    org = member.organization_id
    finding = _finding(_open_row(session, org, audit_id), finding_id)
    _update_finding(session, finding, withdrawn_at=datetime.now(UTC), withdrawn_by=member.user_id)
    _record(session, member, audit_id, "finding_withdrawn", finding=str(finding_id))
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
    finding = _finding(_row(session, org, audit_id), finding_id)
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
            due_on=body.due_on,
        ),
    )
    _update_finding(session, finding, action_id=action.id)
    _record(
        session,
        member,
        audit_id,
        "finding_actioned",
        finding=str(finding_id),
        corrective_action=str(action.id),
    )
    return _out(session, org, audit_id)


def _statement(lang: Locale, summary: InternalAuditSummary, body: AuditReportIn, email: str) -> str:
    def say(key: str, **values: object) -> str:
        return message(lang, f"internal_audits.{key}").format(**values)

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


@router.post("/{audit_id}/conclude", status_code=201)
def conclude_internal_audit(
    audit_id: uuid.UUID,
    body: AuditReportIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> InternalAuditOut:
    org = member.organization_id
    row = _open_row(session, org, audit_id)
    session.add(
        InternalAuditReport(
            organization_id=org,
            audit_id=audit_id,
            recorded_by=member.user_id,
            **body.model_dump(),
        )
    )
    session.flush()
    email, locale = person(session, member.user_id)
    lang = cast(Locale, locale if locale in ("es", "en") else "es")
    summary = _summary(row)
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=AUDIT_CONTROL,
        title=message(lang, "internal_audits.title").format(title=summary.title),
        statement=_statement(lang, summary, body, email),
        reference_url=body.report_url,
    )
    _record(
        session,
        member,
        audit_id,
        "concluded",
        major=str(summary.major),
        minor=str(summary.minor),
        observations=str(summary.observations),
    )
    return _out(session, org, audit_id)
