"""An upload queues its scan and the worker records our own antivirus's result (eu-hosting spec).
Real PostgreSQL with RLS; clamd is a stand-in, which infra/tests/test_clamd.py makes real."""

import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import cast

import pytest
from atesta_worker import antivirus, context, jobs
from atesta_worker.antivirus import AntivirusConfig, AntivirusUnavailableError, Clamd
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_control_workspace import workspace as workspace
from .test_evidence_files import upload
from .test_evidence_malware import ScanningStore, key_of, stored_scans
from .test_evidence_malware import scanning as scanning
from .test_file_scan_job import notify_jobs
from .test_members import events, org_with


class FakeClamd:
    def __init__(self) -> None:
        self.answer = "no_threats_found"
        self.fresh = True
        self.scanned: list[bytes] = []

    def check_signatures(self, now: datetime) -> None:
        if not self.fresh:
            raise AntivirusUnavailableError("old signatures")

    def scan(self, data: bytes) -> str:
        self.scanned.append(data)
        return self.answer


@pytest.fixture
def clamd(app_engine: Engine, scanning: ScanningStore) -> Iterator[FakeClamd]:
    scanning.scan_queued = True
    context.configure(app_engine)
    fake = FakeClamd()
    antivirus.configure(AntivirusConfig(cast(Clamd, fake), scanning))
    yield fake
    antivirus.configure(None)


def scan_jobs(superuser: Engine, org: str) -> list[dict[str, str]]:
    query = text(
        "SELECT args FROM procrastinate_jobs WHERE task_name = 'atesta:scan_file'"
        " AND queue_name = 'files' AND args->>'organization_id' = :o"
    )
    with superuser.connect() as conn:
        return list(conn.execute(query, {"o": org}).scalars())


def test_an_upload_queues_one_scan_with_ids_only_and_a_clean_file_opens(
    client: TestClient, superuser: Engine, workspace: str, clamd: FakeClamd
) -> None:
    org, subs = org_with(client, superuser)
    submission = str(uuid.uuid4())
    item = upload(client, org, workspace, subs["owner"], submission_id=submission).json()
    upload(client, org, workspace, subs["owner"], submission_id=submission)  # a retry
    assert item["file"]["scan_status"] == "pending"
    [job] = scan_jobs(superuser, org)
    assert job == {"organization_id": org, "evidence_id": item["id"]}
    path = f"/api/v1/orgs/{org}/evidence/{item['id']}/file"
    assert client.get(path, headers=auth(subs["owner"])).status_code == 409

    jobs.scan_file(**job)
    jobs.scan_file(**job)  # a job that runs twice reads and records once
    assert stored_scans(superuser, item["id"]) == [("no_threats_found", None)]
    assert len(clamd.scanned) == 1
    got = client.get(path, headers=auth(subs["owner"]))
    assert got.status_code == 200 and got.content == clamd.scanned[0]


def test_malware_stays_blocked_and_is_announced(
    client: TestClient, superuser: Engine, workspace: str, clamd: FakeClamd
) -> None:
    org, subs = org_with(client, superuser)
    item = upload(client, org, workspace, subs["owner"]).json()
    clamd.answer = "threats_found"
    jobs.scan_file(org, item["id"])
    assert stored_scans(superuser, item["id"]) == [("threats_found", None)]
    assert events(superuser, org, "evidence.file_malware_found") == 1
    assert len(notify_jobs(superuser, org)) == 1


def test_old_signatures_scan_nothing_and_leave_the_file_pending(
    client: TestClient, superuser: Engine, workspace: str, clamd: FakeClamd
) -> None:
    org, subs = org_with(client, superuser)
    item = upload(client, org, workspace, subs["owner"]).json()
    clamd.fresh = False
    with pytest.raises(AntivirusUnavailableError):
        jobs.scan_file(org, item["id"])
    assert stored_scans(superuser, item["id"]) == [] and clamd.scanned == []


@pytest.mark.parametrize("change", ["swapped", "missing"])
def test_bytes_that_are_not_the_recorded_ones_are_never_clean(
    client: TestClient,
    superuser: Engine,
    workspace: str,
    scanning: ScanningStore,
    clamd: FakeClamd,
    change: str,
) -> None:
    org, subs = org_with(client, superuser)
    item = upload(client, org, workspace, subs["owner"]).json()
    path = scanning.root / key_of(superuser, item["id"])
    if change == "swapped":
        path.write_bytes(b"x" * path.stat().st_size)
    else:
        path.unlink()
    jobs.scan_file(org, item["id"])
    assert stored_scans(superuser, item["id"]) == [("failed", None)] and clamd.scanned == []


def test_another_organizations_file_is_not_found(
    client: TestClient, superuser: Engine, workspace: str, clamd: FakeClamd
) -> None:
    org, subs = org_with(client, superuser)
    other, _ = org_with(client, superuser)
    item = upload(client, org, workspace, subs["owner"]).json()
    jobs.scan_file(other, item["id"])
    assert clamd.scanned == [] and stored_scans(superuser, item["id"]) == []


def test_a_store_scanned_by_the_cloud_queues_nothing(
    client: TestClient, superuser: Engine, workspace: str, scanning: ScanningStore
) -> None:
    org, subs = org_with(client, superuser)
    upload(client, org, workspace, subs["owner"])
    assert scan_jobs(superuser, org) == []
