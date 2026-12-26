"""Scan results to control results to score snapshots (scanner-connectors spec).

Scores come only from catalog rows read through compliance.api; no framework name appears here
(rule 9). A snapshot for a scan is computed as of that scan: the scan's own results plus, for
every other connection, its latest scan ingested no later. A retried job therefore writes the
same snapshot, and one connection's scan never erases another's results.

Manual controls take the human review current at the same moment (manual-control-review spec).
A review recorded later reaches the score through rescore_reviews: a correction snapshot of the
latest scan, so recorded history is never rewritten.
"""

import uuid
from datetime import datetime

from atesta_core.controls import NOTHING_TO_CHECK, control_results
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.api import (
    active_control_checks,
    reviewed_control_results,
    scoreable_framework_keys,
    snapshot_chain_tip,
    snapshot_framework,
)
from atesta_api.modules.connections.api import ended_connection_ids
from atesta_api.modules.scanning.ingest import ScanNotFoundError
from atesta_api.modules.scanning.models import Scan, ScanCheckResult

RESCORE_TASK = "atesta:rescore_reviews"  # the worker's namespaced name; a worker test pins it


def _ingested(session: Session, scan_id: uuid.UUID) -> Scan | None:
    scan = session.scalars(select(Scan).where(Scan.id == scan_id)).one_or_none()
    if scan is None:
        raise ScanNotFoundError(str(scan_id))
    return scan if scan.ingested_at is not None else None


def _scans_as_of(session: Session, scan: Scan) -> list[uuid.UUID]:
    """This scan and the latest of every other connection that has not ended.

    A disconnected or revoked connection's last scan describes a tenant Atesta no longer reads:
    its passes would linger and its failures could never clear (spec: active connections).
    """
    ended = ended_connection_ids(session, scan.organization_id)
    others = (
        select(Scan.id)
        .where(
            Scan.connection_id != scan.connection_id,
            Scan.connection_id.not_in(ended),
            Scan.ingested_at.is_not(None),
            Scan.ingested_at <= scan.ingested_at,
        )
        .ext(distinct_on(Scan.connection_id))
        .order_by(Scan.connection_id, Scan.ingested_at.desc(), Scan.id.desc())
    )
    return [scan.id, *session.execute(others).scalars()]


def _as_of(session: Session, scan: Scan) -> list[tuple[str, str, str]]:
    return _results(session, _scans_as_of(session, scan))


def _results(session: Session, scans: list[uuid.UUID]) -> list[tuple[str, str, str]]:
    rows = session.execute(
        select(ScanCheckResult.engine, ScanCheckResult.check_id, ScanCheckResult.status)
        .where(ScanCheckResult.scan_id.in_(scans))
        .order_by(ScanCheckResult.scan_id, ScanCheckResult.engine, ScanCheckResult.check_id)
    )
    return [(engine, check_id, status) for engine, check_id, status in rows]


def latest_check_results(session: Session, scan_id: uuid.UUID) -> list[tuple[str, str, str]]:
    """(engine, check_id, status) of the latest ingested scan per connection, as of this scan."""
    scan = _ingested(session, scan_id)
    return [] if scan is None else _as_of(session, scan)


def current_check_results(
    session: Session, organization_id: uuid.UUID, since: datetime
) -> list[tuple[str, str, str]]:
    """(engine, check_id, status) of the latest scan of every connection that has not ended. None
    at all when one of those scans is older than `since`: an old pass is not leaned on, and an old
    failure is not forgotten."""
    ended = ended_connection_ids(session, organization_id)
    scans = session.execute(
        select(Scan.id, Scan.ingested_at)
        .where(
            Scan.organization_id == organization_id,
            Scan.connection_id.not_in(ended),
            Scan.ingested_at.is_not(None),
        )
        .ext(distinct_on(Scan.connection_id))
        .order_by(Scan.connection_id, Scan.ingested_at.desc(), Scan.id.desc())
    ).all()
    if any(at is None or at < since for _, at in scans):
        return []
    return _results(session, [scan_id for scan_id, _ in scans])


def latest_check_dates(session: Session, scan_id: uuid.UUID) -> dict[tuple[str, str], datetime]:
    """When each of those results was observed, by (engine, check_id): with several connections,
    the oldest one, because the check says no more than that. One with nothing to look at saw
    nothing, so its date counts only when no other connection has a result."""
    scan = _ingested(session, scan_id)
    if scan is None:
        return {}
    oldest = func.min(func.coalesce(Scan.finished_at, Scan.ingested_at))
    looked = ScanCheckResult.status != NOTHING_TO_CHECK
    rows = session.execute(
        select(
            ScanCheckResult.engine,
            ScanCheckResult.check_id,
            func.coalesce(oldest.filter(looked), oldest),
        )
        .join(
            Scan,
            (Scan.organization_id == ScanCheckResult.organization_id)
            & (Scan.id == ScanCheckResult.scan_id),
        )
        .where(ScanCheckResult.scan_id.in_(_scans_as_of(session, scan)))
        .group_by(ScanCheckResult.engine, ScanCheckResult.check_id)
    )
    return {(engine, check_id): at for engine, check_id, at in rows}


def snapshot_scores(session: Session, scan_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """{framework key: snapshot id}, one per scoreable framework; empty if not ingested.

    The caller's transaction must be REPEATABLE READ (snapshot_framework refuses otherwise).
    """
    scan = _ingested(session, scan_id)
    if scan is None or scan.ingested_at is None:
        return {}
    results = control_results(active_control_checks(session), _as_of(session, scan))
    results += reviewed_control_results(session, scan.organization_id, scan.ingested_at)
    created = {}
    for key in scoreable_framework_keys(session):
        snapshot_id = snapshot_framework(
            session,
            organization_id=scan.organization_id,
            framework_key=key,
            scan_id=scan.id,
            control_results=results,
        )
        if snapshot_id is not None:
            created[key] = snapshot_id
    return created


def rescore_reviews(
    session: Session, organization_id: uuid.UUID, as_of: datetime | None = None
) -> dict[str, uuid.UUID]:
    """{framework key: correction id} for the org's latest ingested scan; empty without one.

    Check results stay as of that scan; manual controls take the reviews current at as_of
    (default: now). Each correction supersedes the tip of its chain, so the chain stays linear.
    The caller's transaction must be REPEATABLE READ.
    """
    scan = session.scalars(
        select(Scan)
        .where(Scan.organization_id == organization_id, Scan.ingested_at.is_not(None))
        .order_by(Scan.ingested_at.desc(), Scan.id.desc())
        .limit(1)
    ).one_or_none()
    if scan is None:
        return {}
    moment = as_of or session.execute(select(func.now())).scalar_one()
    results = control_results(active_control_checks(session), _as_of(session, scan))
    results += reviewed_control_results(session, organization_id, moment)
    created = {}
    for key in scoreable_framework_keys(session):
        snapshot_id = snapshot_framework(
            session,
            organization_id=organization_id,
            framework_key=key,
            scan_id=scan.id,
            control_results=results,
            supersedes_id=snapshot_chain_tip(session, organization_id, key, scan.id),
        )
        if snapshot_id is not None:
            created[key] = snapshot_id
    return created
