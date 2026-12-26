"""A scan's list of accounts: sealed by the wrapper, opened once at ingest."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from atesta_api.modules.compliance.accounts import account_presence, account_systems
from atesta_api.modules.scanning.api import FixtureRunner, LocalScanStore, finish_attempt
from atesta_api.modules.scanning.runners import output_prefix
from atesta_api.modules.scanning.sealing import (
    ACCOUNTS_FILE,
    new_key,
    open_listing,
    public_half,
    seal,
)
from atesta_core.accounts import Account, Listing, write_listing
from atesta_core.manifest import build_manifest
from atesta_scanner import accounts as scanner
from atesta_scanner.job import load_job
from sqlalchemy import text
from sqlalchemy.orm import Session

from .conftest import ORG_A
from .test_scan_attempts import FIXTURES, row, start
from .test_scan_attempts import dev_env as dev_env
from .test_scan_attempts import scan_id as scan_id
from .test_scan_attempts import store as store
from .test_scan_ingest import ingest as ingest_it


def key_of(session: Session, scan_id: uuid.UUID) -> str | None:
    found = session.execute(text("SELECT accounts_key FROM scans WHERE id = :i"), {"i": scan_id})
    return found.scalar_one()


def ingest(session: Session, store: LocalScanStore, scan_id: uuid.UUID) -> str:
    return ingest_it(session, store, scan_id)


def reading(session: Session) -> dict[str, Any]:
    query = text("SELECT reason, total FROM account_readings WHERE organization_id = :o")
    return dict(session.execute(query, {"o": ORG_A}).mappings().one())


def test_the_wrapper_and_the_api_seal_and_open_the_same_file(
    db_rollback: Session, scan_id: uuid.UUID, store: LocalScanStore
) -> None:
    start(db_rollback, scan_id, store)
    job = load_job(store.read(f"{ORG_A}/scans/{scan_id}/attempt-1/job.json"))
    key = key_of(db_rollback, scan_id)
    assert key is not None and job.accounts_key == public_half(key)
    people = (Account("1", "Ana", "ana@fixture.example", True),)
    data = scanner.sealed(job, lambda: list(people))[scanner.ACCOUNTS_FILE]
    assert scanner.ACCOUNTS_FILE == ACCOUNTS_FILE
    assert open_listing(key, scan_id, 1, data) == Listing(people)
    for wrong in (
        open_listing(key, scan_id, 2, data),  # another attempt's
        open_listing(new_key(), scan_id, 1, data),
        open_listing(key, scan_id, 1, data[:-1]),
        open_listing(key, scan_id, 1, None),
        open_listing(key, scan_id, 1, seal(public_half(key), scan_id, 1, b"[]")),
    ):
        assert wrong == Listing(reason="unsealed")


def test_a_scan_records_its_accounts_and_forgets_how_to_open_them(
    db_rollback: Session, scan_id: uuid.UUID, store: LocalScanStore
) -> None:
    job = start(db_rollback, scan_id, store).job
    assert FixtureRunner(store, FIXTURES).run(job) == 0
    finish_attempt(db_rollback, job, 0, final=False)
    assert key_of(db_rollback, scan_id) is not None  # ingest still needs it
    ingest(db_rollback, store, scan_id)
    assert key_of(db_rollback, scan_id) is None
    [system] = account_systems(db_rollback, ORG_A)
    assert (system.state, system.total, system.disabled, system.pending) == ("read", 7, 2, 0)
    found = account_presence(db_rollback, ORG_A, system.connection_id, "diego@fixture.example")
    assert found.state == "disabled" and found.read_at is not None
    assert (datetime.now(UTC) - found.read_at).total_seconds() < 600
    ingest(db_rollback, store, scan_id)  # delivered twice
    assert reading(db_rollback) == {"reason": None, "total": 7}
    stored = store.read(output_prefix(ORG_A, scan_id, 1) + ACCOUNTS_FILE)
    assert b"fixture.example" not in stored
    files = db_rollback.execute(
        text("SELECT storage_key FROM evidence WHERE organization_id = :o"), {"o": ORG_A}
    )
    assert not [k for k in files.scalars() if k and k.endswith(ACCOUNTS_FILE)]


def test_a_scan_without_its_list_says_that_it_was_not_read(
    db_rollback: Session, scan_id: uuid.UUID, store: LocalScanStore
) -> None:
    job = start(db_rollback, scan_id, store).job
    prefix = output_prefix(ORG_A, scan_id, 1)
    data = (FIXTURES / "m365" / "scan.ocsf.json").read_bytes()
    store.write(prefix + "prowler.ocsf.json", data)
    store.write(prefix + "manifest.json", build_manifest({"prowler.ocsf.json": data}))
    finish_attempt(db_rollback, job, 0, final=False)
    assert ingest(db_rollback, store, scan_id) in ("partial", "succeeded")
    assert reading(db_rollback) == {"reason": "unsealed", "total": 0}


@pytest.mark.parametrize("exit_code", [10, 20])
def test_a_scan_that_fails_keeps_no_key(
    db_rollback: Session, scan_id: uuid.UUID, store: LocalScanStore, exit_code: int
) -> None:
    job = start(db_rollback, scan_id, store).job
    finish_attempt(db_rollback, job, exit_code, final=True)
    assert row(db_rollback, scan_id)["finished"]
    assert key_of(db_rollback, scan_id) is None


def test_each_attempt_has_its_own_key_and_a_redelivered_job_still_starts(
    db_rollback: Session, scan_id: uuid.UUID, store: LocalScanStore
) -> None:
    path = f"{ORG_A}/scans/{scan_id}/attempt-1/job.json"
    start(db_rollback, scan_id, store)
    first, written = key_of(db_rollback, scan_id), store.read(path)
    assert start(db_rollback, scan_id, store).job is not None
    assert store.read(path) == written  # write-once: the list of that run will not open
    start(db_rollback, scan_id, store, attempt=2)
    again = json.loads(store.read(f"{ORG_A}/scans/{scan_id}/attempt-2/job.json"))
    key = key_of(db_rollback, scan_id)
    assert key is not None and key != first
    assert again["accounts_key"] == public_half(key)
    assert key not in store.read(f"{ORG_A}/scans/{scan_id}/attempt-2/job.json").decode()


def test_the_development_lists_are_read_whole() -> None:
    for folder in ("m365", "googleworkspace"):
        data = (FIXTURES / folder / "accounts.json").read_bytes()
        key = new_key()
        found = open_listing(key, "s", 1, seal(public_half(key), "s", 1, data))
        assert found.reason is None and found.accounts
        assert write_listing(found) and all(".example" in a.email for a in found.accounts)
