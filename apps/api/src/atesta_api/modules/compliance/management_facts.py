"""Facts that the monthly report and the management review both show (governance and
management-report specs), so the two never disagree. Counts, dates and what people recorded; no
overall figure and no judgement (ADR-005).
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import date, datetime

from atesta_core.history import Assessment, Counts, counts_at
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.corrective import corrects, open_actions
from atesta_api.modules.compliance.coverage import evidence_since
from atesta_api.modules.compliance.models import (
    CorrectiveAction,
    CorrectiveActionUpdate,
    Requirement,
    RequirementAssessment,
)
from atesta_api.modules.compliance.risk import analyses
from atesta_api.modules.compliance.risk_method import Treatment, current_method, methods
from atesta_api.modules.compliance.risk_register import Category, risk_summary


class ActionFacts(BaseModel):
    open: int
    overdue: int
    closed: int  # done in the period


class RiskLevelCount(BaseModel):
    es: str
    en: str
    threats: int


class RiskFact(BaseModel):
    """One analysis: accepted and in force, or still open."""

    id: uuid.UUID
    title: str
    method_name: str
    accepted_on: date | None
    review_on: date | None
    overdue: bool
    incomplete: int  # threats without a residual risk and a treatment
    levels: list[RiskLevelCount]  # residual risk, highest first; levels with no threat left out


class RiskCategoryFact(BaseModel):
    category: Category
    open: int
    above: int | None  # None while management has set no limit for the category
    unevaluated: int
    review_overdue: int


class RiskAboveLimit(BaseModel):
    title: str
    category: Category
    es: str  # its residual level, in the method's own words
    en: str
    treatment: Treatment


class RegisterFacts(BaseModel):
    """The organization's risks of any kind (risk-register spec)."""

    categories: list[RiskCategoryFact]  # those with an open risk
    above: list[RiskAboveLimit]  # highest first
    undecided: int  # above the limit with nobody's acceptance, analyses included


def states_at(
    session: Session, org: uuid.UUID, framework_keys: Sequence[str], moments: Sequence[datetime]
) -> dict[str, list[Counts]]:
    """Each framework's assessments as they stood just before each moment, oldest first. Only the
    requirements in force count, as everywhere else."""
    current = {
        (r.framework_key, r.code)
        for r in session.execute(
            select(Requirement.framework_key, Requirement.code).where(
                Requirement.framework_key.in_(framework_keys), Requirement.retired_at.is_(None)
            )
        )
    }
    a = RequirementAssessment
    rows: dict[str, list[Assessment]] = defaultdict(list)
    for key, at, code, applicability, implementation, cites in session.execute(
        select(
            a.framework_key,
            a.recorded_at,
            a.requirement_code,
            a.applicability,
            a.implementation,
            func.cardinality(a.evidence_statement_ids) > 0,
        ).where(a.organization_id == org, a.framework_key.in_(framework_keys))
    ):
        if (key, code) in current:
            rows[key].append(Assessment(at, code, applicability, implementation, cites))
    since = evidence_since(session, org, framework_keys)
    return {key: counts_at(rows[key], moments, since[key]) for key in framework_keys}


def action_facts(
    session: Session, org: uuid.UUID, *, today: date, start: datetime, end: datetime
) -> ActionFacts:
    """Open ones as of today, in the frameworks the organization can open, and those done in the
    period that have not been reopened."""
    dues = [state.due_on for action, state in open_actions(session, org) if corrects(action)]
    return ActionFacts(
        open=len(dues),
        overdue=sum(d is not None and d < today for d in dues),
        closed=len(actions_done(session, org, start=start, end=end)),
    )


def actions_done(
    session: Session, org: uuid.UUID, *, start: datetime, end: datetime
) -> list[datetime]:
    """When each corrective action done in the period was closed, without those opened again."""
    a, u = CorrectiveAction, CorrectiveActionUpdate
    latest = session.scalars(
        select(u)
        .join(a, (a.organization_id == u.organization_id) & (a.id == u.action_id))
        .where(
            u.organization_id == org,
            u.recorded_at < end,
            func.num_nonnulls(a.framework_key, a.risk_id, a.control_key, a.continuity_test_id) > 0,
        )
        .ext(distinct_on(u.action_id))
        .order_by(u.action_id, u.recorded_at.desc(), u.id.desc())
    )
    return [row.recorded_at for row in latest if row.status == "done" and row.recorded_at >= start]


def risk_facts(session: Session, org: uuid.UUID, *, today: date) -> list[RiskFact]:
    """The analyses in force and those still open, without the ones a later copy replaced."""
    out: list[RiskFact] = []
    for analysis in analyses(session, org):
        if analysis.superseded or (analysis.acceptance is None and analysis.threats == 0):
            continue
        accepted = analysis.acceptance
        found = Counter(analysis.residual)
        out.append(
            RiskFact(
                id=analysis.id,
                title=analysis.title,
                method_name=analysis.method_name,
                accepted_on=accepted.accepted_on if accepted else None,
                review_on=accepted.review_on if accepted else None,
                overdue=accepted is not None and accepted.review_on < today,
                incomplete=analysis.incomplete,
                levels=[
                    RiskLevelCount(es=level.es, en=level.en, threats=found[level.key])
                    for level in reversed(methods()[analysis.method].risks)
                    if found[level.key]
                ],
            )
        )
    return out


def register_facts(session: Session, org: uuid.UUID) -> RegisterFacts | None:
    """The open risks as of today; None while there is nothing to show."""
    summary = risk_summary(session, org)
    levels = {level.key: level for level in current_method().risks}
    categories = [
        RiskCategoryFact(
            category=c.category,
            open=c.open,
            above=None if c.limit is None else c.above_appetite,
            unevaluated=c.unevaluated,
            review_overdue=c.review_overdue,
        )
        for c in summary.categories
        if c.open
    ]
    if not categories and not summary.undecided:
        return None
    return RegisterFacts(
        categories=categories,
        above=[
            RiskAboveLimit(
                title=r.title,
                category=r.category,
                es=levels[r.residual_level].es,
                en=levels[r.residual_level].en,
                treatment=r.treatment,
            )
            for r in summary.exceeding
        ],
        undecided=summary.undecided,
    )
