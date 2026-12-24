"""Controls that passed and stopped passing (control-regressions spec, #615).

The ingest compares, in its own transaction, what each control's checks last said with what they
say now. Scans of one organization take turns, so each change is seen by exactly one of them.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from atesta_core.controls import CheckKey, control_results
from atesta_core.scoring import Status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.api import active_control_checks
from atesta_api.modules.connections.api import ended_connection_ids
from atesta_api.modules.notifications.api import queue_event
from atesta_api.modules.scanning.models import ControlRegression, Scan, ScanCheckResult
from atesta_api.platform.audit import record

WORSENED = "scan.controls_worsened"


@dataclass(frozen=True, slots=True)
class OpenRegression:
    id: uuid.UUID
    control_key: str
    detected_at: datetime


def _last_known(
    session: Session, org: uuid.UUID, checks: Mapping[str, Iterable[CheckKey]]
) -> dict[str, Status]:
    """Each control's status by the last conclusive result of its checks, on live connections."""
    evaluated = ScanCheckResult.status != "not_evaluated"
    rows = session.execute(
        select(ScanCheckResult.engine, ScanCheckResult.check_id, ScanCheckResult.status)
        .join(Scan, Scan.id == ScanCheckResult.scan_id)
        .where(
            Scan.organization_id == org,
            ScanCheckResult.organization_id == org,
            Scan.ingested_at.is_not(None),
            Scan.connection_id.not_in(ended_connection_ids(session, org)),
        )
        .ext(distinct_on(Scan.connection_id, ScanCheckResult.engine, ScanCheckResult.check_id))
        .order_by(
            Scan.connection_id,
            ScanCheckResult.engine,
            ScanCheckResult.check_id,
            evaluated.desc(),
            Scan.ingested_at.desc(),
            Scan.id.desc(),
        )
    )
    found = control_results(checks, [(engine, check, status) for engine, check, status in rows])
    return {r.control_id: r.status for r in found}


class Comparison:
    """Made before the scan's rows are written; `finish` runs once they are."""

    def __init__(self, session: Session, scan: Scan) -> None:
        self.session, self.scan, self.org = session, scan, scan.organization_id
        # Held until the ingest commits: the next scan of the organization sees this one.
        key = func.hashtextextended(f"control_regressions:{self.org}", 0)
        session.execute(select(func.pg_advisory_xact_lock(key)))
        self.first = (
            session.scalar(
                select(Scan.id)
                .where(
                    Scan.organization_id == self.org,
                    Scan.connection_id == scan.connection_id,
                    Scan.ingested_at.is_not(None),
                )
                .limit(1)
            )
            is None
        )
        self.checks = active_control_checks(session)
        self.before = _last_known(session, self.org, self.checks)

    def finish(self) -> None:
        after = _last_known(self.session, self.org, self.checks)
        self._close(after)
        if self.first:
            return
        worse = [
            key
            for key, status in after.items()
            if status == Status.FAIL and self.before.get(key) == Status.PASS
        ]
        if not worse:
            return
        opened = self.session.scalars(
            insert(ControlRegression)
            .values(
                [
                    {
                        "id": uuid.uuid4(),
                        "organization_id": self.org,
                        "control_key": key,
                        "scan_id": self.scan.id,
                    }
                    for key in worse
                ]
            )
            .on_conflict_do_nothing()  # one open per control
            .returning(ControlRegression.id)
        ).all()
        if not opened:
            return
        event_id = record(
            self.session,
            organization_id=self.org,
            action=WORSENED,
            target_type="scan",
            target_id=str(self.scan.id),
            metadata={
                "provider": self.scan.provider,
                "connection_id": str(self.scan.connection_id),
                "controls": len(opened),
            },
        )
        queue_event(self.session, self.org, event_id, WORSENED)

    def _close(self, after: Mapping[str, Status]) -> None:
        ended = ended_connection_ids(self.session, self.org)
        rows = self.session.execute(
            select(ControlRegression, Scan.connection_id)
            .join(Scan, Scan.id == ControlRegression.scan_id)
            .where(
                ControlRegression.organization_id == self.org, ControlRegression.ended_at.is_(None)
            )
        )
        for row, connection_id in rows:
            status = after.get(row.control_key)
            if status == Status.PASS:
                outcome = "passed"
            elif status == Status.MANUAL:
                outcome = "manual"
            elif connection_id in ended:
                outcome = "disconnected"
            else:
                continue
            row.outcome, row.ended_scan_id, row.ended_at = outcome, self.scan.id, func.now()
        self.session.flush()


def open_regressions(session: Session, organization_id: uuid.UUID) -> list[OpenRegression]:
    """Open ones on live connections, latest first."""
    rows = session.execute(
        select(ControlRegression.id, ControlRegression.control_key, ControlRegression.detected_at)
        .join(Scan, Scan.id == ControlRegression.scan_id)
        .where(
            ControlRegression.organization_id == organization_id,
            ControlRegression.ended_at.is_(None),
            Scan.connection_id.not_in(ended_connection_ids(session, organization_id)),
        )
        .order_by(ControlRegression.detected_at.desc(), ControlRegression.control_key)
    )
    return [OpenRegression(*row) for row in rows]
