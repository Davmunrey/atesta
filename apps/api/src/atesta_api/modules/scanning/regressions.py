"""Controls that passed and stopped passing (control-regressions spec, #615).

The ingest compares, in its own transaction, what each control's checks last said with what they
say now. Scans of one organization take turns, so each change is seen by exactly one of them.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from atesta_core.controls import NOTHING_TO_CHECK, CheckKey, control_results
from atesta_core.coverage import EXCLUSION_REASONS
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
UNSEEN = "not_evaluated"
type Results = dict[tuple[uuid.UUID, str, str], str]  # (connection, engine, check) -> status


@dataclass(frozen=True, slots=True)
class OpenRegression:
    id: uuid.UUID
    control_key: str
    detected_at: datetime


@dataclass(frozen=True, slots=True)
class MeasuredControl:
    fails: bool
    failed_at: datetime | None  # when the latest scan that found it failing was read


def _conclusive(session: Session, org: uuid.UUID) -> Results:
    """What each check last said on each live connection.

    A check that the connection's latest scan was meant to evaluate and could not keeps its last
    conclusive result. One that the scan excludes, or no longer lists, is not measured any more
    and says nothing.
    """
    result = ScanCheckResult
    latest = (
        select(Scan.id)
        .where(
            Scan.organization_id == org,
            Scan.ingested_at.is_not(None),
            Scan.connection_id.not_in(ended_connection_ids(session, org)),
        )
        .ext(distinct_on(Scan.connection_id))
        .order_by(Scan.connection_id, Scan.ingested_at.desc(), Scan.id.desc())
    )
    key = (Scan.connection_id, result.engine, result.check_id)
    rows = session.execute(
        select(*key, result.status)
        .join(Scan, Scan.id == result.scan_id)
        .where(
            result.scan_id.in_(session.scalars(latest).all()),
            func.coalesce(result.reason, "").not_in(EXCLUSION_REASONS),
        )
    )
    found: Results = {(c, engine, check): status for c, engine, check, status in rows}
    return found | _earlier(session, org, found, UNSEEN)


def _earlier(session: Session, org: uuid.UUID, found: Results, *skipped: str) -> Results:
    """For the checks that now say one of `skipped`, the last thing they said that is not."""
    unseen = {k for k, status in found.items() if status in skipped}
    if not unseen:
        return {}
    result = ScanCheckResult
    key = (Scan.connection_id, result.engine, result.check_id)
    rows = session.execute(
        select(*key, result.status)
        .join(Scan, Scan.id == result.scan_id)
        .where(
            Scan.organization_id == org,
            Scan.ingested_at.is_not(None),
            Scan.connection_id.in_({c for c, _, _ in unseen}),
            result.check_id.in_({check for _, _, check in unseen}),
            result.status.not_in(skipped),
        )
        .ext(distinct_on(*key))
        .order_by(*key, Scan.ingested_at.desc(), Scan.id.desc())
    )
    return {
        (c, engine, check): status
        for c, engine, check, status in rows
        if (c, engine, check) in unseen
    }


def _controls(checks: Mapping[str, Iterable[CheckKey]], results: Results) -> dict[str, Status]:
    rows = [(engine, check, status) for (_, engine, check), status in results.items()]
    return {r.control_id: r.status for r in control_results(checks, rows)}


class Comparison:
    """Made before the scan's rows are written; `finish` runs once they are."""

    def __init__(self, session: Session, scan: Scan) -> None:
        self.session, self.scan, self.org = session, scan, scan.organization_id
        # Held until the ingest commits: the next scan of the organization sees this one.
        key = func.hashtextextended(f"control_regressions:{self.org}", 0)
        session.execute(select(func.pg_advisory_xact_lock(key)))
        self.checks = active_control_checks(session)
        self.before = _conclusive(session, self.org)
        # An empty list held nothing wrong: what a check that had a result finds after it is new.
        emptied = {k: s for k, s in self.before.items() if s == NOTHING_TO_CHECK}
        had = _earlier(session, self.org, emptied, UNSEEN, NOTHING_TO_CHECK)
        self.before |= dict.fromkeys(had, "pass")

    def finish(self) -> None:
        after = _conclusive(self.session, self.org)
        now = _controls(self.checks, after)
        self._close(now, after)
        # A check's first result on a connection says nothing about a change: only checks that had
        # one are compared, so neither a new connection nor a new check raises anything.
        known = {k: s for k, s in after.items() if self.before.get(k, UNSEEN) != UNSEEN}
        was, compared = _controls(self.checks, self.before), _controls(self.checks, known)
        back = self._hidden_by_this_connection()
        worse = [
            key
            for key, status in compared.items()
            if status == Status.FAIL and (was.get(key) == Status.PASS or key in back)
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

    def _hidden_by_this_connection(self) -> set[str]:
        """Controls whose latest record closed only because this connection's access was revoked.
        Access is back, so one that still fails is raised again."""
        latest = (
            select(ControlRegression.control_key, ControlRegression.outcome, Scan.connection_id)
            .join(Scan, Scan.id == ControlRegression.scan_id)
            .where(ControlRegression.organization_id == self.org)
            .ext(distinct_on(ControlRegression.control_key))
            .order_by(
                ControlRegression.control_key,
                ControlRegression.detected_at.desc(),
                Scan.ingested_at.desc(),
            )
        )
        return {
            key
            for key, outcome, connection_id in self.session.execute(latest)
            if outcome == "disconnected" and connection_id == self.scan.connection_id
        }

    def _close(self, now: Mapping[str, Status], after: Results) -> None:
        ended = ended_connection_ids(self.session, self.org)
        # A check with nothing left to look at measures nothing: what it found is gone.
        measured = {
            (engine, check) for (_, engine, check), s in after.items() if s != NOTHING_TO_CHECK
        }
        rows = self.session.execute(
            select(ControlRegression, Scan.connection_id)
            .join(Scan, Scan.id == ControlRegression.scan_id)
            .where(
                ControlRegression.organization_id == self.org, ControlRegression.ended_at.is_(None)
            )
        )
        for row, connection_id in rows:
            status = now.get(row.control_key)
            if status == Status.FAIL:  # on any live connection
                continue
            if connection_id in ended:
                outcome = "disconnected"
            elif status == Status.PASS:
                outcome = "passed"
            elif status == Status.MANUAL or measured.isdisjoint(
                self.checks.get(row.control_key, ())
            ):
                outcome = "manual"  # its checks leave it to a person, or nothing checks it now
            else:
                continue  # no scan could look
            row.outcome, row.ended_scan_id, row.ended_at = outcome, self.scan.id, func.now()
        self.session.flush()


def measured_controls(session: Session, organization_id: uuid.UUID) -> dict[str, MeasuredControl]:
    """The controls that the live connections pass or fail, by what their checks last said. One
    left to a person is not here (linked-records spec)."""
    results = _conclusive(session, organization_id)
    if not results:
        return {}
    failing = {key for key, status in results.items() if status == Status.FAIL}
    # The scan that found the failure, which a later one that could not look does not renew.
    result = ScanCheckResult
    read_at = session.execute(
        select(Scan.connection_id, result.engine, result.check_id, func.max(Scan.ingested_at))
        .join(Scan, Scan.id == result.scan_id)
        .where(
            Scan.organization_id == organization_id,
            Scan.ingested_at.is_not(None),
            result.check_id.in_({check for _, _, check in failing}),
            result.status == Status.FAIL,
        )
        .group_by(Scan.connection_id, result.engine, result.check_id)
    )
    checks = active_control_checks(session)
    failed_at: dict[CheckKey, datetime] = {}
    for connection, engine, check, at in read_at:
        if at is not None and (connection, engine, check) in failing:
            failed_at[engine, check] = max(at, failed_at.get((engine, check), at))
    return {
        key: MeasuredControl(
            fails=status == Status.FAIL,
            failed_at=max((failed_at[c] for c in checks[key] if c in failed_at), default=None),
        )
        for key, status in _controls(checks, results).items()
        if status in (Status.PASS, Status.FAIL)
    }


def open_regressions(session: Session, organization_id: uuid.UUID) -> list[OpenRegression]:
    """Open ones, latest first. One raised by a connection that has ended counts only while
    another live connection fails the same control; the next scan closes the rest."""
    rows = session.execute(
        select(
            ControlRegression.id,
            ControlRegression.control_key,
            ControlRegression.detected_at,
            Scan.connection_id,
        )
        .join(Scan, Scan.id == ControlRegression.scan_id)
        .where(
            ControlRegression.organization_id == organization_id,
            ControlRegression.ended_at.is_(None),
        )
        .order_by(ControlRegression.detected_at.desc(), ControlRegression.control_key)
    ).all()
    if not rows:
        return []
    checks = active_control_checks(session)
    ended = ended_connection_ids(session, organization_id)
    now: dict[str, Status] = {}
    if any(row.connection_id in ended for row in rows):
        now = _controls(checks, _conclusive(session, organization_id))
    return [
        OpenRegression(row.id, row.control_key, row.detected_at)
        for row in rows
        if row.control_key in checks
        and (row.connection_id not in ended or now.get(row.control_key) == Status.FAIL)
    ]
