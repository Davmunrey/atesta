"""Controls that stopped passing, as work to do (control-regressions spec, #615)."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.goals import followed_frameworks
from atesta_api.modules.compliance.models import (
    Control,
    FrameworkScope,
    Mapping,
    Requirement,
    RequirementAssessment,
)
from atesta_api.modules.scanning.api import open_regressions


@dataclass(frozen=True, slots=True)
class Worsened:
    id: uuid.UUID
    title_es: str
    title_en: str | None
    detected_at: datetime
    framework_key: str | None  # a measure the control supports; None when no framework has one
    requirement_code: str | None


def _own_work(session: Session, org: uuid.UUID) -> tuple[set[str], set[tuple[str, str]]]:
    """The frameworks the organization has scoped or assessed, and the measures it recorded as not
    applicable."""
    row = RequirementAssessment
    latest = session.execute(
        select(row.framework_key, row.requirement_code, row.applicability)
        .where(row.organization_id == org)
        .ext(distinct_on(row.framework_key, row.requirement_code))
        .order_by(
            row.framework_key.desc(),
            row.requirement_code.desc(),
            row.recorded_at.desc(),
            row.id.desc(),
        )
    ).all()
    scoped = session.scalars(
        select(FrameworkScope.framework_key).where(FrameworkScope.organization_id == org).distinct()
    )
    return (
        {*scoped, *(r.framework_key for r in latest)},
        {(r.framework_key, r.requirement_code) for r in latest if r[2] == "not_applicable"},
    )


def control_places(
    session: Session, org: uuid.UUID, keys: Collection[str], *, applicable: bool = False
) -> dict[str, tuple[str, str]]:
    """For each of these controls that a followed framework asks for, one measure it supports; with
    `applicable`, never one that the organization recorded as not applicable."""
    started, excluded = _own_work(session, org)
    places: dict[str, tuple[str, str]] = {}
    rows = session.execute(
        select(Mapping.control_key, Mapping.framework_key, Mapping.requirement_code)
        .join(
            Requirement,
            (Requirement.framework_key == Mapping.framework_key)
            & (Requirement.code == Mapping.requirement_code),
        )
        .where(
            Mapping.control_key.in_(keys),
            Mapping.framework_key.in_([f.key for f in followed_frameworks(session, org)]),
            Mapping.retired_at.is_(None),
            Requirement.retired_at.is_(None),
        )
        .order_by(Mapping.framework_key, Mapping.requirement_code)
    ).all()
    # A framework it works on comes first, and there a measure that applies to it.
    for control, framework, code in sorted(
        rows,
        key=lambda r: (
            r.framework_key not in started,
            (r.framework_key, r.requirement_code) in excluded,
        ),
    ):
        if not applicable or (framework, code) not in excluded:
            places.setdefault(control, (framework, code))
    return places


def worsened_controls(session: Session, org: uuid.UUID) -> list[Worsened]:
    regressions = open_regressions(session, org)
    if not regressions:
        return []
    keys = {r.control_key for r in regressions}
    controls = {c.key: c for c in session.scalars(select(Control).where(Control.key.in_(keys)))}
    places = control_places(session, org, keys)
    out = []
    for r in regressions:
        titles = controls[r.control_key]
        place = places.get(r.control_key, (None, None))
        out.append(Worsened(r.id, titles.title_es, titles.title_en, r.detected_at, *place))
    return out
