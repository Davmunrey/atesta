"""Controls that stopped passing, as work to do (control-regressions spec, #615)."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import Control, Mapping, Requirement
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.scanning.api import open_regressions


@dataclass(frozen=True, slots=True)
class Worsened:
    id: uuid.UUID
    title_es: str
    title_en: str | None
    detected_at: datetime
    framework_key: str | None  # a measure the control supports; None when no framework has one
    requirement_code: str | None


def worsened_controls(session: Session, org: uuid.UUID) -> list[Worsened]:
    regressions = open_regressions(session, org)
    if not regressions:
        return []
    keys = {r.control_key for r in regressions}
    controls = {c.key: c for c in session.scalars(select(Control).where(Control.key.in_(keys)))}
    places: dict[str, tuple[str, str]] = {}
    for control, framework, code in session.execute(
        select(Mapping.control_key, Mapping.framework_key, Mapping.requirement_code)
        .join(
            Requirement,
            (Requirement.framework_key == Mapping.framework_key)
            & (Requirement.code == Mapping.requirement_code),
        )
        .where(
            Mapping.control_key.in_(keys),
            Mapping.framework_key.in_([f.key for f in active_frameworks(session)]),
            Mapping.retired_at.is_(None),
            Requirement.retired_at.is_(None),
        )
        .order_by(Mapping.framework_key, Mapping.requirement_code)
    ):
        places.setdefault(control, (framework, code))
    out = []
    for r in regressions:
        titles = controls[r.control_key]
        place = places.get(r.control_key, (None, None))
        out.append(Worsened(r.id, titles.title_es, titles.title_en, r.detected_at, *place))
    return out
