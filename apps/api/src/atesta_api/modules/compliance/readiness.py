"""Readiness counts for the dashboard cockpit (readiness-cockpit spec).

Counts only, from the organization's own recorded rows: the latest assessment and the latest
assignment of each requirement. Nothing here is a compliance score (ADR-005, claims-honesty).
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.catalog_shape import FrameworkShape, framework_shapes
from atesta_api.modules.compliance.coverage import evidence_since
from atesta_api.modules.compliance.goals import goals, not_followed, open_external_audits
from atesta_api.modules.compliance.models import (
    AssessmentReview,
    FrameworkScope,
    RequirementAssessment,
    RequirementAssignment,
)
from atesta_api.modules.compliance.scoring import FrameworkInfo, active_frameworks
from atesta_api.modules.identity.api import Member, contributors, require_member
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])


class FrameworkReadiness(BaseModel):
    key: str
    name: str
    status: str  # `draft`: not validated, and never scored
    total: int
    assessed: int
    implemented: int
    partial: int
    not_implemented: int
    not_applicable: int
    # The scope's rules exclude them and nobody has confirmed it: neither assessed nor open work.
    to_confirm: int
    has_axes: bool
    scope_defined: bool
    review_on: date | None
    overdue: int
    unowned_open: int
    open_by_owner: dict[uuid.UUID, int]
    last_assessed_at: datetime | None


class GroupReadiness(BaseModel):
    """One of the pack's own groups; `open` is what is neither implemented nor not applicable."""

    prefix: str
    title_es: str
    title_en: str | None
    total: int
    assessed: int
    open: int


class OrganizationReadiness(FrameworkReadiness):
    followed: bool  # false: the organization chose not to follow it (home-goals spec)
    audit_on: date | None
    audit_id: uuid.UUID | None  # the external audit that sets the date (external-audits spec)
    unevidenced: int  # implemented measures with no evidence recorded (home-roles spec)
    groups: list[GroupReadiness]  # the source's order; empty when the pack names none


@dataclass(frozen=True, slots=True)
class _Assessed:
    applicability: str
    implementation: str
    recorded_at: datetime
    cites_evidence: bool

    @property
    def done(self) -> bool:
        return self.applicability == "not_applicable" or self.implementation == "implemented"


@dataclass(frozen=True, slots=True)
class _Assigned:
    owner_user_id: uuid.UUID | None
    due_on: date | None


@router.get("/readiness")
def readiness(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[OrganizationReadiness]:
    return organization_readiness(session, member.organization_id)


def organization_readiness(
    session: Session, org: uuid.UUID, shapes: Sequence[FrameworkShape] | None = None
) -> list[OrganizationReadiness]:
    """Every active framework's counts for one organization. The portfolio passes `shapes`, read
    once for all its organizations."""
    if shapes is None:
        shapes = framework_shapes(session, active_frameworks(session))
    assessed = _latest_assessments(session, org, [s.key for s in shapes])
    counts = framework_counts(session, org, shapes, local_today(), assessed=assessed)
    goal, hidden = goals(session, org), not_followed(session, org)
    audits = open_external_audits(session, org)
    scopes = _latest_scopes(session, org, [s.key for s in shapes])
    evidenced = evidence_since(session, org, [s.key for s in shapes])
    return [
        OrganizationReadiness(
            **found.model_dump(),
            followed=shape.key not in hidden,
            audit_on=goal[shape.key].audit_on if shape.key in goal else None,
            audit_id=audits[shape.key][1] if shape.key in audits else None,
            unevidenced=sum(
                1
                for code, a in assessed[shape.key].items()
                if code in shape.codes
                and a.applicability == "applies"
                and a.implementation == "implemented"
                and not (a.cites_evidence or code in evidenced[shape.key])
            ),
            groups=_group_counts(shape, assessed[shape.key], shape.excluded(scopes.get(shape.key))),
        )
        for shape, found in zip(shapes, counts, strict=True)
    ]


def _group_counts(
    shape: FrameworkShape, assessed: dict[str, _Assessed], excluded: frozenset[str]
) -> list[GroupReadiness]:
    """Per group, without the measures the scope excludes and nobody has assessed (issue 621)."""
    counted = shape.codes - (excluded - assessed.keys())
    return [
        GroupReadiness(
            prefix=group.prefix,
            title_es=group.title_es,
            title_en=group.title_en,
            total=len(group.codes & counted),
            assessed=len(group.codes & assessed.keys()),
            open=sum(1 for c in group.codes & counted if not (c in assessed and assessed[c].done)),
        )
        for group in shape.groups
        if group.codes & counted
    ]


def framework_counts(
    session: Session,
    org: uuid.UUID,
    shapes: Sequence[FrameworkShape],
    today: date,
    *,
    assessed: dict[str, dict[str, _Assessed]] | None = None,
) -> list[FrameworkReadiness]:
    """Counts of the given frameworks, in their order. The number of queries does not depend on
    how many there are (volume-performance spec). `assessed` saves reading the assessments again."""
    keys = [s.key for s in shapes]
    if assessed is None:
        assessed = _latest_assessments(session, org, keys)
    assigned = _latest_assignments(session, org, keys)
    reviewed = _latest_reviews(session, org, keys)
    scopes = _latest_scopes(session, org, keys)
    return [
        _counts(
            shape,
            {c: a for c, a in assessed[shape.key].items() if c in shape.codes},
            {c: a for c, a in assigned[shape.key].items() if c in shape.codes},
            scope=scopes.get(shape.key),
            review_on=reviewed.get(shape.key),
            today=today,
        )
        for shape in shapes
    ]


def awaiting_confirmation(
    session: Session, org: uuid.UUID, frameworks: Iterable[FrameworkInfo]
) -> dict[str, frozenset[str]]:
    """The measures of each framework that the recorded scope excludes and nobody has assessed:
    not open work anywhere (requirement-register spec, issue 621)."""
    shapes = framework_shapes(session, frameworks)
    keys = [s.key for s in shapes]
    scopes = _latest_scopes(session, org, keys)
    assessed = _latest_assessments(session, org, keys)
    return {s.key: s.excluded(scopes.get(s.key)) - assessed[s.key].keys() for s in shapes}


def finished(
    session: Session, org: uuid.UUID, frameworks: Iterable[FrameworkInfo]
) -> dict[str, frozenset[str]]:
    """The measures of each framework whose latest assessment leaves nothing to do."""
    assessed = _latest_assessments(session, org, [f.key for f in frameworks])
    return {key: frozenset(c for c, a in rows.items() if a.done) for key, rows in assessed.items()}


def _latest_scopes(
    session: Session, org: uuid.UUID, keys: Sequence[str]
) -> dict[str, dict[str, Any]]:
    row = FrameworkScope
    rows = session.execute(
        select(row.framework_key, row.axis_values)
        .where(row.organization_id == org, row.framework_key.in_(keys))
        .ext(distinct_on(row.framework_key))
        .order_by(row.framework_key.desc(), row.decided_at.desc(), row.id.desc())
    )
    return {key: values for key, values in rows}


def open_dues(session: Session, org: uuid.UUID, shapes: Sequence[FrameworkShape]) -> list[date]:
    """The due dates of the measures of these frameworks still to be done."""
    keys = [s.key for s in shapes]
    assessed = _latest_assessments(session, org, keys)
    assigned = _latest_assignments(session, org, keys)
    scopes = _latest_scopes(session, org, keys)
    dues: list[date] = []
    for shape in shapes:
        still_open = _open_codes(shape, assessed[shape.key], scopes.get(shape.key))
        found = assigned[shape.key].items()
        dues += [a.due_on for code, a in found if code in still_open and a.due_on is not None]
    return dues


def _open_codes(
    shape: FrameworkShape, assessed: dict[str, _Assessed], scope: dict[str, Any] | None
) -> set[str]:
    """What is still to be done: not what the scope excludes and nobody has assessed (issue 621)."""
    done = {c for c, a in assessed.items() if a.done}
    return set(shape.codes) - done - (shape.excluded(scope) - assessed.keys())


def _latest_assessments(
    session: Session, org: uuid.UUID, keys: Sequence[str]
) -> dict[str, dict[str, _Assessed]]:
    row = RequirementAssessment
    rows = session.execute(
        select(
            row.framework_key,
            row.requirement_code,
            row.applicability,
            row.implementation,
            row.recorded_at,
            func.cardinality(row.evidence_statement_ids) > 0,
        )
        .where(row.organization_id == org, row.framework_key.in_(keys))
        .ext(distinct_on(row.framework_key, row.requirement_code))
        # Every column descending, so that the "latest" index is read backwards, without a sort.
        .order_by(
            row.framework_key.desc(),
            row.requirement_code.desc(),
            row.recorded_at.desc(),
            row.id.desc(),
        )
    )
    out: dict[str, dict[str, _Assessed]] = defaultdict(dict)
    for key, code, applicability, implementation, recorded_at, cites in rows:
        out[key][code] = _Assessed(applicability, implementation, recorded_at, cites)
    return out


def _latest_assignments(
    session: Session, org: uuid.UUID, keys: Sequence[str]
) -> dict[str, dict[str, _Assigned]]:
    row = RequirementAssignment
    rows = session.execute(
        select(row.framework_key, row.requirement_code, row.owner_user_id, row.due_on)
        .where(row.organization_id == org, row.framework_key.in_(keys))
        .ext(distinct_on(row.framework_key, row.requirement_code))
        .order_by(
            row.framework_key.desc(),
            row.requirement_code.desc(),
            row.assigned_at.desc(),
            row.id.desc(),
        )
    )
    found = [(key, code, owner, due_on) for key, code, owner, due_on in rows]
    # Whoever left, or only reads now, has nothing in their name: that work needs somebody.
    here = contributors(session, org, {owner for _, _, owner, _ in found if owner})
    out: dict[str, dict[str, _Assigned]] = defaultdict(dict)
    for key, code, owner, due_on in found:
        out[key][code] = _Assigned(owner if owner in here else None, due_on)
    return out


def _latest_reviews(session: Session, org: uuid.UUID, keys: Sequence[str]) -> dict[str, date]:
    row = AssessmentReview
    rows = session.execute(
        select(row.framework_key, row.reviewed_on)
        .where(row.organization_id == org, row.framework_key.in_(keys))
        .ext(distinct_on(row.framework_key))
        .order_by(row.framework_key.desc(), row.recorded_at.desc(), row.id.desc())
    )
    return {key: reviewed_on for key, reviewed_on in rows}


def _counts(
    shape: FrameworkShape,
    assessed: dict[str, _Assessed],
    assigned: dict[str, _Assigned],
    *,
    scope: dict[str, Any] | None,
    review_on: date | None,
    today: date,
) -> FrameworkReadiness:
    states = Counter(
        "not_applicable" if a.applicability == "not_applicable" else a.implementation
        for a in assessed.values()
    )
    to_confirm = shape.excluded(scope) - assessed.keys()
    open_codes = _open_codes(shape, assessed, scope)
    owners = Counter(
        owner
        for c in open_codes
        if c in assigned and (owner := assigned[c].owner_user_id) is not None
    )
    dues = [assigned[c].due_on for c in open_codes if c in assigned]
    return FrameworkReadiness(
        key=shape.key,
        name=shape.name,
        status=shape.status,
        total=len(shape.codes),
        assessed=len(assessed),
        implemented=states["implemented"],
        partial=states["partially_implemented"],
        not_implemented=states["not_implemented"],
        not_applicable=states["not_applicable"],
        to_confirm=len(to_confirm),
        has_axes=shape.has_axes,
        scope_defined=scope is not None,
        review_on=review_on,
        overdue=len([d for d in dues if d is not None and d < today]),
        unowned_open=len(open_codes) - owners.total(),
        open_by_owner=dict(owners),
        last_assessed_at=max((a.recorded_at for a in assessed.values()), default=None),
    )
