"""Which requirements have evidence recorded (home-roles spec).

A recorded fact, never a judgement: evidence may be there and prove nothing (ADR-005). It belongs
to the common control, so it counts for every framework mapped to it (ADR-011).
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import Mapping
from atesta_api.modules.evidence.api import controls_with_evidence


def requirements_with_control_evidence(
    session: Session, org: uuid.UUID, framework_keys: Sequence[str]
) -> dict[str, set[str]]:
    """By framework, the codes with evidence on one of their controls; an assessment can also cite
    evidence of its own. Two reads, whatever there is to read (volume-performance spec)."""
    mapped = session.execute(
        select(Mapping.framework_key, Mapping.requirement_code).where(
            Mapping.framework_key.in_(framework_keys),
            Mapping.control_key.in_(controls_with_evidence(session, org)),
            Mapping.retired_at.is_(None),
        )
    )
    out: dict[str, set[str]] = defaultdict(set)
    for key, code in mapped:
        out[key].add(code)
    return out
