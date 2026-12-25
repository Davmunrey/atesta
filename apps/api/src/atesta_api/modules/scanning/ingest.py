"""Scan ingest (scanner-connectors spec, Ingest and Coverage).

One transaction: lock the scan, check the manifest and every file it lists, parse the OCSF output
strictly, pin every finding to the connected tenant, compute coverage, then insert findings and
one result per listed check, register the manifest and the OCSF file as evidence of every control
the scan gives a result for, and close the scan. Everything is checked before anything is
written, so a rejected scan has no rows. The output is untrusted data (rule 5); errors carry
codes, never values from it (rule 2).
"""

import hashlib
import json
import uuid
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from atesta_core.controls import control_results
from atesta_core.coverage import CheckResult, UnexpectedCheckError, coverage, silent_services
from atesta_core.manifest import ManifestError, verify_manifest
from atesta_core.ocsf import OcsfError, OcsfFinding, TenantMismatchError, parse_findings, pin_tenant
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.api import active_control_checks, record_accounts
from atesta_api.modules.connections.api import scan_target
from atesta_api.modules.evidence.api import ScanOutputFile, register_scan_output
from atesta_api.modules.notifications.api import queue_event
from atesta_api.modules.scanning.engines import ATESTA, excluded_checks, listed_checks, output_file
from atesta_api.modules.scanning.error_codes import OUTPUT_INVALID, TENANT_MISMATCH
from atesta_api.modules.scanning.models import Finding, Scan, ScanCheckResult
from atesta_api.modules.scanning.regressions import Comparison
from atesta_api.modules.scanning.runners import EMPTY_FILE, MANIFEST_FILE, ScanStore
from atesta_api.modules.scanning.sealing import ACCOUNTS_FILE, open_listing
from atesta_api.platform.audit import record
from atesta_api.platform.queue import defer

SNAPSHOT_TASK = "atesta:snapshot_scores"  # the worker's namespaced name; a worker test pins it
OCSF_MAX_BYTES = 100_000_000  # ATESTA_OCSF_MAX_BYTES default; revisit after the live golden


class ScanNotFoundError(LookupError):
    """No such scan in the current org context."""


def _read_output(
    scan: Scan, store: ScanStore, max_bytes: int
) -> tuple[list[ScanOutputFile], list[OcsfFinding], list[str], bytes | None]:
    """The verified manifest and output files, the findings, the checks with nothing to look at,
    and the sealed list of accounts, which is not evidence: nobody could open it later. Only a
    connector definition's run says the third: Prowler's output does not (#810)."""
    prefix = scan.output_prefix
    if prefix is None:
        raise ManifestError("collected scan has no output prefix")
    manifest = store.read(prefix + MANIFEST_FILE)
    if len(manifest) > max_bytes:
        raise ManifestError("manifest is over the size limit")
    files = verify_manifest(manifest, lambda name: store.read(prefix + name), max_bytes)
    ocsf = output_file(scan.engine)
    if ocsf not in files:
        raise ManifestError("manifest does not list the OCSF output")
    kept = [(MANIFEST_FILE, manifest), (ocsf, files[ocsf])]
    empty: list[str] = []
    if scan.engine == ATESTA and EMPTY_FILE in files:  # a cloud's run has none
        kept.append((EMPTY_FILE, files[EMPTY_FILE]))
        empty = _check_ids(files[EMPTY_FILE])
    outputs = [
        ScanOutputFile(
            prefix + name, hashlib.sha256(data).hexdigest(), len(data), "application/json"
        )
        for name, data in kept
    ]
    return outputs, parse_findings(files[ocsf]), empty, files.get(ACCOUNTS_FILE)


def _check_ids(data: bytes) -> list[str]:
    try:
        ids = json.loads(data)
    except (ValueError, RecursionError):
        raise ManifestError("the list of empty checks is not JSON") from None
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise ManifestError("the list of empty checks is malformed")
    return ids


def _register_evidence(
    session: Session, scan: Scan, outputs: list[ScanOutputFile], results: list[CheckResult]
) -> None:
    checks = [(scan.engine, r.check_id, r.status) for r in results]
    controls = control_results(active_control_checks(session), checks)
    register_scan_output(
        session,
        organization_id=scan.organization_id,
        scan_id=scan.id,
        files=outputs,
        control_keys=[c.control_id for c in controls],
        collected_at=scan.started_at or session.execute(select(func.now())).scalar_one(),
    )


def _insert(
    session: Session, model: type[Finding | ScanCheckResult], rows: Sequence[Mapping[str, object]]
) -> None:
    if rows:
        session.execute(insert(model), rows)


def _finish(session: Session, scan: Scan, status: str, metadata: Mapping[str, str | int]) -> str:
    scan.status = status
    scan.finished_at = func.now()
    scan.accounts_key = None  # from here on, nobody opens the list of accounts
    event_id = record(
        session,
        organization_id=scan.organization_id,
        action=f"scan.{status}",
        target_type="scan",
        target_id=str(scan.id),
        metadata={
            "provider": scan.provider,
            "connection_id": str(scan.connection_id),
            "trigger": scan.trigger,
            **metadata,
        },
    )
    queue_event(session, scan.organization_id, event_id, f"scan.{status}")  # notifications spec
    session.flush()
    return status


def ingest_scan(
    session: Session,
    scan_id: uuid.UUID,
    *,
    store: ScanStore,
    tenant: str,
    listed: Iterable[str],
    excluded: Mapping[str, str],
    max_bytes: int = OCSF_MAX_BYTES,
) -> str:
    """Ingest a collected scan and return its status. A retried ingest changes nothing."""
    scan = session.scalars(
        select(Scan)
        .where(Scan.id == scan_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if scan is None:
        raise ScanNotFoundError(str(scan_id))
    if scan.status != "collected":  # ingested_at is set with the terminal status, never alone
        return scan.status
    try:
        outputs, findings, empty, sealed = _read_output(scan, store, max_bytes)
        pin_tenant(findings, scan.provider, tenant)
        results = coverage(findings, listed, excluded, empty)
    except TenantMismatchError:
        return _reject(session, scan, TENANT_MISMATCH)
    except (FileNotFoundError, ManifestError, OcsfError, UnexpectedCheckError):
        return _reject(session, scan, OUTPUT_INVALID)

    comparison = Comparison(session, scan)
    org, engine = scan.organization_id, scan.engine
    _insert(
        session,
        Finding,
        [
            {
                "organization_id": org,
                "scan_id": scan.id,
                "engine": engine,
                "check_id": f.check_id,
                "status": f.status,
                "muted": f.muted,
                "severity": f.severity,
                "service": f.service,
                "resource_type": f.resource_type,
                "resource_uid": f.resource_uid,
                "resource_name": f.resource_name,
                "region": f.region,
                "message": f.message,
            }
            for f in findings
        ],
    )
    _insert(
        session,
        ScanCheckResult,
        [
            {
                "organization_id": org,
                "scan_id": scan.id,
                "engine": engine,
                "check_id": r.check_id,
                "status": r.status,
                "reason": r.reason,
                "pass_count": r.pass_count,
                "fail_count": r.fail_count,
                "manual_count": r.manual_count,
            }
            for r in results
        ],
    )
    _register_evidence(session, scan, outputs, results)
    if scan.accounts_key is not None:  # the job asked for them (account-reading spec)
        record_accounts(
            session,
            org,
            connection_id=scan.connection_id,
            scan_id=scan.id,
            read_at=scan.started_at or scan.queued_at,
            found=open_listing(scan.accounts_key, scan.id, scan.attempts, sealed),
        )
    scan.manifest_sha256 = outputs[0].sha256
    scan.expected_checks = sum(r.expected for r in results)
    scan.evaluated_checks = sum(r.evaluated for r in results)
    scan.ingested_at = func.now()
    status = "partial" if silent_services(results) else "succeeded"
    counts = {"expected_checks": scan.expected_checks, "evaluated_checks": scan.evaluated_checks}
    _finish(session, scan, status, counts)
    comparison.finish()  # controls that stopped passing (control-regressions spec)
    defer(  # commits with the ingest
        session,
        SNAPSHOT_TASK,
        queue="scans",
        organization_id=str(scan.organization_id),
        scan_id=str(scan.id),
    )
    return status


def _reject(session: Session, scan: Scan, code: str) -> str:
    """The whole scan is rejected: no rows, the code on the scan, nothing from the output."""
    scan.error_code = code
    return _finish(session, scan, "failed", {"error_code": code})


def ingest_collected(
    session: Session,
    organization_id: uuid.UUID,
    scan_id: uuid.UUID,
    *,
    store: ScanStore,
    root: Path,
) -> str:
    """ingest_scan job: pin to the connection's tenant, the committed lists for the engine."""
    scan = session.scalars(select(Scan).where(Scan.id == scan_id)).one_or_none()
    if scan is None:
        raise ScanNotFoundError(str(scan_id))
    target = scan_target(session, organization_id, scan.connection_id)
    if target is None or target.external_tenant_id is None:  # never: connections are kept
        raise ScanNotFoundError(str(scan_id))
    return ingest_scan(
        session,
        scan_id,
        store=store,
        tenant=target.external_tenant_id,
        listed=listed_checks(root, scan.provider, scan.engine),
        excluded=excluded_checks(root, scan.provider, scan.engine),
    )
