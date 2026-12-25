"""Monthly report for management (management-report spec): what was done in the month, from the
audit log, beside the months before; where each framework in progress stood at its end; risk,
corrective actions and objectives; and what falls due. Counts and dates only, never a score
(ADR-005). The page and the monthly email read the same report."""

import re
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import TYPE_CHECKING, Annotated

from atesta_core.dates import MADRID, add_months, local_day
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import String, func, literal_column, select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.catalog_shape import FrameworkShape, framework_shapes
from atesta_api.modules.compliance.corrective import corrects, open_actions
from atesta_api.modules.compliance.goals import followed_frameworks, goals
from atesta_api.modules.compliance.management_facts import (
    ActionFacts,
    RegisterFacts,
    RiskFact,
    action_facts,
    register_facts,
    risk_facts,
    states_at,
)
from atesta_api.modules.compliance.objectives import ObjectiveSummary, objectives
from atesta_api.modules.compliance.readiness import (
    FrameworkReadiness,
    framework_counts,
    open_dues,
)
from atesta_api.modules.compliance.register import NOT_A_CERTIFICATION
from atesta_api.modules.compliance.routines import DueItem, due_items
from atesta_api.modules.identity.api import Member, organization_created_at, require_member
from atesta_api.platform.audit import AuditEvent, record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

if TYPE_CHECKING:
    from atesta_api.modules.notifications.api import MonthlyFacts

TREND_MONTHS = 6  # the month asked and the five before it
_MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")

# Audit actions counted for each line of the report.
ACTIONS: dict[str, tuple[str, ...]] = {
    "measures_assessed": ("requirement.assessed",),
    "assessments_reviewed": ("framework.assessment_reviewed",),
    "evidence_by_people": ("evidence.statement_recorded",),
    "evidence_by_tools": ("evidence.ingested",),
    "policies_approved": ("policy.approved",),
    "access_reviews_closed": ("access_review.closed",),
    "trainings_closed": ("training.closed",),
    "incidents_recorded": ("incident.created",),
    "incidents_closed": ("incident.closed",),
    "deadlines_met": ("incident.clock_met",),
    "suppliers_reviewed": ("supplier.reviewed",),
    "audits_concluded": ("internal_audit.concluded",),
    "continuity_tests": ("continuity.tested",),
    "minutes_approved": ("meeting.approved",),
    "privacy_requests_received": ("privacy_request.created",),
    "privacy_requests_answered": ("privacy_request.answered",),
    "processing_registers_confirmed": ("privacy.register_confirmed",),
    "people_joined": ("invitation.accepted",),
}


class Done(BaseModel):
    measures_assessed: int
    assessments_reviewed: int
    evidence_by_people: int
    evidence_by_tools: int
    policies_approved: int
    access_reviews_closed: int
    trainings_closed: int
    incidents_recorded: int
    incidents_closed: int
    deadlines_met: int
    suppliers_reviewed: int
    audits_concluded: int
    continuity_tests: int
    minutes_approved: int
    privacy_requests_received: int
    privacy_requests_answered: int
    processing_registers_confirmed: int
    people_joined: int


class MonthDone(BaseModel):
    month: str
    done: Done


class MeasuresAt(BaseModel):
    month: str
    assessed: int
    implemented: int
    unevidenced: int  # implemented measures with no evidence recorded by then


class FrameworkStatus(FrameworkReadiness):
    """The counts are today's; `months` holds the measures at each month's end, oldest first. The
    last one is the month asked, up to now when it has not ended."""

    months: list[MeasuresAt]


class NotStarted(BaseModel):
    key: str
    name: str


class Report(BaseModel):
    month: str
    joined_month: str  # when the organization joined, in Madrid: nothing is recorded before it
    starts: datetime
    ends: datetime
    generated_at: datetime
    statement: str = NOT_A_CERTIFICATION
    done: Done
    history: list[MonthDone]  # the months before, oldest first
    status_is_current: bool  # the month has not ended
    frameworks: list[FrameworkStatus]
    not_started: list[NotStarted]  # chosen, with neither scope nor measures; the first leads
    actions: ActionFacts | None  # None until one is recorded
    register_risks: RegisterFacts | None  # None until an open risk is recorded
    risks: list[RiskFact]  # risk analyses
    objectives: list[ObjectiveSummary]  # open ones
    due: list[DueItem]
    work_overdue: int  # corrective actions and measures due in the month, late and still open


def _bounds(month: str | None) -> tuple[str, datetime, datetime]:
    today = local_today()
    value = month or today.strftime("%Y-%m")
    match = _MONTH.fullmatch(value)
    if match is None:
        raise HTTPException(422, detail={"code": "compliance.report_month_invalid"})
    first = date(int(match.group(1)), int(match.group(2)), 1)
    if first > today:
        raise HTTPException(422, detail={"code": "compliance.report_month_invalid"})
    following = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    start = datetime(first.year, first.month, 1, tzinfo=MADRID)
    end = datetime(following.year, following.month, 1, tzinfo=MADRID)
    return value, start, end


def _months(value: str) -> list[tuple[str, datetime, datetime]]:
    """The month and the five before it, oldest first, with their limits in Madrid."""
    first = date.fromisoformat(f"{value}-01")
    return [
        _bounds(add_months(first, -back).strftime("%Y-%m"))
        for back in reversed(range(TREND_MONTHS))
    ]


def _done(
    session: Session, org: uuid.UUID, months: Sequence[tuple[str, datetime, datetime]]
) -> list[MonthDone]:
    month = literal_column(
        "to_char(timezone('Europe/Madrid', audit_events.occurred_at), 'YYYY-MM')", String
    )
    counts: dict[str, Counter[str]] = {name: Counter() for name, _, _ in months}
    for name, action, n in session.execute(
        select(month, AuditEvent.action, func.count())
        .where(
            AuditEvent.organization_id == org,
            AuditEvent.occurred_at >= months[0][1],
            AuditEvent.occurred_at < months[-1][2],
            AuditEvent.action.in_([a for actions in ACTIONS.values() for a in actions]),
        )
        .group_by(month, AuditEvent.action)
    ):
        counts[name][action] = n
    return [
        MonthDone(
            month=name,
            done=Done(**{k: sum(found[a] for a in actions) for k, actions in ACTIONS.items()}),
        )
        for name, found in counts.items()
    ]


def _frameworks(
    session: Session,
    org: uuid.UUID,
    shapes: Sequence[FrameworkShape],
    months: Sequence[tuple[str, datetime, datetime]],
) -> list[FrameworkStatus]:
    today = local_today()
    found = [
        r
        for r in framework_counts(session, org, shapes, today)
        if r.assessed > 0 or r.scope_defined
    ]
    states = states_at(session, org, [f.key for f in found], [end for _, _, end in months])
    return [
        FrameworkStatus(
            **f.model_dump(),
            months=[
                MeasuresAt(
                    month=name,
                    assessed=c.assessed,
                    implemented=c.implemented,
                    unevidenced=c.unevidenced,
                )
                for (name, _, _), c in zip(months, states[f.key], strict=True)
            ],
        )
        for f in found
    ]


def _work_overdue(
    session: Session, org: uuid.UUID, shapes: Sequence[FrameworkShape], month: str, today: date
) -> int:
    dues = [
        state.due_on
        for action, state in open_actions(session, org)
        if state.due_on is not None and corrects(action)
    ]
    dues += open_dues(session, org, shapes)
    return sum(d < today and d.strftime("%Y-%m") == month for d in dues)


def build_report(session: Session, org: uuid.UUID, month: str | None) -> Report:
    value, start, end = _bounds(month)
    months = _months(value)
    *history, asked = _done(session, org, months)
    now = datetime.now(MADRID)
    actions = action_facts(session, org, today=now.date(), start=start, end=end)
    shapes = framework_shapes(session, followed_frameworks(session, org))
    frameworks = _frameworks(session, org, shapes, months)
    begun = {f.key for f in frameworks}
    # Only what somebody chose: a framework without a goal is followed, but nobody picked it.
    chosen = {key for key, goal in goals(session, org).items() if goal.followed} - begun
    return Report(
        month=value,
        joined_month=local_day(organization_created_at(session, org)).strftime("%Y-%m"),
        starts=start,
        ends=end,
        generated_at=now,
        done=asked.done,
        history=history,
        status_is_current=now < end,
        frameworks=frameworks,
        not_started=[
            NotStarted(key=s.key, name=s.name)
            # The order in which the home picks the one to lead with (getting-started.tsx).
            for s in sorted(shapes, key=lambda s: (not s.has_axes, -len(s.codes)))
            if s.key in chosen
        ],
        actions=actions if actions.open or actions.closed else None,
        register_risks=register_facts(session, org),
        risks=risk_facts(session, org, today=now.date()),
        objectives=[o for o in objectives(session, org) if o.outcome is None],
        due=due_items(session, org),
        work_overdue=_work_overdue(
            session, org, [s for s in shapes if s.key in begun], value, now.date()
        ),
    )


@router.get("/report")
def monthly_report(
    member: Annotated[Member, Depends(require_member)], session: DbSession, month: str | None = None
) -> Report:
    return management_report(session, member.organization_id, member.user_id, month)


def management_report(
    session: Session,
    org: uuid.UUID,
    reader: uuid.UUID,
    month: str | None,
    via: Mapping[str, str] | None = None,
) -> Report:
    """The report as someone reads it, which stays in the audit log."""
    report = build_report(session, org, month)
    record(
        session,
        organization_id=org,
        action="organization.report_viewed",
        target_type="organization",
        target_id=str(org),
        actor_user_id=reader,
        metadata={"month": report.month, **(via or {})},
    )
    return report


def _dated(item: DueItem) -> bool:
    return item.due_on is not None or item.due_at is not None


def monthly_facts(session: Session, org: uuid.UUID, month: str) -> "MonthlyFacts | None":
    """The report's figures for the email; None for a month with nothing to tell."""
    from atesta_api.modules.notifications.api import (  # noqa: PLC0415 - lazy, see api.py
        FrameworkMonth,
        MonthlyFacts,
    )

    report = build_report(session, org, month)
    if organization_created_at(session, org) >= report.ends:
        return None  # it was not here yet
    done = sum(report.done.model_dump().values())
    if done == 0 and not report.frameworks:
        return None
    register = report.register_risks
    in_force = [r for r in report.risks if r.accepted_on is not None]
    return MonthlyFacts(
        month=date.fromisoformat(f"{month}-01"),
        frameworks=[
            FrameworkMonth(
                name=f.name,
                total=f.total,
                assessed=f.months[-1].assessed,
                implemented=f.months[-1].implemented,
                change=f.months[-1].implemented - f.months[-2].implemented,
            )
            for f in report.frameworks
        ],
        done=done,
        done_before=sum(report.history[-1].done.model_dump().values()),
        actions=(report.actions.open, report.actions.overdue, report.actions.closed)
        if report.actions
        else None,
        risks=(len(in_force), sum(r.overdue for r in in_force)) if in_force else None,
        register=(sum(c.open for c in register.categories), len(register.above))
        if register and register.categories
        else None,
        objectives=(sum(bool(o.on_target) for o in report.objectives), len(report.objectives))
        if report.objectives
        else None,
        due_soon=sum(not d.overdue and _dated(d) for d in report.due),
        undated=sum(not d.overdue and not _dated(d) for d in report.due),
        overdue=sum(d.overdue for d in report.due),
    )
