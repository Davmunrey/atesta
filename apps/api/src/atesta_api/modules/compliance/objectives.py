"""Security objectives (governance spec): what the organization wants to reach, its indicator and
the values recorded for it.

A person sets the target; Atesta compares the last value with it and nothing more (ADR-005). An
indicator can be read from a framework's self-assessment, which it names as data (rule 9). Titles
and notes are customer content: returned to members, never logged or copied into audit metadata.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, cast

from atesta_core.dates import MADRID, add_months, local_day
from atesta_core.history import Counts
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.corrective import check_owner
from atesta_api.modules.compliance.management_facts import states_at
from atesta_api.modules.compliance.models import (
    Objective,
    ObjectiveMeasurement,
    ObjectiveVersion,
    Requirement,
)
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, person, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(prefix="/api/v1/orgs/{org_id}/objectives", tags=["compliance"])

GOVERNANCE_CONTROL = "ctl.security_governance"
MONTHS_READ = 12  # month ends shown for an indicator read from the self-assessment
PERCENT = "%"

type ObjectiveSource = Literal["manual", "implemented", "assessed"]
type Direction = Literal["at_least", "at_most"]
type ObjectiveOutcome = Literal["achieved", "not_achieved", "dropped"]
type Amount = Annotated[
    Decimal, Field(max_digits=14, decimal_places=2, allow_inf_nan=False, ge=-(10**11), le=10**11)
]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class ObjectiveIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    indicator: str = Field(min_length=1, max_length=300)
    unit: str = Field(default=PERCENT, min_length=1, max_length=30)
    source: ObjectiveSource = "manual"
    framework_key: str | None = Field(default=None, max_length=100)
    direction: Direction
    target: Amount
    due_on: date
    owner_user_id: uuid.UUID | None = None
    check_months: int | None = Field(default=None, ge=1, le=12)

    _required = field_validator("title", "indicator", "unit")(filled)

    @model_validator(mode="after")
    def coherent(self) -> "ObjectiveIn":
        if (self.source == "manual") != (self.framework_key is None):
            raise ValueError("an indicator read from a self-assessment names its framework")
        if self.source != "manual":
            if self.check_months is not None:
                raise ValueError("Atesta reads this indicator: nobody has to measure it")
            if self.unit != PERCENT or not 0 <= self.target <= 100:
                raise ValueError("this indicator is a percentage")
        return self


class ObjectiveChangeIn(ObjectiveIn):
    version_id: uuid.UUID  # the one the form was opened on


class MeasurementIn(BaseModel):
    value: Amount
    measured_on: date
    note: str = Field(default="", max_length=1000)

    _note = field_validator("note")(collapse)

    @field_validator("measured_on")
    @classmethod
    def not_future(cls, value: date) -> date:
        if value > local_today():
            raise ValueError("the date is in the future")
        return value


class ObjectiveCloseIn(BaseModel):
    outcome: ObjectiveOutcome
    note: str = Field(min_length=1, max_length=1000)

    _note = field_validator("note")(filled)


class ObjectiveValue(BaseModel):
    value: float
    measured_on: date


class ObjectivePlan(BaseModel):
    title: str
    indicator: str
    unit: str
    source: ObjectiveSource
    framework_key: str | None
    direction: Direction
    target: float
    due_on: date
    owner_user_id: uuid.UUID | None
    check_months: int | None
    outcome: ObjectiveOutcome | None
    outcome_note: str


class ObjectiveVersionOut(ObjectivePlan):
    recorded_at: datetime


class MeasurementOut(ObjectiveValue):
    note: str
    recorded_at: datetime


class ObjectiveSummary(ObjectivePlan):
    id: uuid.UUID
    created_at: datetime
    last: ObjectiveValue | None
    on_target: bool | None  # the last value against the target; None without one
    next_check_on: date | None
    closed_on: date | None = None  # reviews approved before this field was added have none


class ObjectiveOut(ObjectiveSummary):
    version_id: uuid.UUID
    values: list[ObjectiveValue]  # one per date, oldest first: what the trend draws
    measurements: list[MeasurementOut]  # every value a person gave, latest first
    versions: list[ObjectiveVersionOut]  # latest first


_PLAN = tuple(ObjectiveIn.model_fields)


@dataclass(frozen=True, slots=True)
class _Row:
    objective: Objective
    plan: ObjectiveVersion
    values: list[ObjectiveValue]


def _month_ends(today: date, months: int) -> list[date]:
    """The last day of each of the `months` before this one, oldest first, and today."""
    first = today.replace(day=1)
    return [add_months(first, -i) - timedelta(days=1) for i in reversed(range(months))] + [today]


def _share(source: str, counts: Counts, total: int) -> float | None:
    whole = total if source == "assessed" else total - counts.not_applicable
    done = counts.assessed if source == "assessed" else counts.implemented
    if whole <= 0 or counts.assessed == 0:
        return None
    return 1000 * done // whole / 10  # one decimal, rounded down: never "100 %" with one missing


def _read_values(
    session: Session, org: uuid.UUID, plans: Sequence[ObjectiveVersion], months: int
) -> dict[uuid.UUID, list[ObjectiveValue]]:
    """Indicators read from the self-assessment, at each month's end and today. A closed objective
    keeps the values up to the day it was closed."""
    keys = sorted({p.framework_key for p in plans if p.framework_key})
    if not keys:
        return {}
    totals = {
        key: total
        for key, total in session.execute(
            select(Requirement.framework_key, func.count())
            .where(Requirement.framework_key.in_(keys), Requirement.retired_at.is_(None))
            .group_by(Requirement.framework_key)
        )
    }
    out: dict[uuid.UUID, list[ObjectiveValue]] = {}
    for until in {_closed_on(p) for p in plans}:
        days = _month_ends(until or local_today(), months)
        moments = [
            datetime.combine(d + timedelta(days=1), datetime.min.time(), MADRID) for d in days
        ]
        states = states_at(session, org, keys, moments)
        for plan in plans:
            if _closed_on(plan) != until or plan.framework_key is None:
                continue
            total = totals.get(plan.framework_key, 0)
            shares = [_share(plan.source, c, total) for c in states[plan.framework_key]]
            out[plan.objective_id] = [
                ObjectiveValue(value=v, measured_on=d)
                for d, v in zip(days, shares, strict=True)
                if v is not None
            ]
    return out


def _closed_on(plan: ObjectiveVersion) -> date | None:
    return local_day(plan.recorded_at) if plan.outcome else None


def _rows(
    session: Session, org: uuid.UUID, only: uuid.UUID | None = None, months: int = 0
) -> list[_Row]:
    """Objectives with their current version and values: open first, the soonest date first."""
    objectives = select(Objective).where(Objective.organization_id == org)
    v, m = ObjectiveVersion, ObjectiveMeasurement
    versions = (
        select(v)
        .where(v.organization_id == org)
        .ext(distinct_on(v.objective_id))
        .order_by(v.objective_id, v.recorded_at.desc(), v.id.desc())
    )
    measured = (
        select(m)
        .where(m.organization_id == org)
        .ext(distinct_on(m.objective_id, m.measured_on))
        .order_by(m.objective_id, m.measured_on, m.recorded_at.desc(), m.id.desc())
    )
    if only is not None:
        objectives = objectives.where(Objective.id == only)
        versions = versions.where(v.objective_id == only)
        measured = measured.where(m.objective_id == only)
    # Parents first: one recorded between two reads is then left out whole, never found in half.
    known = {o.id: o for o in session.scalars(objectives)}
    plans = {p.objective_id: p for p in session.scalars(versions) if p.objective_id in known}
    values: dict[uuid.UUID, list[ObjectiveValue]] = defaultdict(list)
    for row in session.scalars(measured):
        if row.objective_id in plans and plans[row.objective_id].source == "manual":
            values[row.objective_id].append(
                ObjectiveValue(value=float(row.value), measured_on=row.measured_on)
            )
    values.update(_read_values(session, org, list(plans.values()), months))
    rows = [_Row(o, plans[o.id], values[o.id]) for o in known.values()]
    return sorted(
        rows, key=lambda r: (r.plan.outcome is not None, r.plan.due_on, str(r.objective.id))
    )


def _row(session: Session, org: uuid.UUID, objective_id: uuid.UUID) -> _Row:
    rows = _rows(session, org, objective_id)
    if not rows:
        raise _error(404, "compliance.objective_not_found")
    return rows[0]


def _open_row(session: Session, org: uuid.UUID, objective_id: uuid.UUID) -> _Row:
    """An objective about to change. Changes to one run one at a time, each on the state the last
    one left: the lock is held until this transaction ends."""
    _lock(session, objective_id)
    row = _row(session, org, objective_id)
    if row.plan.outcome is not None:
        raise _error(409, "compliance.objective_closed")
    return row


def _lock(session: Session, objective_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"objective:{objective_id}"},
    )


def _next_check(row: _Row) -> date | None:
    if row.plan.outcome is not None or row.plan.check_months is None:
        return None
    since = row.values[-1].measured_on if row.values else local_day(row.objective.created_at)
    return add_months(since, row.plan.check_months)


def _plan(version: ObjectiveVersion) -> ObjectivePlan:
    return ObjectivePlan.model_validate(version, from_attributes=True)


def _summary(row: _Row) -> ObjectiveSummary:
    last = row.values[-1] if row.values else None
    target = float(row.plan.target)
    reached = None
    if last is not None:
        at_least = row.plan.direction == "at_least"
        reached = last.value >= target if at_least else last.value <= target
    return ObjectiveSummary(
        **_plan(row.plan).model_dump(),
        id=row.objective.id,
        created_at=row.objective.created_at,
        last=last,
        on_target=reached,
        next_check_on=_next_check(row),
        closed_on=_closed_on(row.plan),
    )


def objectives(session: Session, org: uuid.UUID) -> list[ObjectiveSummary]:
    return [_summary(row) for row in _rows(session, org)]


def _out(session: Session, org: uuid.UUID, objective_id: uuid.UUID) -> ObjectiveOut:
    rows = _rows(session, org, objective_id, MONTHS_READ)
    if not rows:
        raise _error(404, "compliance.objective_not_found")
    row = rows[0]
    m, v = ObjectiveMeasurement, ObjectiveVersion
    measurements = session.scalars(
        select(m)
        .where(m.organization_id == org, m.objective_id == objective_id)
        .order_by(m.measured_on.desc(), m.recorded_at.desc(), m.id.desc())
    )
    versions = session.scalars(
        select(v)
        .where(v.organization_id == org, v.objective_id == objective_id)
        .order_by(v.recorded_at.desc(), v.id.desc())
    )
    return ObjectiveOut(
        **_summary(row).model_dump(),
        version_id=row.plan.id,
        values=row.values,
        measurements=[MeasurementOut.model_validate(x, from_attributes=True) for x in measurements],
        versions=[ObjectiveVersionOut.model_validate(x, from_attributes=True) for x in versions],
    )


# --- what falls due ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ObjectiveDue:
    kind: Literal["objective", "objective_check"]
    objective_id: uuid.UUID
    title: str
    due_on: date
    owner_user_id: uuid.UUID | None


def objective_dues(session: Session, org: uuid.UUID) -> list[ObjectiveDue]:
    """The date of every open objective and of its next value; callers pick the window."""
    out: list[ObjectiveDue] = []
    for row in _rows(session, org):
        plan = row.plan
        if plan.outcome is not None:
            continue
        out.append(
            ObjectiveDue("objective", row.objective.id, plan.title, plan.due_on, plan.owner_user_id)
        )
        check = _next_check(row)
        if check is not None and check < plan.due_on:  # the last value is asked with the objective
            out.append(
                ObjectiveDue(
                    "objective_check", row.objective.id, plan.title, check, plan.owner_user_id
                )
            )
    return out


# --- routes --------------------------------------------------------------------------------


@router.get("")
def list_objectives(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[ObjectiveSummary]:
    return objectives(session, member.organization_id)


@router.get("/{objective_id}")
def read_objective(
    objective_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> ObjectiveOut:
    return _out(session, member.organization_id, objective_id)


def _add_version(
    session: Session,
    member: Member,
    objective_id: uuid.UUID,
    plan: dict[str, object],
    outcome: ObjectiveOutcome | None = None,
    note: str = "",
) -> None:
    session.add(
        ObjectiveVersion(
            organization_id=member.organization_id,
            objective_id=objective_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
            outcome=outcome,
            outcome_note=note,
            **plan,
        )
    )
    session.flush()


def _record(
    session: Session, member: Member, objective_id: uuid.UUID, verb: str, **metadata: str
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"objective.{verb}",
        target_type="objective",
        target_id=str(objective_id),
        actor_user_id=member.user_id,
        metadata=dict(metadata),
    )


@router.post("", status_code=201)
def create_objective(
    body: ObjectiveIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ObjectiveOut:
    org = member.organization_id
    check_owner(session, org, body.owner_user_id)
    if body.framework_key is not None:
        framework_in_plan(body.framework_key, member, session)
    objective = Objective(organization_id=org, created_by=member.user_id)
    session.add(objective)
    session.flush()
    _add_version(session, member, objective.id, body.model_dump())
    _record(session, member, objective.id, "created", source=body.source)
    return _out(session, org, objective.id)


@router.put("/{objective_id}")
def change_objective(
    objective_id: uuid.UUID,
    body: ObjectiveChangeIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ObjectiveOut:
    """The whole objective, as a new version; saving without a change records nothing."""
    org = member.organization_id
    row = _open_row(session, org, objective_id)
    now = row.plan
    changed = [k for k in _PLAN if getattr(now, k) != getattr(body, k)]
    if changed and body.version_id != now.id:  # saving would undo what someone else changed
        raise _error(409, "compliance.objective_changed")
    if now.source == "manual" and row.values and {"unit", "source"} & set(changed):
        raise _error(409, "compliance.objective_measured")  # 11 hours would read as 11 %
    if "owner_user_id" in changed:  # an owner who left may stay named
        check_owner(session, org, body.owner_user_id)
    if "framework_key" in changed and body.framework_key is not None:
        framework_in_plan(body.framework_key, member, session)
    if changed:
        _add_version(session, member, objective_id, body.model_dump(include=set(_PLAN)))
        _record(session, member, objective_id, "updated", fields=" ".join(changed))
    return _out(session, org, objective_id)


def owned_objectives(session: Session, org: uuid.UUID, user_id: uuid.UUID) -> list[uuid.UUID]:
    """The open objectives in a person's name."""
    return [
        r.objective.id
        for r in _rows(session, org)
        if r.plan.outcome is None and r.plan.owner_user_id == user_id
    ]


def hand_over_objective(
    session: Session, member: Member, objective_id: uuid.UUID, owner: uuid.UUID | None
) -> None:
    """The same objective with another owner, as a new version (handover)."""
    now = _open_row(session, member.organization_id, objective_id).plan
    _add_version(
        session,
        member,
        objective_id,
        {k: getattr(now, k) for k in _PLAN} | {"owner_user_id": owner},
    )
    _record(session, member, objective_id, "updated", fields="owner_user_id")


@router.post("/{objective_id}/measurements", status_code=201)
def record_measurement(
    objective_id: uuid.UUID,
    body: MeasurementIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ObjectiveOut:
    org = member.organization_id
    if _open_row(session, org, objective_id).plan.source != "manual":
        raise _error(409, "compliance.objective_automatic")
    session.add(
        ObjectiveMeasurement(
            organization_id=org,
            objective_id=objective_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),
            **body.model_dump(),
        )
    )
    session.flush()
    _record(session, member, objective_id, "measured")
    return _out(session, org, objective_id)


def _statement(lang: Locale, row: ObjectiveSummary, body: ObjectiveCloseIn, email: str) -> str:
    def say(key: str, **values: object) -> str:
        return message(lang, f"objectives.{key}").format(**values)

    def number(value: float) -> str:
        shown = f"{value:.2f}".rstrip("0").rstrip(".")
        return shown.replace(".", ",") if lang == "es" else shown

    parts = [
        say(f"closed.{body.outcome}", title=row.title, date=local_today().isoformat(), email=email),
        say(
            f"target.{row.direction}",
            indicator=row.indicator,
            target=number(row.target),
            unit=row.unit,
            date=row.due_on.isoformat(),
        ),
    ]
    if row.last is not None:
        value = number(row.last.value)
        when = row.last.measured_on.isoformat()
        parts.append(say("last", value=value, unit=row.unit, date=when))
    return " ".join([*parts, say("note", text=body.note)])


@router.post("/{objective_id}/close", status_code=201)
def close_objective(
    objective_id: uuid.UUID,
    body: ObjectiveCloseIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ObjectiveOut:
    org = member.organization_id
    row = _open_row(session, org, objective_id)
    plan = {k: getattr(row.plan, k) for k in _PLAN}
    _add_version(session, member, objective_id, plan, body.outcome, body.note)
    if body.outcome != "dropped":
        email, locale = person(session, member.user_id)
        lang = cast(Locale, locale if locale in ("es", "en") else "es")
        summary = _summary(row)
        record_attestation(
            session,
            organization_id=org,
            author=member.user_id,
            control_key=GOVERNANCE_CONTROL,
            title=message(lang, "objectives.title").format(title=summary.title),
            statement=_statement(lang, summary, body, email),
        )
    _record(session, member, objective_id, "closed", outcome=body.outcome)
    return _out(session, org, objective_id)


@router.post("/{objective_id}/reopen", status_code=201)
def reopen_objective(
    objective_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ObjectiveOut:
    org = member.organization_id
    _lock(session, objective_id)
    now = _row(session, org, objective_id).plan
    if now.outcome is None:
        raise _error(409, "compliance.objective_open")
    _add_version(session, member, objective_id, {k: getattr(now, k) for k in _PLAN})
    _record(session, member, objective_id, "reopened")
    return _out(session, org, objective_id)
