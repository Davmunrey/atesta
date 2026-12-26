"""Scans to controls to scores, and scan evidence (scanner-connectors spec). Synthetic catalog."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from atesta_api.modules.compliance.api import active_control_checks
from atesta_api.modules.compliance.detail import _observation
from atesta_api.modules.compliance.routines import due_items
from atesta_api.modules.connections.api import create_connection, disconnect_connection
from atesta_api.modules.evidence.api import ScanOutputFile, register_scan_output
from atesta_api.modules.identity.api import ContextReason, enter_org_context
from atesta_api.modules.scanning import ingest
from atesta_api.modules.scanning import regressions as scan_regressions
from atesta_api.modules.scanning.api import (
    FixtureRunner,
    LocalScanStore,
    ScanJob,
    current_check_results,
    ingest_scan,
    latest_check_dates,
    latest_check_results,
    output_prefix,
    rescore_reviews,
    snapshot_scores,
)
from atesta_core.manifest import build_manifest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from .conftest import ORG_A

FIXTURES = Path(__file__).resolve().parents[4] / "scanner" / "fixtures" / "synthetic"
P = "prowler"
TENANT = {"m365": "11111111-1111-4111-8111-111111111111", "google_workspace": "C0fixture1"}
LISTED = {
    "m365": [
        "entra_admin_consent_workflow_enabled",
        "entra_admin_users_cloud_only",
        "entra_admin_users_mfa_enabled",
        "exchange_external_email_tagging_enabled",
        "exchange_mailbox_audit_bypass_disabled",
        "exchange_transport_rules_whitelist_disabled",
    ],
    "google_workspace": [
        "calendar_external_invitations_warning",
        "calendar_external_sharing_primary_calendar",
        "chat_apps_installation_disabled",
        "chat_external_file_sharing_disabled",
    ],
}
# Controls and the m365 fixture: mfa PASS, cloud_only FAIL, consent only a muted FAIL (manual),
# audit_bypass MANUAL, tagging PASS, transport_rules no finding (not evaluated).
CATALOG = """
INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes, status,
  catalog_version) VALUES ('fw_scan', 'S', '1', 'EU', 'src', 'test', 'released', 'r1');
INSERT INTO controls (key, title_es, title_en, description_es, description_en, manual,
  retired_at) VALUES
 ('scan.mfa', 't', 't', 'd', 'd', false, NULL), ('scan.cloud', 't', 't', 'd', 'd', false, NULL),
 ('scan.mixed', 't', 't', 'd', 'd', false, NULL),
 ('scan.reviews', 't', 't', 'd', 'd', false, NULL),
 ('scan.google', 't', 't', 'd', 'd', false, NULL),
 ('scan.paper', 't', 't', 'd', 'd', true, NULL),
 ('scan.retired', 't', 't', 'd', 'd', false, now());
INSERT INTO checks (engine, check_id, engine_version, retired_at) VALUES
 ('prowler', 'entra_admin_users_mfa_enabled', '5.52.0', NULL),
 ('prowler', 'entra_admin_users_cloud_only', '5.52.0', NULL),
 ('prowler', 'exchange_transport_rules_whitelist_disabled', '5.52.0', NULL),
 ('prowler', 'exchange_mailbox_audit_bypass_disabled', '5.52.0', NULL),
 ('prowler', 'exchange_external_email_tagging_enabled', '5.52.0', NULL),
 ('prowler', 'entra_admin_consent_workflow_enabled', '5.52.0', now()),
 ('prowler', 'calendar_external_sharing_primary_calendar', '5.52.0', NULL);
INSERT INTO control_checks (control_key, engine, check_id, retired_at) VALUES
 ('scan.mfa', 'prowler', 'entra_admin_users_mfa_enabled', NULL),
 ('scan.mfa', 'prowler', 'exchange_transport_rules_whitelist_disabled', now()),
 ('scan.mfa', 'prowler', 'entra_admin_consent_workflow_enabled', NULL),
 ('scan.cloud', 'prowler', 'entra_admin_users_cloud_only', NULL),
 ('scan.mixed', 'prowler', 'entra_admin_users_mfa_enabled', NULL),
 ('scan.mixed', 'prowler', 'exchange_transport_rules_whitelist_disabled', NULL),
 ('scan.reviews', 'prowler', 'exchange_mailbox_audit_bypass_disabled', NULL),
 ('scan.reviews', 'prowler', 'exchange_external_email_tagging_enabled', NULL),
 ('scan.google', 'prowler', 'calendar_external_sharing_primary_calendar', NULL),
 ('scan.paper', 'prowler', 'entra_admin_users_mfa_enabled', NULL),
 ('scan.retired', 'prowler', 'entra_admin_users_mfa_enabled', NULL);
INSERT INTO requirements (framework_key, code, title_es, source) VALUES
 ('fw_scan', 'S-1', 't', 's'), ('fw_scan', 'S-2', 't', 's'), ('fw_scan', 'S-3', 't', 's'),
 ('fw_scan', 'S-4', 't', 's'), ('fw_scan', 'S-5', 't', 's'), ('fw_scan', 'S-6', 't', 's');
INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes, status,
  catalog_version) VALUES ('fw_scan_own', 'O', '1', 'EU', 'src', 'test', 'released', 'r1');
INSERT INTO requirements (framework_key, code, title_es, source) VALUES
 ('fw_scan_own', 'Z-1', 't', 's'), ('fw_scan_own', 'Z-2', 't', 's');
INSERT INTO mappings (framework_key, requirement_code, control_key, rationale, source) VALUES
 ('fw_scan_own', 'Z-1', 'scan.mfa', 'r', 's'), ('fw_scan_own', 'Z-2', 'scan.mfa', 'r', 's'),
 ('fw_scan', 'S-1', 'scan.mfa', 'r', 's'), ('fw_scan', 'S-2', 'scan.cloud', 'r', 's'),
 ('fw_scan', 'S-3', 'scan.mixed', 'r', 's'), ('fw_scan', 'S-4', 'scan.reviews', 'r', 's'),
 ('fw_scan', 'S-5', 'scan.google', 'r', 's'), ('fw_scan', 'S-6', 'scan.paper', 'r', 's');
"""
SCAN = text(
    "INSERT INTO scans (id, organization_id, connection_id, provider, trigger, status, engine,"
    " engine_version, output_prefix, attempts) VALUES (:id, :org, :conn, :provider, 'user',"
    " 'collected', 'prowler', '5.52.0', :prefix, 1)"
)
NOT_APPLICABLE = text(
    "INSERT INTO requirement_assessments (id, organization_id, framework_key, requirement_code,"
    " applicability, implementation, regularly_reviewed, recorded_by) VALUES (:id, :org,"
    " 'fw_scan_own', 'Z-1', 'not_applicable', 'not_implemented', false, :by)"
)
M365_CONNECTION = uuid.UUID("cccccccc-0000-4000-8000-000000000365")
GOOGLE_CONNECTION = uuid.UUID("cccccccc-0000-4000-8000-0000000000aa")


@pytest.fixture(scope="module", autouse=True)
def catalog(superuser: Engine, probe: object) -> None:
    with superuser.begin() as conn:
        conn.exec_driver_sql(CATALOG)


@pytest.fixture(autouse=True)
def dev_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATESTA_ENV", "test")


@pytest.fixture
def tx(app_engine: Engine, probe: object) -> Iterator[Session]:
    """REPEATABLE READ transaction in org A's context, rolled back at the end."""
    with app_engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        outer = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        enter_org_context(session, ORG_A, ContextReason.JOB)
        try:
            yield session
        finally:
            session.close()
            outer.rollback()


@pytest.fixture
def store(tmp_path: Path) -> LocalScanStore:
    return LocalScanStore(tmp_path / "scans")


def ingested(
    session: Session,
    store: LocalScanStore,
    provider: str,
    connection: uuid.UUID,
    at: datetime,
    ocsf: bytes | None = None,
    scan_id: uuid.UUID | None = None,
    listed: list[str] | None = None,
    excluded: dict[str, str] | None = None,
    empty: object = None,
) -> uuid.UUID:
    """An ingested scan; at is its ingested_at, since one test transaction has one now()."""
    scan_id = scan_id or uuid.uuid4()
    prefix = output_prefix(ORG_A, scan_id, 1)
    if ocsf is None:
        FixtureRunner(store, FIXTURES).run(ScanJob(ORG_A, scan_id, 1, provider))
    else:
        store.write(prefix + "prowler.ocsf.json", ocsf)
        files = {"prowler.ocsf.json": ocsf}
        if empty is not None:
            files["empty.json"] = json.dumps(empty).encode()
            store.write(prefix + "empty.json", files["empty.json"])
        store.write(prefix + "manifest.json", build_manifest(files))
    session.execute(
        SCAN,
        {"id": scan_id, "org": ORG_A, "conn": connection, "provider": provider, "prefix": prefix},
    )
    status = ingest_scan(
        session,
        scan_id,
        store=store,
        tenant=TENANT[provider],
        listed=listed or LISTED[provider],
        excluded=excluded or {},
    )
    assert status in ("succeeded", "partial")
    session.execute(
        text("UPDATE scans SET ingested_at = :at, finished_at = :at WHERE id = :id"),
        {"at": at, "id": scan_id},
    )
    return scan_id


def mfa_failing() -> bytes:
    findings = json.loads((FIXTURES / "m365" / "scan.ocsf.json").read_bytes())
    assert findings[0]["metadata"]["event_code"] == "entra_admin_users_mfa_enabled"
    findings[0]["status_code"] = "FAIL"
    return json.dumps(findings).encode()


def snapshot(session: Session, scan_id: uuid.UUID) -> dict[str, Any]:
    query = text(
        "SELECT score, requirement_results FROM score_snapshots"
        " WHERE framework_key = 'fw_scan' AND scan_id = :s"
    )
    row = session.execute(query, {"s": scan_id}).one()
    return {"score": float(row.score), "requirements": row.requirement_results}


T0 = datetime(2026, 11, 1, tzinfo=UTC)
M365_ONLY = {"S-1": "pass", "S-2": "fail", "S-3": "manual", "S-4": "manual", "S-5": "manual"}


def test_a_scan_scores_every_released_framework(tx: Session, store: LocalScanStore) -> None:
    scan_id = ingested(tx, store, "m365", M365_CONNECTION, T0)
    created = snapshot_scores(tx, scan_id)
    assert snapshot(tx, scan_id) == {"score": 50.0, "requirements": {**M365_ONLY, "S-6": "manual"}}
    # Retried job: same snapshots, nothing new.
    assert snapshot_scores(tx, scan_id) == created
    count = text("SELECT count(*) FROM score_snapshots WHERE scan_id = :s")
    assert tx.execute(count, {"s": scan_id}).scalar_one() == len(created)


def test_one_connections_scan_never_erases_anothers(tx: Session, store: LocalScanStore) -> None:
    ingested(tx, store, "m365", M365_CONNECTION, T0)
    google = ingested(tx, store, "google_workspace", GOOGLE_CONNECTION, T0 + timedelta(hours=1))
    snapshot_scores(tx, google)
    assert snapshot(tx, google) == {
        "score": 66.7,
        "requirements": {**M365_ONLY, "S-5": "pass", "S-6": "manual"},
    }


def test_scores_are_as_of_the_scan_so_a_retry_gives_the_same_snapshot(
    tx: Session, store: LocalScanStore
) -> None:
    first = ingested(tx, store, "m365", M365_CONNECTION, T0)
    google = ingested(tx, store, "google_workspace", GOOGLE_CONNECTION, T0 + timedelta(hours=1))
    later = ingested(tx, store, "m365", M365_CONNECTION, T0 + timedelta(hours=2), mfa_failing())
    snapshot_scores(tx, later)
    snapshot_scores(tx, google)  # runs after the later scan, still sees the first m365 scan
    snapshot_scores(tx, first)  # the google scan came after it: not seen
    assert snapshot(tx, later)["requirements"]["S-1"] == "fail"
    assert snapshot(tx, google)["requirements"] == {**M365_ONLY, "S-5": "pass", "S-6": "manual"}
    assert snapshot(tx, first)["requirements"]["S-5"] == "manual"
    # Another connection's latest scan is the newest one before this scan, not the oldest.
    google_next = ingested(
        tx, store, "google_workspace", GOOGLE_CONNECTION, T0 + timedelta(hours=3)
    )
    snapshot_scores(tx, google_next)
    assert snapshot(tx, google_next)["requirements"]["S-1"] == "fail"


def test_a_scans_own_connection_is_that_scan_even_on_a_timestamp_tie(
    tx: Session, store: LocalScanStore
) -> None:
    scan_id = uuid.UUID("00000000-0000-4000-8000-000000000001")
    tie = uuid.UUID("ffffffff-0000-4000-8000-000000000001")  # sorts after scan_id
    ingested(tx, store, "m365", M365_CONNECTION, T0, scan_id=scan_id)
    ingested(tx, store, "m365", M365_CONNECTION, T0, mfa_failing(), scan_id=tie)
    assert (P, "entra_admin_users_mfa_enabled", "fail") not in latest_check_results(tx, scan_id)


def test_latest_results_are_one_scan_per_connection(tx: Session, store: LocalScanStore) -> None:
    ingested(tx, store, "m365", M365_CONNECTION, T0)
    later = ingested(tx, store, "m365", M365_CONNECTION, T0 + timedelta(hours=1), mfa_failing())
    results = latest_check_results(tx, later)
    assert len(results) == len(LISTED["m365"])
    assert (P, "entra_admin_users_mfa_enabled", "fail") in results


def test_current_results_need_every_connections_latest_scan_to_be_recent(
    tx: Session, store: LocalScanStore
) -> None:
    """What the trust page leans on: an old failure is not forgotten by leaving its scan out."""
    ingested(tx, store, "google_workspace", GOOGLE_CONNECTION, T0)
    ingested(tx, store, "m365", M365_CONNECTION, T0 + timedelta(days=5), mfa_failing())
    assert current_check_results(tx, ORG_A, T0 + timedelta(days=1)) == []
    both = current_check_results(tx, ORG_A, T0)
    assert len(both) == len(LISTED["m365"]) + len(LISTED["google_workspace"])
    assert (P, "entra_admin_users_mfa_enabled", "fail") in both


def test_an_unfinished_or_rejected_scan_is_not_scored(tx: Session) -> None:
    scan_id = uuid.uuid4()
    tx.execute(
        SCAN,
        {"id": scan_id, "org": ORG_A, "conn": M365_CONNECTION, "provider": "m365", "prefix": None},
    )
    assert snapshot_scores(tx, scan_id) == {}


EVIDENCE = text(
    "SELECT e.storage_key, e.kind, e.source_type, e.source_id, e.sha256, e.size_bytes,"
    " e.media_type, e.title, array_agg(l.control_key ORDER BY l.control_key) AS controls"
    " FROM evidence e LEFT JOIN evidence_controls l ON l.evidence_id = e.id"
    " WHERE e.source_id = :s GROUP BY e.id ORDER BY e.storage_key"
)


def test_ingest_registers_the_output_as_evidence_of_every_control_with_a_result(
    tx: Session, store: LocalScanStore
) -> None:
    scan_id = ingested(tx, store, "m365", M365_CONNECTION, T0)
    prefix = output_prefix(ORG_A, scan_id, 1)
    manifest = json.loads(store.read(prefix + "manifest.json"))["files"][0]
    rows = [tuple(r) for r in tx.execute(EVIDENCE, {"s": scan_id})]
    # scan.mixed (a check not evaluated), scan.google (out of scope), scan.paper (manual
    # control) and scan.retired have no result from this scan: no link.
    controls = ["scan.cloud", "scan.mfa", "scan.reviews"]
    assert [r[0] for r in rows] == [prefix + "manifest.json", prefix + "prowler.ocsf.json"]
    assert all(r[1:4] == ("scan_output", "scan", scan_id) for r in rows)
    assert all(r[6:] == ("application/json", r[0].rsplit("/", 1)[1], controls) for r in rows)
    assert rows[1][4:6] == (manifest["sha256"], manifest["size"])
    assert len(rows[0][4]) == 64


def test_a_rejected_scan_registers_no_evidence(tx: Session, store: LocalScanStore) -> None:
    scan_id = uuid.uuid4()
    FixtureRunner(store, FIXTURES, "wrong-tenant.ocsf.json").run(ScanJob(ORG_A, scan_id, 1, "m365"))
    prefix = output_prefix(ORG_A, scan_id, 1)
    row = {"id": scan_id, "org": ORG_A, "conn": M365_CONNECTION, "provider": "m365"}
    tx.execute(SCAN, {**row, "prefix": prefix})
    status = ingest_scan(
        tx, scan_id, store=store, tenant=TENANT["m365"], listed=LISTED["m365"], excluded={}
    )
    assert status == "failed"
    assert tx.execute(EVIDENCE, {"s": scan_id}).all() == []
    assert snapshot_scores(tx, scan_id) == {}


@pytest.mark.parametrize("control", ["scan.retired", "scan.unknown"])
def test_scan_evidence_links_only_active_controls(tx: Session, control: str) -> None:
    scan_id = uuid.uuid4()
    key = f"{output_prefix(ORG_A, scan_id, 1)}manifest.json"
    with pytest.raises(ValueError, match="unknown or retired controls"):
        register_scan_output(
            tx,
            organization_id=ORG_A,
            scan_id=scan_id,
            files=[ScanOutputFile(key, "0" * 64, 1, "application/json")],
            control_keys=["scan.mfa", control],
            collected_at=T0,
        )


# --- human reviews of manual controls (manual-control-review spec, PR 2) -------------------

REVIEW = text(
    "INSERT INTO control_reviews (organization_id, id, control_key, status, rationale,"
    " valid_until, reviewed_by, reviewed_at) VALUES (:org, gen_random_uuid(), :control, :status,"
    " 'acta', :until, gen_random_uuid(), :at)"
)


def review(
    session: Session,
    status: str,
    at: datetime,
    until: datetime | None = None,
    control: str = "scan.paper",
) -> None:
    valid_until = (until or at + timedelta(days=365)).date()
    session.execute(
        REVIEW,
        {"org": ORG_A, "control": control, "status": status, "until": valid_until, "at": at},
    )


@pytest.mark.parametrize(("status", "score"), [("pass", 66.7), ("fail", 33.3)])
def test_a_current_review_decides_its_manual_control(
    tx: Session, store: LocalScanStore, status: str, score: float
) -> None:
    review(tx, status, T0 - timedelta(days=1))
    scan_id = ingested(tx, store, "m365", M365_CONNECTION, T0)
    snapshot_scores(tx, scan_id)
    assert snapshot(tx, scan_id) == {"score": score, "requirements": {**M365_ONLY, "S-6": status}}


def test_the_latest_review_as_of_the_scan_wins(tx: Session, store: LocalScanStore) -> None:
    review(tx, "fail", T0 - timedelta(days=2))
    review(tx, "pass", T0 - timedelta(days=1))
    review(tx, "fail", T0 + timedelta(days=1))  # after the scan: not part of its snapshot
    scan_id = ingested(tx, store, "m365", M365_CONNECTION, T0)
    snapshot_scores(tx, scan_id)
    assert snapshot(tx, scan_id)["requirements"]["S-6"] == "pass"


def test_an_expired_review_leaves_the_control_manual(tx: Session, store: LocalScanStore) -> None:
    review(tx, "fail", T0 - timedelta(days=400), until=T0 - timedelta(days=300))
    review(tx, "pass", T0 - timedelta(days=30), until=T0 - timedelta(days=1))  # latest, expired
    scan_id = ingested(tx, store, "m365", M365_CONNECTION, T0)
    snapshot_scores(tx, scan_id)
    assert snapshot(tx, scan_id)["requirements"]["S-6"] == "manual"


def test_a_review_never_decides_an_automated_control(tx: Session, store: LocalScanStore) -> None:
    review(tx, "pass", T0 - timedelta(days=1), control="scan.cloud")
    scan_id = ingested(tx, store, "m365", M365_CONNECTION, T0)
    snapshot_scores(tx, scan_id)
    assert snapshot(tx, scan_id)["requirements"]["S-2"] == "fail"


def chain(session: Session, scan_id: uuid.UUID) -> list[tuple[uuid.UUID, uuid.UUID | None, str]]:
    """Every fw_scan snapshot of the scan, oldest first: (id, supersedes_id, S-6 result)."""
    rows = session.execute(
        text(
            "SELECT id, supersedes_id, requirement_results ->> 'S-6' FROM score_snapshots"
            " WHERE framework_key = 'fw_scan' AND scan_id = :s ORDER BY computed_at, supersedes_id"
            " NULLS FIRST"
        ),
        {"s": scan_id},
    )
    return [(i, s, r) for i, s, r in rows]


def test_rescoring_after_a_review_corrects_the_latest_scans_snapshot(
    tx: Session, store: LocalScanStore
) -> None:
    older = ingested(tx, store, "m365", M365_CONNECTION, T0 - timedelta(days=7))
    latest = ingested(tx, store, "m365", M365_CONNECTION, T0)
    snapshot_scores(tx, older)
    snapshot_scores(tx, latest)
    review(tx, "pass", T0 + timedelta(hours=1))
    created = rescore_reviews(tx, ORG_A, as_of=T0 + timedelta(hours=2))
    assert set(created) == {"fw_scan", "fw_scan_own"}
    (original, _, before), (correction, supersedes, after) = chain(tx, latest)
    assert (before, after, supersedes, correction) == (
        "manual",
        "pass",
        original,
        created["fw_scan"],
    )
    assert len(chain(tx, older)) == 1  # history stays as it was recorded

    review(tx, "fail", T0 + timedelta(hours=3))
    again = rescore_reviews(tx, ORG_A, as_of=T0 + timedelta(hours=4))
    tip = tx.execute(
        text(
            "SELECT supersedes_id, requirement_results ->> 'S-6' FROM score_snapshots WHERE id = :i"
        ),
        {"i": again["fw_scan"]},
    ).one()
    assert tuple(tip) == (correction, "fail")  # one linear chain: the new tip supersedes the last


def test_rescoring_without_an_ingested_scan_does_nothing(tx: Session) -> None:
    review(tx, "pass", T0)
    assert rescore_reviews(tx, ORG_A, as_of=T0 + timedelta(hours=1)) == {}


# --- ended connections (scanner-connectors spec: results of active connections only) -------


def _connection(session: Session, provider: str) -> uuid.UUID:
    created = create_connection(
        session,
        organization_id=ORG_A,
        provider=provider,
        display_name=provider,
        created_by=uuid.uuid4(),
    )
    return created.id


def test_a_disconnected_connections_results_leave_the_score(
    tx: Session, store: LocalScanStore
) -> None:
    m365, google = _connection(tx, "m365"), _connection(tx, "google_workspace")
    ingested(tx, store, "m365", m365, T0)
    disconnect_connection(tx, m365)
    later = ingested(tx, store, "google_workspace", google, T0 + timedelta(days=30))
    assert not any(
        c.startswith(("entra", "exchange")) for _, c, _ in latest_check_results(tx, later)
    )
    snapshot_scores(tx, later)
    assert snapshot(tx, later)["requirements"]["S-1"] == "manual"  # was 'pass' from the old tenant


def test_a_stale_fail_from_a_disconnected_connection_clears_after_reconnecting(
    tx: Session, store: LocalScanStore
) -> None:
    old = _connection(tx, "m365")
    ingested(tx, store, "m365", old, T0, mfa_failing())
    disconnect_connection(tx, old)
    fixed = ingested(tx, store, "m365", _connection(tx, "m365"), T0 + timedelta(days=1))
    snapshot_scores(tx, fixed)
    assert snapshot(tx, fixed)["requirements"]["S-1"] == "pass"  # was 'fail' forever


def test_a_connection_not_yet_active_still_counts(tx: Session, store: LocalScanStore) -> None:
    m365, google = _connection(tx, "m365"), _connection(tx, "google_workspace")  # pending setup
    ingested(tx, store, "m365", m365, T0)
    later = ingested(tx, store, "google_workspace", google, T0 + timedelta(hours=1))
    snapshot_scores(tx, later)
    assert snapshot(tx, later)["requirements"]["S-1"] == "pass"


# --- controls that stop passing (control-regressions spec, #615) -----------------------------


def ocsf(**statuses: str) -> bytes:
    """The m365 fixture with some checks changed; "none" leaves a check without any finding."""
    findings = json.loads((FIXTURES / "m365" / "scan.ocsf.json").read_bytes())
    for f in findings:
        f["status_code"] = statuses.get(f["metadata"]["event_code"], f["status_code"])
    return json.dumps([f for f in findings if f["status_code"] != "none"]).encode()


def mfa(status: str) -> bytes:
    return ocsf(entra_admin_users_mfa_enabled=status)


def regressions(session: Session) -> list[tuple[str, str | None]]:
    query = text("SELECT control_key, outcome FROM control_regressions ORDER BY detected_at, 1")
    return [tuple(r) for r in session.execute(query)]


def worsened(session: Session) -> list[str]:
    return [i.title for i in due_items(session, ORG_A) if i.kind == "control_worsened"]


def notices(session: Session) -> list[dict[str, Any]]:
    query = text("SELECT metadata FROM audit_events WHERE action = 'scan.controls_worsened'")
    return list(session.scalars(query))


def test_a_control_that_stops_passing_is_raised_once_until_it_passes(
    tx: Session, store: LocalScanStore
) -> None:
    m365 = _connection(tx, "m365")
    ingested(tx, store, "m365", m365, T0)
    assert (regressions(tx), worsened(tx)) == ([], [])
    for day in (1, 2):  # still failing the next day: nothing new
        ingested(tx, store, "m365", m365, T0 + timedelta(days=day), mfa("FAIL"))
        assert [r for r in regressions(tx) if r[0] == "scan.mfa"] == [("scan.mfa", None)]
        [event] = notices(tx)
    # scan.mixed had no result (one of its checks was never evaluated), and scan.cloud failed.
    assert event == {"provider": "m365", "connection_id": str(m365), "controls": 1}
    queued = text("SELECT count(*) FROM procrastinate_jobs WHERE task_name LIKE '%notify_event'")
    assert tx.scalar(queued) == 1
    [item] = [i for i in due_items(tx, ORG_A) if i.kind == "control_worsened"]
    assert (item.framework_key, item.requirement_code) == ("fw_scan", "S-1")
    assert (item.title, item.title_en, item.due_on, item.overdue) == ("t", "t", None, False)
    ingested(tx, store, "m365", m365, T0 + timedelta(days=3))
    assert (regressions(tx), worsened(tx)) == ([("scan.mfa", "passed")], [])
    ingested(tx, store, "m365", m365, T0 + timedelta(days=4), mfa("FAIL"))
    assert len(regressions(tx)) == len(notices(tx)) == 2


def test_a_first_scan_and_a_control_that_already_failed_raise_nothing(
    tx: Session, store: LocalScanStore
) -> None:
    m365 = _connection(tx, "m365")
    ingested(tx, store, "m365", m365, T0, mfa("FAIL"))
    ingested(tx, store, "m365", m365, T0 + timedelta(days=1), mfa("FAIL"))
    second = _connection(tx, "m365")  # another tenant, whose first scan fails what passes here
    ingested(tx, store, "m365", m365, T0 + timedelta(days=2))
    ingested(tx, store, "m365", second, T0 + timedelta(days=3), mfa("FAIL"))
    assert (regressions(tx), notices(tx)) == ([], [])


def test_a_scan_that_could_not_look_neither_hides_nor_ends_it(
    tx: Session, store: LocalScanStore
) -> None:
    m365 = _connection(tx, "m365")
    ingested(tx, store, "m365", m365, T0)
    ingested(tx, store, "m365", m365, T0 + timedelta(days=1), mfa("none"))
    assert regressions(tx) == []
    ingested(tx, store, "m365", m365, T0 + timedelta(days=2), mfa("FAIL"))
    ingested(tx, store, "m365", m365, T0 + timedelta(days=3), mfa("none"))
    assert (regressions(tx), worsened(tx)) == ([("scan.mfa", None)], ["t"])
    ingested(tx, store, "m365", m365, T0 + timedelta(days=4), mfa("MANUAL"))
    assert regressions(tx) == [("scan.mfa", "manual")]


def test_a_check_with_nothing_left_to_look_at_ends_it_and_hides_no_other_result(
    tx: Session, store: LocalScanStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#810: what failed was deleted, and the list is now empty."""
    monkeypatch.setattr(ingest, "ATESTA", P)  # only a definition's run says what was empty
    m365, other = _connection(tx, "m365"), _connection(tx, "m365")
    ingested(tx, store, "m365", m365, T0)
    ingested(tx, store, "m365", m365, T0 + timedelta(days=1), mfa("FAIL"))
    assert regressions(tx) == [("scan.mfa", None)]
    gone = ["entra_admin_users_mfa_enabled"]
    later = T0 + timedelta(days=2)
    scan = ingested(tx, store, "m365", m365, later, mfa("none"), empty=gone)
    assert (regressions(tx), worsened(tx)) == ([("scan.mfa", "manual")], [])
    snapshot_scores(tx, scan)
    assert snapshot(tx, scan)["requirements"]["S-1"] == "manual"  # never a pass on its own
    seen = [s for _, check, s in latest_check_results(tx, scan) if check in gone]
    assert (seen, _observation(seen)) == (["nothing_to_check"], "nothing_to_check")
    assert latest_check_dates(tx, scan)[P, gone[0]] == later
    # Another connection that passes is no longer hidden by the empty one.
    scan = ingested(tx, store, "m365", other, T0 + timedelta(days=3))
    snapshot_scores(tx, scan)
    assert snapshot(tx, scan)["requirements"]["S-1"] == "pass"
    # Its date is the one of the scan that saw it pass, not of the one that had nothing to look at.
    assert latest_check_dates(tx, scan)[P, gone[0]] == T0 + timedelta(days=3)


@pytest.mark.parametrize("failed_before", [False, True])
def test_a_failure_after_an_empty_list_is_raised(
    tx: Session, store: LocalScanStore, monkeypatch: pytest.MonkeyPatch, failed_before: bool
) -> None:
    monkeypatch.setattr(ingest, "ATESTA", P)
    m365 = _connection(tx, "m365")
    gone = ["entra_admin_users_mfa_enabled"]
    ingested(tx, store, "m365", m365, T0)
    if failed_before:
        ingested(tx, store, "m365", m365, T0 + timedelta(days=1), mfa("FAIL"))
    ingested(tx, store, "m365", m365, T0 + timedelta(days=2), mfa("none"), empty=gone)
    assert worsened(tx) == []
    ingested(tx, store, "m365", m365, T0 + timedelta(days=3), mfa("FAIL"))
    assert worsened(tx) == ["t"]


def test_a_disconnected_connection_ends_what_it_raised(tx: Session, store: LocalScanStore) -> None:
    old = _connection(tx, "m365")
    ingested(tx, store, "m365", old, T0)
    ingested(tx, store, "m365", old, T0 + timedelta(days=1), mfa("FAIL"))
    disconnect_connection(tx, old)
    assert worsened(tx) == []  # gone at once; the record closes with the next scan
    ingested(tx, store, "google_workspace", _connection(tx, "google_workspace"), T0)
    assert regressions(tx) == [("scan.mfa", "disconnected")]


def test_it_stays_while_another_live_connection_fails_it(
    tx: Session, store: LocalScanStore
) -> None:
    a, b = _connection(tx, "m365"), _connection(tx, "m365")
    for connection in (a, b):
        ingested(tx, store, "m365", connection, T0)
    for connection in (a, b):
        ingested(tx, store, "m365", connection, T0 + timedelta(days=1), mfa("FAIL"))
    disconnect_connection(tx, a)
    assert worsened(tx) == ["t"]
    ingested(tx, store, "m365", b, T0 + timedelta(days=2), mfa("FAIL"))
    assert (regressions(tx), worsened(tx)) == ([("scan.mfa", None)], ["t"])
    ingested(tx, store, "m365", b, T0 + timedelta(days=3))
    assert (regressions(tx), worsened(tx)) == ([("scan.mfa", "disconnected")], [])


def test_access_that_comes_back_raises_what_still_fails(tx: Session, store: LocalScanStore) -> None:
    a, b = _connection(tx, "m365"), _connection(tx, "m365")
    status = text("UPDATE connections SET status = :s WHERE id = :id")
    ingested(tx, store, "m365", a, T0)
    ingested(tx, store, "m365", a, T0 + timedelta(days=1), mfa("FAIL"))
    tx.execute(status, {"s": "revoked", "id": a})
    ingested(tx, store, "m365", b, T0 + timedelta(days=2))
    assert (regressions(tx), worsened(tx)) == ([("scan.mfa", "disconnected")], [])
    tx.execute(status, {"s": "pending_setup", "id": a})
    ingested(tx, store, "m365", a, T0 + timedelta(days=3), mfa("FAIL"))
    assert (len(regressions(tx)), worsened(tx)) == (2, ["t"])


@pytest.mark.parametrize("gone", ["excluded", "unlisted", "retired"])
def test_a_control_nothing_checks_any_more_is_left_to_a_person(
    tx: Session, store: LocalScanStore, monkeypatch: pytest.MonkeyPatch, gone: str
) -> None:
    m365 = _connection(tx, "m365")
    ingested(tx, store, "m365", m365, T0)
    ingested(tx, store, "m365", m365, T0 + timedelta(days=1), mfa("FAIL"))
    checks = ["entra_admin_users_mfa_enabled", "entra_admin_consent_workflow_enabled"]
    listed, output = LISTED["m365"], mfa("FAIL")
    excluded: dict[str, str] = {}
    if gone == "retired":
        left = {k: v for k, v in active_control_checks(tx).items() if k != "scan.mfa"}
        monkeypatch.setattr(scan_regressions, "active_control_checks", lambda _: left)
        assert worsened(tx) == []  # hidden at once
    else:
        output = ocsf(**dict.fromkeys(checks, "none"))
        excluded = dict.fromkeys(checks, "excluded") if gone == "excluded" else {}
        listed = [c for c in listed if gone == "excluded" or c not in checks]
    ingested(
        tx, store, "m365", m365, T0 + timedelta(days=2), output, listed=listed, excluded=excluded
    )
    assert (regressions(tx), worsened(tx)) == ([("scan.mfa", "manual")], [])


def test_a_check_new_to_the_scanner_raises_nothing(tx: Session, store: LocalScanStore) -> None:
    m365, new = _connection(tx, "m365"), "exchange_mailbox_audit_bypass_disabled"
    known = [c for c in LISTED["m365"] if c != new]
    ingested(tx, store, "m365", m365, T0, ocsf(**{new: "none"}), listed=known)
    ingested(tx, store, "m365", m365, T0 + timedelta(days=1), ocsf(**{new: "FAIL"}))
    assert (regressions(tx), notices(tx)) == ([], [])  # scan.reviews passed, and now fails


def test_the_task_links_to_a_measure_the_organization_works_on(
    tx: Session, store: LocalScanStore
) -> None:
    m365 = _connection(tx, "m365")
    ingested(tx, store, "m365", m365, T0)
    ingested(tx, store, "m365", m365, T0 + timedelta(days=1), mfa("FAIL"))

    def place() -> tuple[str | None, str | None]:
        [item] = [i for i in due_items(tx, ORG_A) if i.kind == "control_worsened"]
        return item.framework_key, item.requirement_code

    assert place() == ("fw_scan", "S-1")
    tx.execute(NOT_APPLICABLE, {"id": uuid.uuid4(), "org": ORG_A, "by": uuid.uuid4()})
    assert place() == ("fw_scan_own", "Z-2")  # it works on this framework, and Z-1 is not its own


def test_the_application_closes_a_regression_and_never_deletes_it(superuser: Engine) -> None:
    query = text("SELECT has_table_privilege('atesta_app', 'control_regressions', :p)")
    with superuser.connect() as conn:
        assert [conn.scalar(query, {"p": p}) for p in ("UPDATE", "DELETE")] == [True, False]
