"""What the scans of a period said of each control (auditor-package spec, #871).

Results are kept for good, so nothing new is stored: they are read here, and the arithmetic is in
atesta_core.readings.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection
from datetime import datetime

from atesta_core import readings
from sqlalchemy import Text, and_, case, cast, column, func, select
from sqlalchemy.dialects.postgresql import ARRAY, distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.api import active_control_checks
from atesta_api.modules.connections.api import ended_connection_ids
from atesta_api.modules.scanning.models import Scan, ScanCheckResult

# A bit for each word: a year holds hundreds of thousands of results, and a control only needs to
# know which words its checks said, so Postgres joins them before they travel.
_WORDS = ("pass", "fail", "manual", "not_evaluated", "nothing_to_check")
_SAID = [
    tuple(w for i, w in enumerate(_WORDS) if mask >> i & 1) for mask in range(1 << len(_WORDS))
]


def control_readings(
    session: Session,
    organization_id: uuid.UUID,
    keys: Collection[str],
    since: datetime,
    until: datetime,
) -> dict[str, readings.Readings]:
    """By control, for those read at least once from `since` to `until`. The checks of each
    control are today's, for the whole period."""
    at = func.coalesce(Scan.finished_at, Scan.ingested_at)
    read = (Scan.organization_id == organization_id, Scan.ingested_at.is_not(None))
    columns = select(Scan.id, at, Scan.connection_id)
    within = session.execute(columns.where(*read, at >= since, at <= until)).all()
    if not within:
        return {}
    # How each connection stood when the period began.
    before = session.execute(
        columns.where(*read, at < since)
        .ext(distinct_on(Scan.connection_id))
        .order_by(Scan.connection_id, at.desc(), Scan.id.desc())
    ).all()
    scans = [*before, *within]
    pairs = [
        (key, engine, check)
        for key, checks in active_control_checks(session).items()
        if key in keys
        for engine, check in checks
    ]
    if not pairs:
        return {}
    looked = (
        func.unnest(*(cast([p[i] for p in pairs], ARRAY(Text)) for i in range(3)))
        .table_valued(column("control", Text), column("engine", Text), column("check_id", Text))
        .render_derived()
    )
    result = ScanCheckResult
    rows = session.execute(
        select(
            result.scan_id,
            looked.c.control,
            func.bit_or(case({w: 1 << i for i, w in enumerate(_WORDS)}, value=result.status)),
        )
        .join(looked, and_(looked.c.engine == result.engine, looked.c.check_id == result.check_id))
        .where(
            result.organization_id == organization_id,
            result.scan_id.in_([scan_id for scan_id, _, _ in scans]),
        )
        .group_by(result.scan_id, looked.c.control)
    )
    said: dict[uuid.UUID, dict[str, tuple[str, ...]]] = defaultdict(dict)
    for scan_id, control, mask in rows:
        said[scan_id][control] = _SAID[mask]
    ended = ended_connection_ids(session, organization_id)
    return readings.control_readings(
        [
            readings.Read(moment, str(connection), said.get(scan_id, {}), connection in ended)
            for scan_id, moment, connection in scans
        ],
        since=since,
        until=until,
    )
