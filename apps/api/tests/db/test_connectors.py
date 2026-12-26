"""Connecting an application with a read-only key, end to end (connector-definitions spec, #741).

The console's requests, the real scanner engine against a synthetic vendor, the first verification
that pins the account, and the ingest that reaches common controls.
"""

import base64
import json
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from atesta_api.main import app
from atesta_api.modules.connections.api import CredentialStoreError
from atesta_api.modules.connections.credentials import LocalCredentialWriter, SealedWriter
from atesta_api.modules.identity.api import ContextReason, enter_org_context
from atesta_api.modules.scanning.api import (
    LocalScanStore,
    finish_attempt,
    ingest_collected,
    queue_scan,
    start_attempt,
)
from atesta_api.ops.erase import _erase_rows
from atesta_scanner.connector import report as verdict
from atesta_scanner.definitions import read_definitions
from atesta_scanner.job import load_job
from atesta_scanner.run import DirectorySink, run_cloud, run_connector
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from .conftest import auth
from .test_erasure_runner import _request
from .test_members import events, org_with
from .test_org_closure import _request_closure

REPO = Path(__file__).resolve().parents[4]
EXPECTED = REPO / "scanner" / "expected"
DEFINITIONS = read_definitions(REPO / "catalog" / "connectors")
KEY = "api-s3cret-value"


@pytest.fixture
def keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("ATESTA_ENV", "test")
    root = tmp_path / "keys"
    app.state.credential_store = LocalCredentialWriter(root)
    yield root
    app.state.credential_store = None


def connect(client: TestClient, org: str, sub: str, key: str = "launchdarkly", **body: Any) -> Any:
    payload = {"account": {}, "credential": {"token": KEY}, **body}
    url = f"/api/v1/orgs/{org}/connectors/{key}/connections"
    return client.post(url, json=payload, headers=auth(sub))


def member(n: int, role: str = "reader") -> dict[str, Any]:
    return {
        "_id": str(n),
        "email": f"{n}@fixture.example",
        "role": role,
        "_pendingInvite": False,
        "_lastSeen": 4102444800000,  # 2100: never too old for this test
    }


def attempt(
    app_engine: Engine,
    org: str,
    scan_id: str,
    root: Path,
    keys: Path,
    **vendor: Any,
) -> str:
    """What the worker and the container do with one queued scan.

    `meanwhile` is what somebody does after the engine read the key and before its answer lands."""
    answers = {
        "/api/v2/caller-identity": {"accountId": vendor.get("account", "acc-1")},
        "/api/v2/members": {"items": vendor.get("members", [member(1, "admin"), member(2)])},
    }
    store = LocalScanStore(root)
    ids = uuid.UUID(org), uuid.UUID(scan_id)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.headers["authorization"] == KEY
        status = vendor.get("status", 200)
        return httpx.Response(status, json=answers[request.url.path] if status == 200 else {})

    with Session(app_engine) as session, session.begin():
        enter_org_context(session, ids[0], ContextReason.JOB)
        started = start_attempt(session, *ids, attempt=1, store=store, expected_root=EXPECTED)
    assert started.job is not None, started.finished
    folder = root / org / "scans" / scan_id / "attempt-1"
    job = load_job((folder / "job.json").read_bytes(), DEFINITIONS)
    assert job.credential_ref is not None
    file = keys / f"{job.credential_ref.removeprefix('local:')}.json"
    credential = json.loads(file.read_text())
    sink = DirectorySink(folder / "out")
    if "prowler" in vendor:  # a cloud: a stand-in for the engine and an `ok` from its verifier
        report = verdict("ok", tenant_id=vendor["tenant"])
        code = run_cloud(
            job,
            DEFINITIONS[job.provider],
            credential,
            sink,
            folder / "work",
            vendor["prowler"],
            lambda *_: report,
        )
    else:

        def as_sent(request: httpx.Request) -> httpx.Response:  # not yet read, as it travels
            made = handler(request)
            return httpx.Response(made.status_code, stream=httpx.ByteStream(made.content))

        vendor_client = httpx.Client(transport=httpx.MockTransport(as_sent))
        code = run_connector(job, DEFINITIONS[job.provider], credential, sink, vendor_client)
    vendor.get("meanwhile", lambda: None)()
    with Session(app_engine) as session, session.begin():
        enter_org_context(session, ids[0], ContextReason.JOB)
        outcome = finish_attempt(session, started.job, int(code), final=True, store=store)
        if outcome.status == "collected":
            return ingest_collected(session, *ids, store=store, root=EXPECTED)
    return outcome.status


def verify(client: TestClient, org: str, sub: str, connection: str) -> str:
    url = f"/api/v1/orgs/{org}/connections/{connection}/verify"
    response = client.post(url, headers=auth(sub))
    assert response.status_code == 202, response.text
    return str(response.json()["id"])


def shown(client: TestClient, org: str, sub: str, connection: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/orgs/{org}/connections/{connection}", headers=auth(sub))
    return dict(response.json())


def test_the_list_and_the_detail_come_from_the_definitions(
    client: TestClient, superuser: Engine, keys: Path
) -> None:
    org, subs = org_with(client, superuser, mem="member")
    base = f"/api/v1/orgs/{org}/connectors"
    listed = client.get(base, headers=auth(subs["mem"])).json()
    assert listed["enabled"] is True
    assert {item["key"] for item in listed["items"]} == set(DEFINITIONS)
    assert all(item["tested_on"] is None for item in listed["items"])  # none met a real account
    detail = client.get(f"{base}/launchdarkly", headers=auth(subs["mem"])).json()
    assert [field["id"] for field in detail["credential"]] == ["token"]
    assert detail["limits"] == ["credential_kind_not_readable"]
    assert detail["setup"] and len(detail["reads"]) == 2
    missing = client.get(f"{base}/nothing", headers=auth(subs["mem"]))
    assert (missing.status_code, missing.json()["detail"]["code"]) == (
        404,
        "connections.connector_not_found",
    )


def test_a_key_connects_verifies_and_reaches_the_results(
    client: TestClient, superuser: Engine, app_engine: Engine, keys: Path, tmp_path: Path
) -> None:
    org, subs = org_with(client, superuser, adm="admin")
    made = connect(client, org, subs["adm"])
    assert made.status_code == 201, made.text
    connection = made.json()
    assert (connection["provider_name"], connection["with_key"]) == ("LaunchDarkly", True)
    assert connection["status"] == "pending_setup"
    scan = verify(client, org, subs["adm"], connection["id"])
    too_many = [member(n, "admin") for n in range(6)]
    status = attempt(app_engine, org, scan, tmp_path / "scans", keys, members=too_many)
    assert status == "succeeded"
    seen = shown(client, org, subs["adm"], connection["id"])
    assert (seen["status"], seen["tenant_id"]) == ("active", "acc-1")
    assert seen["last_verification"]["limits"] == ["credential_kind_not_readable"]
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT engine, check_id, status FROM scan_check_results WHERE scan_id = :s"
                " ORDER BY check_id"
            ),
            {"s": scan},
        ).all()
    assert [tuple(row) for row in rows] == [
        ("atesta", "launchdarkly_members_active", "pass"),
        ("atesta", "launchdarkly_owners_and_admins_limited", "fail"),
    ]
    page = client.get(f"/api/v1/orgs/{org}/scans", headers=auth(subs["adm"])).json()
    assert page["items"][0]["provider_name"] == "LaunchDarkly"


def test_an_empty_list_reaches_the_results_as_nothing_to_check(
    client: TestClient, superuser: Engine, app_engine: Engine, keys: Path, tmp_path: Path
) -> None:
    """#810: read whole and empty, which is neither a pass nor a list that could not be read."""
    org, subs = org_with(client, superuser, adm="admin")
    connection = connect(client, org, subs["adm"]).json()["id"]
    scan = verify(client, org, subs["adm"], connection)
    assert attempt(app_engine, org, scan, tmp_path / "scans", keys, members=[]) == "succeeded"
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT status, reason FROM scan_check_results WHERE scan_id = :s AND check_id=:c"
            ),
            {"s": scan, "c": "launchdarkly_members_active"},
        ).all()
        files = conn.scalars(
            text("SELECT storage_key FROM evidence WHERE source_id = :s"), {"s": scan}
        ).all()
    assert [tuple(row) for row in rows] == [("nothing_to_check", None)]
    assert any(key.endswith("/empty.json") for key in files)
    [shown_scan] = client.get(f"/api/v1/orgs/{org}/scans", headers=auth(subs["adm"])).json()[
        "items"
    ]
    assert shown_scan["evaluated_checks"] == shown_scan["expected_checks"] == 2


def test_a_cloud_connects_with_a_key_of_several_lines_and_reaches_the_results(
    client: TestClient, superuser: Engine, app_engine: Engine, keys: Path, tmp_path: Path
) -> None:
    org, subs = org_with(client, superuser, adm="admin")
    pem = "-----BEGIN KEY-----\nabc\ndef\n-----END KEY-----"
    made = client.post(
        f"/api/v1/orgs/{org}/connectors/github/connections",
        json={
            "account": {"organization": "acme", "app_id": "42"},
            "credential": {"private_key": pem},
        },
        headers=auth(subs["adm"]),
    )
    assert made.status_code == 201, made.text
    finding = json.loads(
        (REPO / "scanner/fixtures/synthetic/googleworkspace/scan.ocsf.json").read_bytes()
    )[0]
    finding["metadata"]["event_code"] = "organization_members_mfa_required"
    finding["cloud"]["account"]["uid"] = "Acme"
    (tmp_path / "found.json").write_text(json.dumps([finding]))
    prowler = tmp_path / "prowler"
    prowler.write_text(
        f"#!{sys.executable}\nimport shutil, sys\n"
        'out = sys.argv[sys.argv.index("-o") + 1]\n'
        f'shutil.copy({str(tmp_path / "found.json")!r}, out + "/prowler.ocsf.json")\n'
    )
    prowler.chmod(0o755)
    scan = verify(client, org, subs["adm"], made.json()["id"])
    cloud = {"prowler": str(prowler), "tenant": "Acme"}
    assert attempt(app_engine, org, scan, tmp_path / "scans", keys, **cloud) == "succeeded"
    seen = shown(client, org, subs["adm"], made.json()["id"])
    assert (seen["status"], seen["tenant_id"]) == ("active", "Acme")
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT engine, check_id FROM scan_check_results"
                " WHERE scan_id = :s AND status IN ('pass', 'fail')"
            ),
            {"s": scan},
        ).all()
    assert [tuple(row) for row in rows] == [("atesta", "github_organization_members_mfa_required")]


def test_the_key_is_nowhere_but_in_the_store(
    client: TestClient, superuser: Engine, keys: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    org, subs = org_with(client, superuser)
    made = connect(client, org, subs["owner"])
    detail = shown(client, org, subs["owner"], made.json()["id"])
    export = client.get(f"/v1/orgs/{org}/export", headers=auth(subs["owner"]))
    refused = connect(client, org, subs["owner"], credential={"token": KEY, KEY: KEY})
    assert refused.status_code == 422
    with superuser.connect() as conn:
        stored = conn.execute(
            text(
                "SELECT (SELECT string_agg(c::text, ' ') FROM connections c)"
                " || (SELECT string_agg(a::text, ' ') FROM audit_events a)"
            )
        ).scalar_one()
    for place in (made.text, json.dumps(detail), export.text, refused.text, stored, caplog.text):
        assert KEY not in place
    assert events(superuser, org, "connection.created") == 1


@pytest.mark.parametrize(
    ("key", "body", "fields"),
    [
        ("launchdarkly", {"credential": {"other": "x"}}, ["token", "unknown"]),
        ("launchdarkly", {"credential": {"token": "two\nlines"}}, ["token"]),
        ("cloudflare", {"account": {"account": "../../x"}}, ["account"]),
        ("cloudflare", {}, ["account"]),
    ],
)
def test_values_the_definition_does_not_accept_store_nothing(
    client: TestClient, superuser: Engine, keys: Path, key: str, body: Any, fields: list[str]
) -> None:
    org, subs = org_with(client, superuser)
    refused = connect(client, org, subs["owner"], key, **body)
    assert refused.status_code == 422
    assert refused.json()["detail"] == {
        "code": "connections.connector_values_invalid",
        "fields": fields,
    }
    assert client.get(f"/api/v1/orgs/{org}/connections", headers=auth(subs["owner"])).json() == []
    assert list(keys.iterdir()) == []


def test_only_admins_connect_and_only_where_there_is_a_store(
    client: TestClient, superuser: Engine, keys: Path
) -> None:
    org, subs = org_with(client, superuser, mem="member")
    assert connect(client, org, subs["mem"]).status_code == 403
    app.state.credential_store = None
    off = connect(client, org, subs["owner"])
    assert (off.status_code, off.json()["detail"]["code"]) == (
        503,
        "connections.credentials_unavailable",
    )
    listed = client.get(f"/api/v1/orgs/{org}/connectors", headers=auth(subs["owner"])).json()
    assert listed["enabled"] is False


def test_a_replaced_key_is_verified_again_against_the_same_account(
    client: TestClient, superuser: Engine, app_engine: Engine, keys: Path, tmp_path: Path
) -> None:
    org, subs = org_with(client, superuser)
    connection = connect(client, org, subs["owner"]).json()["id"]
    root = tmp_path / "scans"
    first = verify(client, org, subs["owner"], connection)
    assert attempt(app_engine, org, first, root, keys) == "succeeded"
    url = f"/api/v1/orgs/{org}/connections/{connection}/key"
    body = {"credential": {"token": KEY}}
    replaced = client.put(url, json=body, headers=auth(subs["owner"]))
    assert (replaced.status_code, replaced.json()["status"]) == (200, "pending_setup")
    assert events(superuser, org, "connection.key_replaced") == 1
    second = verify(client, org, subs["owner"], connection)
    during = client.put(url, json=body, headers=auth(subs["owner"]))
    assert during.status_code == 409  # the verification under way reads the key
    assert attempt(app_engine, org, second, root, keys, account="other") == "blocked"
    after = shown(client, org, subs["owner"], connection)
    assert (after["status"], after["tenant_id"]) == ("pending_setup", "acc-1")


def test_a_vendor_that_does_not_answer_leaves_the_key_ready_to_verify_again(
    client: TestClient, superuser: Engine, app_engine: Engine, keys: Path, tmp_path: Path
) -> None:
    org, subs = org_with(client, superuser)
    connection = connect(client, org, subs["owner"]).json()["id"]
    scan = verify(client, org, subs["owner"], connection)
    assert attempt(app_engine, org, scan, tmp_path / "scans", keys, status=403) != "succeeded"
    assert shown(client, org, subs["owner"], connection)["status"] != "verifying"


def test_a_key_the_vendor_refuses_leaves_the_connection_revoked(
    client: TestClient, superuser: Engine, app_engine: Engine, keys: Path, tmp_path: Path
) -> None:
    org, subs = org_with(client, superuser)
    connection = connect(client, org, subs["owner"]).json()["id"]
    scan = verify(client, org, subs["owner"], connection)
    root = tmp_path / "scans"
    assert attempt(app_engine, org, scan, root, keys, status=401) == "blocked"
    assert shown(client, org, subs["owner"], connection)["status"] == "revoked"


def daily_scan(app_engine: Engine, org: str, connection: str) -> str:
    with Session(app_engine) as session, session.begin():
        ids = uuid.UUID(org), uuid.UUID(connection)
        enter_org_context(session, ids[0], ContextReason.JOB)
        return str(queue_scan(session, *ids, trigger="schedule").id)


@pytest.mark.parametrize("status", [200, 401])
def test_what_was_read_with_the_old_key_says_nothing_about_the_new_one(
    client: TestClient,
    superuser: Engine,
    app_engine: Engine,
    keys: Path,
    tmp_path: Path,
    status: int,
) -> None:
    org, subs = org_with(client, superuser)
    connection = connect(client, org, subs["owner"]).json()["id"]
    root = tmp_path / "scans"
    first = verify(client, org, subs["owner"], connection)
    assert attempt(app_engine, org, first, root, keys) == "succeeded"
    daily = daily_scan(app_engine, org, connection)

    def replace() -> None:
        url = f"/api/v1/orgs/{org}/connections/{connection}/key"
        body = {"credential": {"token": "another"}}
        assert client.put(url, json=body, headers=auth(subs["owner"])).status_code == 200

    attempt(app_engine, org, daily, root, keys, status=status, meanwhile=replace)
    assert shown(client, org, subs["owner"], connection)["status"] == "pending_setup"


def test_an_account_connects_again_after_it_was_disconnected_and_never_twice(
    client: TestClient, superuser: Engine, app_engine: Engine, keys: Path, tmp_path: Path
) -> None:
    org, subs = org_with(client, superuser)
    base, root = f"/api/v1/orgs/{org}", tmp_path / "scans"

    def verified(connection: str, **vendor: Any) -> str:
        scan = verify(client, org, subs["owner"], connection)
        return attempt(app_engine, org, scan, root, keys, **vendor)

    first = connect(client, org, subs["owner"]).json()["id"]
    assert verified(first) == "succeeded"
    twin = connect(client, org, subs["owner"]).json()["id"]
    assert verified(twin) == "blocked"
    last = client.get(f"{base}/scans", headers=auth(subs["owner"])).json()["items"][0]
    assert last["error_code"] == "scanning.account_already_connected"
    assert shown(client, org, subs["owner"], twin)["status"] == "pending_setup"
    assert client.delete(f"{base}/connections/{first}", headers=auth(subs["owner"])).is_success
    assert verified(twin) == "succeeded"
    # A revoked connection leaves its place; it cannot take it back while another holds it.
    daily = daily_scan(app_engine, org, twin)
    assert attempt(app_engine, org, daily, root, keys, status=401) == "blocked"
    third = connect(client, org, subs["owner"]).json()["id"]
    assert verified(third) == "succeeded"
    body = {"credential": {"token": KEY}}
    back = client.put(f"{base}/connections/{twin}/key", json=body, headers=auth(subs["owner"]))
    assert (back.status_code, back.json()["detail"]["code"]) == (
        409,
        "connections.account_already_connected",
    )


def test_a_connection_that_could_not_be_saved_leaves_no_key(
    client: TestClient, superuser: Engine, keys: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)

    def broken(*_: Any, **__: Any) -> None:
        assert len(list(keys.iterdir())) == 1  # the key is in the store by now
        raise CredentialStoreError("the audit failed")

    with monkeypatch.context() as patch:
        patch.setattr("atesta_api.modules.connections.routes._audit", broken)
        with pytest.raises(CredentialStoreError):
            connect(client, org, subs["owner"])
    assert list(keys.iterdir()) == []


def test_a_key_stored_without_an_answer_is_deleted_too(
    client: TestClient, superuser: Engine, keys: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    put = LocalCredentialWriter.put

    def lost(self: LocalCredentialWriter, *args: Any) -> str:
        put(self, *args)
        raise CredentialStoreError("ReadTimeoutError")

    with monkeypatch.context() as patch:
        patch.setattr(LocalCredentialWriter, "put", lost)
        assert connect(client, org, subs["owner"]).status_code == 503
    assert list(keys.iterdir()) == []


def test_a_connection_whose_definition_no_longer_ships_is_blocked(
    client: TestClient,
    superuser: Engine,
    app_engine: Engine,
    keys: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, subs = org_with(client, superuser)
    connection = connect(client, org, subs["owner"]).json()["id"]
    first = verify(client, org, subs["owner"], connection)
    assert attempt(app_engine, org, first, tmp_path / "scans", keys) == "succeeded"
    monkeypatch.setattr("atesta_api.modules.scanning.engines.definition_of", lambda _: None)
    monkeypatch.setattr("atesta_api.modules.scanning.attempts.definition_of", lambda _: None)
    daily = uuid.UUID(daily_scan(app_engine, org, connection))
    with Session(app_engine) as session, session.begin():
        enter_org_context(session, uuid.UUID(org), ContextReason.JOB)
        store = LocalScanStore(tmp_path / "scans")
        started = start_attempt(
            session, uuid.UUID(org), daily, attempt=1, store=store, expected_root=EXPECTED
        )
        assert started.job is None
        assert session.scalar(text("SELECT status FROM scans WHERE id = :i"), {"i": daily}) == (
            "blocked"
        )


def test_disconnecting_deletes_the_key_or_changes_nothing(
    client: TestClient, superuser: Engine, keys: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    connection = connect(client, org, subs["owner"]).json()["id"]
    url = f"/api/v1/orgs/{org}/connections/{connection}"
    store = app.state.credential_store

    def down(ref: str) -> None:
        raise CredentialStoreError("ServiceUnavailable")

    with monkeypatch.context() as patch:
        patch.setattr(store, "delete", down)
        assert client.delete(url, headers=auth(subs["owner"])).status_code == 503
    assert shown(client, org, subs["owner"], connection)["status"] == "pending_setup"
    assert len(list(keys.iterdir())) == 1
    done = client.delete(url, headers=auth(subs["owner"]))
    assert (done.status_code, done.json()["status"]) == (200, "disconnected")
    assert list(keys.iterdir()) == []


class Bucket:
    """The two calls the API's storage user may make. It has no way to read."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes) -> None:  # noqa: N803 - boto3's
        self.files[Key] = Body

    def delete_object(self, *, Bucket: str, Key: str) -> None:  # noqa: N803 - boto3's
        self.files.pop(Key, None)


def test_a_key_outside_aws_is_stored_sealed_and_goes_with_its_connection(
    client: TestClient,
    superuser: Engine,
    app_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATESTA_ENV", "test")
    bucket = Bucket()
    public = X25519PrivateKey.generate().public_key().public_bytes_raw()
    app.state.credential_store = SealedWriter(bucket, "keys", base64.b64encode(public).decode())
    try:
        org, subs = org_with(client, superuser)
        connection = connect(client, org, subs["owner"]).json()["id"]
        name = f"connector/{org}/{connection}"
        assert list(bucket.files) == [name] and KEY.encode() not in bucket.files[name]
        scan = uuid.UUID(verify(client, org, subs["owner"], connection))
        store = LocalScanStore(tmp_path / "scans")
        with Session(app_engine) as session, session.begin():
            enter_org_context(session, uuid.UUID(org), ContextReason.JOB)
            started = start_attempt(
                session, uuid.UUID(org), scan, attempt=1, store=store, expected_root=EXPECTED
            )
            assert started.job is not None
            assert started.job.credential_ref == f"sealed:{name}"
            raw = store.read(f"{org}/scans/{scan}/attempt-1/job.json")
            assert load_job(raw, DEFINITIONS).credential_ref == f"sealed:{name}"
            # The launcher could not open it, or it is gone: the page says what to do.
            outcome = finish_attempt(session, started.job, 11, final=False, store=store)
            assert not outcome.retry
            code = text("SELECT error_code FROM scans WHERE id = :i")
            assert session.scalar(code, {"i": scan}) == "scanning.key_unavailable"
        assert shown(client, org, subs["owner"], connection)["status"] == "pending_setup"
        url = f"/api/v1/orgs/{org}/connections/{connection}"
        assert client.delete(url, headers=auth(subs["owner"])).status_code == 200
        assert bucket.files == {}
    finally:
        app.state.credential_store = None


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE organizations SET trial_ends_at = now() - interval '1 day',"
        " created_at = now() - interval '9 days' WHERE id = :o",
        "UPDATE organizations SET paused_at = now() WHERE id = :o",
    ],
)
def test_a_key_can_be_taken_back_while_the_organization_is_read_only(
    client: TestClient, superuser: Engine, keys: Path, change: str
) -> None:
    org, subs = org_with(client, superuser, adm="admin", mem="member")
    connection = connect(client, org, subs["adm"]).json()["id"]
    url = f"/api/v1/orgs/{org}/connections/{connection}"
    with superuser.begin() as conn:
        conn.execute(text(change), {"o": org})
    assert client.post(url + "/verify", headers=auth(subs["adm"])).status_code == 403
    assert client.delete(url, headers=auth(subs["mem"])).status_code == 403
    assert len(list(keys.iterdir())) == 1
    done = client.delete(url, headers=auth(subs["adm"]))
    assert (done.status_code, done.json()["status"]) == (200, "disconnected")
    assert list(keys.iterdir()) == []


def test_another_organization_reaches_neither_the_connection_nor_its_key(
    client: TestClient, superuser: Engine, keys: Path
) -> None:
    org, subs = org_with(client, superuser)
    connection = connect(client, org, subs["owner"]).json()["id"]
    other, others = org_with(client, superuser)
    body = {"credential": {"token": "theirs"}}
    url = f"/api/v1/orgs/{other}/connections/{connection}/key"
    assert client.put(url, json=body, headers=auth(others["owner"])).status_code == 404
    (path,) = keys.iterdir()
    assert json.loads(path.read_text()) == {"token": KEY}


def test_erasing_an_organization_deletes_its_keys_with_its_rows(
    client: TestClient, superuser: Engine, keys: Path
) -> None:
    org, subs = org_with(client, superuser)
    assert connect(client, org, subs["owner"]).status_code == 201
    _request_closure(superuser, org, days_ago=31)
    request = _request(superuser, uuid.UUID(org))
    with superuser.begin() as conn:
        conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")
        _erase_rows(conn, app.state.credential_store, request, execute=False)
        assert len(list(keys.iterdir())) == 1  # a dry run deletes nothing
        _erase_rows(conn, app.state.credential_store, request, execute=True)
    assert list(keys.iterdir()) == []
