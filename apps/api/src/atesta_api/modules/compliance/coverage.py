"""Which requirements have evidence recorded, and since when (management-report spec).

A recorded fact, never a judgement: evidence may be there and prove nothing (ADR-005). It belongs
to the common control, so it counts for every framework mapped to it (ADR-011). Every page that
says how many measures have no evidence reads it here, so no two of them disagree.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import Mapping
from atesta_api.modules.evidence.api import controls_with_evidence


def evidence_since(
    session: Session, org: uuid.UUID, framework_keys: Sequence[str]
) -> dict[str, dict[str, datetime]]:
    """By framework and requirement code, when the first evidence on one of its controls was
    recorded; an assessment can also cite evidence of its own. Two reads, whatever there is."""
    first = controls_with_evidence(session, org)
    mapped = session.execute(
        select(Mapping.framework_key, Mapping.requirement_code, Mapping.control_key).where(
            Mapping.framework_key.in_(framework_keys),
            Mapping.control_key.in_(first),
            Mapping.retired_at.is_(None),
        )
    )
    out: dict[str, dict[str, datetime]] = defaultdict(dict)
    for key, code, control in mapped:
        out[key][code] = min(first[control], out[key].get(code, first[control]))
    return out
