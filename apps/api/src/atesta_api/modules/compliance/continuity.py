"""Business continuity (business-continuity spec): each service's impact analysis and plan, who
approved them, and the tests of the plan.

One generic model with no framework in it (rule 9). Approvals and tests write an evidence statement
on the common control. Atesta never proposes an impact, an objective or an outcome (ADR-005): it
records what a person states and shows the times measured beside the objectives. Names, plans and
scenarios are customer content: returned to members, never logged or copied into audit metadata.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal, Self, cast

from atesta_core.dates import add_months, local_day
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import (
    IMPACTS,
    YEAR_MINUTES,
    ContinuityApproval,
    ContinuityService,
    ContinuityServiceVersion,
    ContinuityTest,
)
from atesta_api.modules.compliance.text import collapse_lines, filled, filled_lines, sentences
from atesta_api.modules.evidence.api import record_attestation, refuse_credential_link
from atesta_api.modules.identity.api import Member, Role, require_member, require_role, signer
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import words

router = APIRouter(prefix="/api/v1/orgs/{org_id}/continuity", tags=["compliance"])

CONTINUITY_CONTROL = "ctl.continuity_restore"

type ContinuityImpact = Literal["none", "low", "moderate", "severe"]
type ContinuityTestKind = Literal["restore", "switch", "desk"]
type ContinuityTestOutcome = Literal["worked", "with_problems", "failed"]
type Minutes = Annotated[int, Field(ge=0, le=YEAR_MINUTES)]
type Months = Annotated[int, Field(ge=1, le=36)]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _not_future(value: date) -> date:
    if value > local_today():
        raise ValueError("the date is in the future")
    return value


class ContinuityIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=1000)
    impact_4h: ContinuityImpact
    impact_1d: ContinuityImpact
    impact_3d: ContinuityImpact
    impact_1w: ContinuityImpact
    tolerated_minutes: Minutes
    rto_minutes: Minutes
    rpo_minutes: Minutes
    depends_on: str = Field(default="", max_length=2000)
    leader: str = Field(min_length=1, max_length=200)
    plan: str = Field(min_length=1, max_length=4000)
    plan_url: str | None = Field(
        default=None, min_length=9, max_length=2000, pattern=r"^https://\S+$"
    )
    review_months: Months
    test_months: Months
    ended_on: date | None = None

    _required = field_validator("name", "purpose", "leader")(filled)
    _lines = field_validator("plan")(filled_lines)
    _optional = field_validator("depends_on")(collapse_lines)

    @field_validator("plan_url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        return None if value is None else refuse_credential_link(value)

    @field_validator("ended_on")
    @classmethod
    def ended_already(cls, value: date | None) -> date | None:
        return None if value is None else _not_future(value)

    @model_validator(mode="after")
    def coherent(self) -> Self:
        impacts = [
            IMPACTS.index(i)
            for i in (self.impact_4h, self.impact_1d, self.impact_3d, self.impact_1w)
        ]
        if impacts != sorted(impacts):
            raise ValueError("the impact cannot fall as time passes")
        if self.rto_minutes > self.tolerated_minutes:
            raise ValueError("the recovery time is longer than the interruption tolerated")
        return self


class ContinuityChangeIn(ContinuityIn):
    version_id: uuid.UUID  # the one the form was opened on


class ContinuityApprovalIn(BaseModel):
    version_id: uuid.UUID
    approver_name: str = Field(min_length=1, max_length=200)
    approved_on: date

    _required = field_validator("approver_name")(filled)
    _past = field_validator("approved_on")(_not_future)


class ContinuityTestIn(BaseModel):
    tested_on: date
    kind: ContinuityTestKind
    scenario: str = Field(min_length=1, max_length=2000)
    outcome: ContinuityTestOutcome
    recovery_minutes: Minutes | None = None
    data_loss_minutes: Minutes | None = None
    improvements: str = Field(default="", max_length=2000)

    _required = field_validator("scenario")(filled_lines)
    _optional = field_validator("improvements")(collapse_lines)
    _past = field_validator("tested_on")(_not_future)

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.kind != "desk" and None in (self.recovery_minutes, self.data_loss_minutes):
            raise ValueError("a restore or a switch needs the times measured")
        if self.outcome != "worked" and not self.improvements:
            raise ValueError("say what has to improve")
        return self


class ContinuityPlan(BaseModel):
    name: str
    purpose: str
    impact_4h: ContinuityImpact
    impact_1d: ContinuityImpact
    impact_3d: ContinuityImpact
    impact_1w: ContinuityImpact
    tolerated_minutes: int
    rto_minutes: int
    rpo_minutes: int
    depends_on: str
    leader: str
    plan: str
    plan_url: str | None
    review_months: int
    test_months: int
    ended_on: date | None


class ContinuityVersionOut(ContinuityPlan):
    id: uuid.UUID
    recorded_at: datetime


class ContinuityApprovalOut(BaseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    approver_name: str
    approved_on: date
    recorded_at: datetime


class ContinuityTestOut(BaseModel):
    id: uuid.UUID
    tested_on: date
    kind: ContinuityTestKind
    scenario: str
    outcome: ContinuityTestOutcome
    recovery_minutes: int | None
    data_loss_minutes: int | None
    improvements: str
    rto_minutes: int  # the objectives of the version it tried
    rpo_minutes: int
    recorded_at: datetime


class ContinuitySummary(ContinuityPlan):
    id: uuid.UUID
    version_id: uuid.UUID
    created_at: datetime
    approval: ContinuityApprovalOut | None  # None when the analysis or the plan changed since
    next_review_on: date | None
    last_test: ContinuityTestOut | None
    next_test_on: date | None


class ContinuityOut(ContinuitySummary):
    versions: list[ContinuityVersionOut]  # latest first
    approvals: list[ContinuityApprovalOut]  # latest first
    tests: list[ContinuityTestOut]  # latest first


_PLAN = tuple(ContinuityPlan.model_fields)
# What an approval covers: changing only how often it is looked at, or its end, keeps it valid.
_APPROVED = tuple(k for k in _PLAN if k not in ("review_months", "test_months", "ended_on"))


@dataclass(frozen=True, slots=True)
class _Row:
    service: ContinuityService
    versions: list[ContinuityServiceVersion]  # all three, latest first
    approvals: list[ContinuityApproval]
    tests: list[ContinuityTest]

    @property
    def now(self) -> ContinuityServiceVersion:
        return self.versions[0]

    def in_force_on(self, day: date) -> ContinuityServiceVersion:
        """The version that day ended with; the first one if the service was recorded later."""
        return next(
            (v for v in self.versions if local_day(v.recorded_at) <= day),
            self.versions[-1],
        )

    @property
    def valid_approval(self) -> ContinuityApproval | None:
        valid = {
            v.id
            for v in self.versions
            if all(getattr(v, k) == getattr(self.now, k) for k in _APPROVED)
        }
        return next((a for a in self.approvals if a.version_id in valid), None)

    @property
    def next_review_on(self) -> date | None:
        approval = self.valid_approval
        return add_months(approval.approved_on, self.now.review_months) if approval else None

    @property
    def next_test_on(self) -> date | None:
        return add_months(self.tests[0].tested_on, self.now.test_months) if self.tests else None


def _rows(session: Session, org: uuid.UUID, only: uuid.UUID | None = None) -> list[_Row]:
    """Services with their history, by name.

    Read in this order, a service recorded meanwhile is not listed yet, and no approval or test
    names a version that is missing."""
    services = select(ContinuityService).where(ContinuityService.organization_id == org)
    versions = (
        select(ContinuityServiceVersion)
        .where(ContinuityServiceVersion.organization_id == org)
        .order_by(ContinuityServiceVersion.recorded_at.desc(), ContinuityServiceVersion.id.desc())
    )
    approvals = (
        select(ContinuityApproval)
        .where(ContinuityApproval.organization_id == org)
        .order_by(
            ContinuityApproval.approved_on.desc(),
            ContinuityApproval.recorded_at.desc(),
            ContinuityApproval.id.desc(),
        )
    )
    tests = (
        select(ContinuityTest)
        .where(ContinuityTest.organization_id == org)
        .order_by(
            ContinuityTest.tested_on.desc(),
            ContinuityTest.recorded_at.desc(),
            ContinuityTest.id.desc(),
        )
    )
    if only is not None:
        services = services.where(ContinuityService.id == only)
        versions = versions.where(ContinuityServiceVersion.service_id == only)
        approvals = approvals.where(ContinuityApproval.service_id == only)
        tests = tests.where(ContinuityTest.service_id == only)
    changed: dict[uuid.UUID, list[ContinuityServiceVersion]] = defaultdict(list)
    approved: dict[uuid.UUID, list[ContinuityApproval]] = defaultdict(list)
    tested: dict[uuid.UUID, list[ContinuityTest]] = defaultdict(list)
    found = session.scalars(services).all()
    for approval in session.scalars(approvals):
        approved[approval.service_id].append(approval)
    for test in session.scalars(tests):
        tested[test.service_id].append(test)
    for version in session.scalars(versions):
        changed[version.service_id].append(version)
    rows = [_Row(s, changed[s.id], approved[s.id], tested[s.id]) for s in found]
    return sorted(rows, key=lambda r: (r.now.name.casefold(), r.service.id))


def _row(session: Session, org: uuid.UUID, service_id: uuid.UUID) -> _Row:
    rows = _rows(session, org, service_id)
    if not rows:
        raise _error(404, "compliance.continuity_not_found")
    return rows[0]


def _locked_row(session: Session, org: uuid.UUID, service_id: uuid.UUID) -> _Row:
    """Changes to one service run one at a time, each on the state the last one left: the lock is
    held until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"continuity:{service_id}"},
    )
    return _row(session, org, service_id)


def _active_row(session: Session, org: uuid.UUID, service_id: uuid.UUID) -> _Row:
    row = _locked_row(session, org, service_id)
    if row.now.ended_on is not None:
        raise _error(409, "compliance.continuity_ended")
    return row


def _tests_out(row: _Row) -> list[ContinuityTestOut]:
    by_id = {v.id: v for v in row.versions}
    return [
        ContinuityTestOut(
            id=t.id,
            tested_on=t.tested_on,
            kind=cast(ContinuityTestKind, t.kind),
            scenario=t.scenario,
            outcome=cast(ContinuityTestOutcome, t.outcome),
            recovery_minutes=t.recovery_minutes,
            data_loss_minutes=t.data_loss_minutes,
            improvements=t.improvements,
            rto_minutes=by_id[t.version_id].rto_minutes,
            rpo_minutes=by_id[t.version_id].rpo_minutes,
            recorded_at=t.recorded_at,
        )
        for t in row.tests
    ]


def _approval_out(approval: ContinuityApproval) -> ContinuityApprovalOut:
    return ContinuityApprovalOut.model_validate(approval, from_attributes=True)


def _summary(row: _Row) -> ContinuitySummary:
    approval = row.valid_approval
    return ContinuitySummary(
        id=row.service.id,
        version_id=row.now.id,
        created_at=row.service.created_at,
        **{k: getattr(row.now, k) for k in _PLAN},
        approval=_approval_out(approval) if approval else None,
        next_review_on=row.next_review_on,
        last_test=next(iter(_tests_out(row)), None),
        next_test_on=row.next_test_on,
    )


def continuity_summaries(session: Session, org: uuid.UUID) -> list[ContinuitySummary]:
    """Every service, those that ended included, by name."""
    return [_summary(row) for row in _rows(session, org)]


def _out(session: Session, org: uuid.UUID, service_id: uuid.UUID) -> ContinuityOut:
    row = _row(session, org, service_id)
    return ContinuityOut(
        **_summary(row).model_dump(),
        versions=[
            ContinuityVersionOut.model_validate(v, from_attributes=True) for v in row.versions
        ],
        approvals=[_approval_out(a) for a in row.approvals],
        tests=_tests_out(row),
    )


# --- what falls due ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ContinuityDue:
    kind: Literal[
        "continuity_unapproved", "continuity_review", "continuity_untested", "continuity_test"
    ]
    service_id: uuid.UUID
    name: str
    due_on: date | None  # None when nothing was ever approved or tested


def continuity_dues(session: Session, org: uuid.UUID) -> list[ContinuityDue]:
    """What each service that has not ended still needs; callers pick the window."""
    out: list[ContinuityDue] = []
    for row in _rows(session, org):
        if row.now.ended_on is not None:
            continue
        service, name = row.service.id, row.now.name
        review, test = row.next_review_on, row.next_test_on
        if review is None:
            out.append(ContinuityDue("continuity_unapproved", service, name, None))
        else:
            out.append(ContinuityDue("continuity_review", service, name, review))
        if test is not None:
            out.append(ContinuityDue("continuity_test", service, name, test))
        elif review is not None:  # a plan nobody approved is not ready to be tested
            out.append(ContinuityDue("continuity_untested", service, name, None))
    return out


@dataclass(frozen=True, slots=True)
class ContinuityFailure:
    test_id: uuid.UUID
    service_id: uuid.UUID
    name: str
    tested_on: date
    outcome: ContinuityTestOutcome
    improvements: str


def continuity_failures(session: Session, org: uuid.UUID) -> list[ContinuityFailure]:
    """The services in use whose last test did not work (linked-records spec)."""
    return [
        ContinuityFailure(
            test_id=row.tests[0].id,
            service_id=row.service.id,
            name=row.now.name,
            tested_on=row.tests[0].tested_on,
            outcome=cast(ContinuityTestOutcome, row.tests[0].outcome),
            improvements=row.tests[0].improvements,
        )
        for row in _rows(session, org)
        if row.now.ended_on is None and row.tests and row.tests[0].outcome != "worked"
    ]


def tested_service(
    session: Session, org: uuid.UUID, test_id: uuid.UUID
) -> tuple[uuid.UUID, str] | tuple[None, None]:
    """The service a test was of, with the name it has now."""
    service_id = session.scalar(
        select(ContinuityTest.service_id).where(
            ContinuityTest.organization_id == org, ContinuityTest.id == test_id
        )
    )
    return (service_id, _row(session, org, service_id).now.name) if service_id else (None, None)


# --- routes --------------------------------------------------------------------------------


@router.get("")
def list_continuity(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[ContinuitySummary]:
    return continuity_summaries(session, member.organization_id)


@router.get("/{service_id}")
def read_continuity(
    service_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> ContinuityOut:
    return _out(session, member.organization_id, service_id)


def _add_version(
    session: Session, member: Member, service_id: uuid.UUID, body: ContinuityIn
) -> None:
    session.add(
        ContinuityServiceVersion(
            organization_id=member.organization_id,
            service_id=service_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
            **body.model_dump(include=set(_PLAN)),
        )
    )
    session.flush()


def _record(
    session: Session, member: Member, service_id: uuid.UUID, verb: str, **metadata: str
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"continuity.{verb}",
        target_type="continuity_service",
        target_id=str(service_id),
        actor_user_id=member.user_id,
        metadata=dict(metadata),
    )


@router.post("", status_code=201)
def create_continuity(
    body: ContinuityIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ContinuityOut:
    service = ContinuityService(organization_id=member.organization_id, created_by=member.user_id)
    session.add(service)
    session.flush()
    _add_version(session, member, service.id, body)
    _record(session, member, service.id, "created")
    return _out(session, member.organization_id, service.id)


@router.put("/{service_id}")
def change_continuity(
    service_id: uuid.UUID,
    body: ContinuityChangeIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ContinuityOut:
    """The whole analysis and plan, as a new version; saving without a change records nothing."""
    org = member.organization_id
    now = _locked_row(session, org, service_id).now
    if body.version_id != now.id:  # saving would undo what someone else changed
        raise _error(409, "compliance.continuity_changed")
    changed = [k for k in _PLAN if getattr(now, k) != getattr(body, k)]
    if changed:
        _add_version(session, member, service_id, body)
        _record(session, member, service_id, "updated", fields=" ".join(changed))
    return _out(session, org, service_id)


def _attest(
    session: Session,
    member: Member,
    name: str,
    kind: Literal["approval", "test"],
    parts: list[tuple[str, dict[str, object]]],
    reference_url: str | None = None,
) -> None:
    """An evidence statement in the language of what the organization shows."""
    email, lang = signer(session, member.organization_id, member.user_id)

    def say(key: str, values: dict[str, object]) -> str:
        named = {  # what a person chose reads as words
            k: words(lang, f"continuity.{v}") if k in ("kind", "outcome") else v
            for k, v in values.items()
        }
        return words(lang, f"continuity.{key}").format(name=name, email=email, **named)

    record_attestation(
        session,
        organization_id=member.organization_id,
        author=member.user_id,
        control_key=CONTINUITY_CONTROL,
        title=say(f"{kind}_title", {}),
        statement=sentences([say(key, values) for key, values in parts]),
        reference_url=reference_url,
    )


def _span(minutes: int) -> str:
    """4 h, 90 min: the same in both languages."""
    return f"{minutes // 60} h" if minutes and minutes % 60 == 0 else f"{minutes} min"


@router.post("/{service_id}/approvals", status_code=201)
def approve_continuity(
    service_id: uuid.UUID,
    body: ContinuityApprovalIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ContinuityOut:
    org = member.organization_id
    now = _active_row(session, org, service_id).now
    if body.version_id != now.id:  # what the approver read is not what is recorded now
        raise _error(409, "compliance.continuity_changed")
    session.add(
        ContinuityApproval(
            organization_id=org,
            service_id=service_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),
            **body.model_dump(),
        )
    )
    session.flush()
    _attest(
        session,
        member,
        now.name,
        "approval",
        [
            (
                "approved",
                {"approver": body.approver_name, "date": body.approved_on.isoformat()},
            ),
            (
                "objectives",
                {
                    "tolerated": _span(now.tolerated_minutes),
                    "rto": _span(now.rto_minutes),
                    "rpo": _span(now.rpo_minutes),
                },
            ),
            ("leader", {"text": now.leader}),
        ],
        now.plan_url,
    )
    _record(session, member, service_id, "approved")
    return _out(session, org, service_id)


@router.post("/{service_id}/tests", status_code=201)
def record_continuity_test(
    service_id: uuid.UUID,
    body: ContinuityTestIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ContinuityOut:
    org = member.organization_id
    row = _active_row(session, org, service_id)
    tried = row.in_force_on(body.tested_on)  # a test recorded late keeps the objectives of its day
    session.add(
        ContinuityTest(
            organization_id=org,
            service_id=service_id,
            version_id=tried.id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),
            **body.model_dump(),
        )
    )
    session.flush()
    parts: list[tuple[str, dict[str, object]]] = [
        (
            "tested",
            {"kind": body.kind, "outcome": body.outcome, "date": body.tested_on.isoformat()},
        ),
        ("scenario", {"text": body.scenario}),
    ]
    if body.recovery_minutes is not None:
        parts.append(
            ("recovery", {"real": _span(body.recovery_minutes), "goal": _span(tried.rto_minutes)})
        )
    if body.data_loss_minutes is not None:
        parts.append(
            ("data_loss", {"real": _span(body.data_loss_minutes), "goal": _span(tried.rpo_minutes)})
        )
    if body.improvements:
        parts.append(("improvements", {"text": body.improvements}))
    _attest(session, member, row.now.name, "test", parts)
    _record(session, member, service_id, "tested", kind=body.kind, outcome=body.outcome)
    return _out(session, org, service_id)
