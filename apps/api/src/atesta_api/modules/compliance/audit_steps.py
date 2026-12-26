"""What to do before an external audit, and by when (external-audits spec).

Seven steps counted back from the audit's date. Each is done when the organization's own records
say so, never because somebody ticks it, and none says that the audit would be passed (ADR-005).
None names a framework: a step is asked when a framework of the audit maps a requirement to the
step's common control (rule 9).
"""

import uuid
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from atesta_core.audit_cycle import step_date
from atesta_core.dates import add_months, local_day
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.audits import (
    AUDIT_CONTROL,
    AuditRow,
    audit_rows,
    last_external,
)
from atesta_api.modules.compliance.models import (
    AuditRehearsal,
    AuditRehearsalQuestion,
    Mapping,
    Meeting,
    MeetingApproval,
    MeetingVersion,
    Requirement,
)
from atesta_api.modules.compliance.objectives import GOVERNANCE_CONTROL
from atesta_api.modules.compliance.readiness import organization_readiness
from atesta_api.modules.compliance.risk import RISK_CONTROL, current_reviews
from atesta_api.platform.i18n import message

FIRST_MONTHS = 12  # looked back when no earlier external audit is recorded

type StepKey = Literal[
    "nonconformities",
    "internal_audit",
    "risk_analysis",
    "measures",
    "rehearsal",
    "management_review",
    "falls_due",
]
WEEKS: dict[StepKey, int] = {
    "nonconformities": 8,
    "internal_audit": 8,
    "risk_analysis": 8,
    "measures": 6,
    "rehearsal": 6,
    "management_review": 4,
    "falls_due": 2,
}
# The rest already wait in the queue as their own records.
_REMINDED: tuple[StepKey, ...] = ("internal_audit", "rehearsal", "management_review")
_IDS = uuid.UUID("5f0c8f9e-0f0b-4c39-9a53-6c1f5e2a7d10")  # names the steps of each audit


@dataclass(frozen=True, slots=True)
class Step:
    key: StepKey
    by: date
    done: bool
    count: int = 0  # what is left, where it can be counted
    unevidenced: int = 0  # measures implemented with no evidence
    frameworks: tuple[str, ...] = ()  # those of the audit still without it
    planned_on: date | None = None  # when it is already planned, before the audit


@dataclass(frozen=True, slots=True)
class StepDue:
    id: uuid.UUID
    audit_id: uuid.UUID
    title: str
    by: date


def previous_audit(rows: Sequence[AuditRow], row: AuditRow) -> AuditRow | None:
    """The last external audit of the framework that has waited longest, among those covered: what
    was done since then is new to one of them at least."""
    found = [last for key in row.plan.frameworks if (last := last_external(list(rows), key))]
    return min(found, key=lambda r: r.report.finished_on if r.report else date.max, default=None)


def since_of(rows: Sequence[AuditRow], row: AuditRow, framework_key: str | None = None) -> date:
    """The day the cycle began, for one framework or for the whole audit: when its last external
    audit finished, or a year before this one. One planned further ahead begins when it is planned:
    what is older would be out of date by its day."""
    before = last_external(list(rows), framework_key) if framework_key else None
    if framework_key is None:
        before = previous_audit(rows, row)
    if before and before.report:
        return before.report.finished_on
    planned = local_day(row.audit.created_at) - timedelta(days=1)  # what is done that day counts
    return min(add_months(row.plan.planned_on, -FIRST_MONTHS), planned)


def mapped_controls(
    session: Session, frameworks: Collection[str], controls: Collection[str]
) -> dict[str, set[str]]:
    """Those of these controls that a requirement in force maps to, with the frameworks it is of."""
    found: dict[str, set[str]] = {}
    for control, framework in session.execute(
        select(Mapping.control_key, Mapping.framework_key)
        .join(
            Requirement,
            (Requirement.framework_key == Mapping.framework_key)
            & (Requirement.code == Mapping.requirement_code),
        )
        .where(
            Mapping.framework_key.in_(frameworks),
            Mapping.control_key.in_(controls),
            Mapping.retired_at.is_(None),
            Requirement.retired_at.is_(None),
        )
        .distinct()
    ):
        found.setdefault(control, set()).add(framework)
    return found


@dataclass(frozen=True, slots=True)
class _Look:
    session: Session
    org: uuid.UUID
    rows: Sequence[AuditRow]
    row: AuditRow
    since: date
    mapped: dict[str, set[str]]  # control: the frameworks of the audit that ask for it

    def since_for(self, framework_key: str) -> date:
        return since_of(self.rows, self.row, framework_key)

    def step(self, key: StepKey, **found: object) -> Step:
        known = local_day(self.row.audit.created_at)
        by = step_date(self.row.plan.planned_on, known, WEEKS[key])
        return Step(key, by, **found)  # type: ignore[arg-type]  # each reader names Step's fields


def _nonconformities(look: _Look) -> Iterator[Step]:
    left = 0
    for r in look.rows:
        if r.report and any(r.covers(k) for k in look.row.plan.frameworks):
            left += sum(r.state(f) not in (None, "closed") for f in r.findings)
    yield look.step("nonconformities", done=left == 0, count=left)


def _internal_audit(look: _Look) -> Iterator[Step]:
    if AUDIT_CONTROL not in look.mapped:
        return
    internal = [r for r in look.rows if not r.external]

    def finished(key: str) -> bool:
        since = look.since_for(key)
        return any(r.covers(key) and r.report and r.report.finished_on > since for r in internal)

    asked = look.mapped[AUDIT_CONTROL]
    missing = tuple(k for k in look.row.plan.frameworks if k in asked and not finished(k))
    ahead = [r for r in internal if r.open and r.plan.planned_on <= look.row.plan.planned_on]
    # Planned only when every framework still without one has its own: the rest would be forgotten.
    each = [[r.plan.planned_on for r in ahead if r.covers(k)] for k in missing]
    planned = [min(dates) for dates in each] if all(each) else []
    yield look.step(
        "internal_audit",
        done=not missing,
        frameworks=missing,
        planned_on=max(planned, default=None),  # the day the last of them is done
    )


def _risk_analysis(look: _Look) -> Iterator[Step]:
    if RISK_CONTROL not in look.mapped:
        return
    reviews = [on for _, on in current_reviews(look.session, look.org)]
    yield look.step(
        "risk_analysis",
        done=any(on >= look.row.plan.planned_on for on in reviews),
        planned_on=max(reviews, default=None),  # the day the one in force has to be reviewed
    )


def _measures(look: _Look) -> Iterator[Step]:
    found = [
        r
        for r in organization_readiness(look.session, look.org)
        if r.key in look.row.plan.frameworks
    ]
    # Those the scope leaves out wait for a confirmation and are open work nowhere.
    unassessed = sum(r.total - r.to_confirm - r.assessed for r in found)
    unevidenced = sum(r.unevidenced for r in found)
    yield look.step(
        "measures",
        done=unassessed + unevidenced == 0,
        count=unassessed,
        unevidenced=unevidenced,
    )


def _rehearsal(look: _Look) -> Iterator[Step]:
    r, q = AuditRehearsal, AuditRehearsalQuestion
    latest = {
        row.framework_key: row
        for row in look.session.scalars(
            select(r)
            .where(r.organization_id == look.org, r.framework_key.in_(look.row.plan.frameworks))
            .ext(distinct_on(r.framework_key))
            .order_by(r.framework_key, r.started_at.desc(), r.id.desc())
        )
        if local_day(row.started_at) > look.since_for(row.framework_key)
    }
    left = look.session.scalar(
        select(func.count()).where(
            q.organization_id == look.org,
            q.rehearsal_id.in_([row.id for row in latest.values()]),
            q.action_id.is_(None),
            or_(q.answer.is_(None), q.answer == "missing"),
        )
    )
    missing = tuple(k for k in look.row.plan.frameworks if k not in latest)
    yield look.step("rehearsal", done=not missing and not left, count=left or 0, frameworks=missing)


def _management_review(look: _Look) -> Iterator[Step]:
    if GOVERNANCE_CONTROL not in look.mapped:
        return
    m, v, a = Meeting, MeetingVersion, MeetingApproval
    reviews = look.session.execute(
        select(v.held_on, v.cancelled_reason, a.id)
        .join(m, (m.organization_id == v.organization_id) & (m.id == v.meeting_id))
        .outerjoin(a, (a.organization_id == v.organization_id) & (a.meeting_id == v.meeting_id))
        .where(v.organization_id == look.org, m.kind == "management_review")
        .ext(distinct_on(v.meeting_id))
        .order_by(v.meeting_id, v.recorded_at.desc(), v.id.desc())
    ).all()
    planned = [
        r.held_on
        for r in reviews
        if r.id is None
        and not r.cancelled_reason
        and look.since < r.held_on <= look.row.plan.planned_on
    ]
    yield look.step(
        "management_review",
        done=any(r.id is not None and r.held_on > look.since for r in reviews),
        planned_on=min(planned, default=None),
    )


_READERS: dict[StepKey, Callable[[_Look], Iterator[Step]]] = {
    "nonconformities": _nonconformities,
    "internal_audit": _internal_audit,
    "risk_analysis": _risk_analysis,
    "measures": _measures,
    "rehearsal": _rehearsal,
    "management_review": _management_review,
}


def audit_steps(
    session: Session,
    org: uuid.UUID,
    rows: Sequence[AuditRow],
    row: AuditRow,
    only: Collection[StepKey] = tuple(_READERS),
) -> list[Step]:
    """The steps the records answer by themselves; what falls due is read by the page."""
    look = _Look(
        session,
        org,
        rows,
        row,
        since_of(rows, row),
        mapped_controls(
            session, row.plan.frameworks, (AUDIT_CONTROL, RISK_CONTROL, GOVERNANCE_CONTROL)
        ),
    )
    return [step for key, read in _READERS.items() if key in only for step in read(look)]


def step_dues(session: Session, org: uuid.UUID) -> list[StepDue]:
    """The steps that have no other place in the queue: not done, nor planned in time already."""
    rows = audit_rows(session, org)
    return [
        StepDue(
            uuid.uuid5(_IDS, f"{row.audit.id}:{step.key}"),
            row.audit.id,
            message(f"audit_steps.{step.key}").format(title=row.plan.title),
            step.by,
        )
        for row in rows
        if row.external and row.open
        for step in audit_steps(session, org, rows, row, _REMINDED)
        if not step.done and step.planned_on is None
    ]


def falls_due_step(row: AuditRow, count: int) -> Step:
    by = step_date(row.plan.planned_on, local_day(row.audit.created_at), WEEKS["falls_due"])
    return Step("falls_due", by, done=count == 0, count=count)


def cycle_start(since: date) -> date:
    """The first day after the last audit: what it saw is not new."""
    return since + timedelta(days=1)
