"""The ZIP of every uploaded file (organization-closure spec, #705): real PostgreSQL."""

import io
import json
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from atesta_api.main import app
from atesta_api.modules.evidence.api import (
    LocalEvidenceStore,
    ObjectRefusedError,
    StoreUnavailableError,
)
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text

from .conftest import auth
from .test_control_workspace import workspace as workspace
from .test_evidence_files import PDF, code, stored_path, upload
from .test_evidence_files import store as store
from .test_members import events, org_with
from .test_org_standing import suspend
from .test_rbac import _add, _future


def export(client: TestClient, org: str, sub: str) -> Response:
    return client.get(f"/api/v1/orgs/{org}/export/files", headers=auth(sub))


def opened(response: Response) -> tuple[dict[str, bytes], list[dict[str, Any]]]:
    """The files by path, and the list that comes with them."""
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        assert all(entry.date_time[0] >= 2026 for entry in archive.infolist())  # when uploaded
        held = {name: archive.read(name) for name in archive.namelist()}
    contents = json.loads(held.pop("files.json"))
    assert contents["format"] == "grulla-files-export/1"
    return held, contents["files"]


def test_the_owner_takes_every_file_of_their_organization_and_no_other(
    client: TestClient, superuser: Engine, workspace: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser, mem="member")
    other, other_subs = org_with(client, superuser)
    a = upload(client, org, workspace, subs["mem"], title="Política de acceso").json()
    b = upload(client, org, workspace, subs["owner"], name="nota.txt", data=b"hola").json()
    upload(client, other, workspace, other_subs["owner"], data=PDF + b"other")
    response = export(client, org, subs["owner"])
    held, listed = opened(response)
    assert held == {
        f"files/{a['id']}/policy.pdf": PDF,
        f"files/{b['id']}/nota.txt": b"hola",
    }
    assert [(f["title"], f["path"], f["left_out"]) for f in listed] == [
        ("Política de acceso", f"files/{a['id']}/policy.pdf", None),
        ("Synthetic policy", f"files/{b['id']}/nota.txt", None),
    ]
    assert listed[0]["sha256"] == a["file"]["sha256"]
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"].startswith(
        f'attachment; filename="grulla-files-{org}-'
    )
    with superuser.connect() as conn:
        recorded = conn.execute(
            text(
                "SELECT metadata FROM audit_events WHERE organization_id = :o"
                " AND action = 'organization.files_exported'"
            ),
            {"o": org},
        ).all()
    assert [r[0] for r in recorded] == [{"files_requested": 2, "left_out": 0}]  # counts, no names


def test_an_organization_without_files_gets_an_empty_list(
    client: TestClient, superuser: Engine, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    assert opened(export(client, org, subs["owner"])) == ({}, [])


@pytest.mark.parametrize("role", ["admin", "member", "auditor"])
def test_only_the_owner_takes_the_files(
    client: TestClient, superuser: Engine, store: LocalEvidenceStore, role: str
) -> None:
    org, _ = org_with(client, superuser)
    someone = _add(superuser, client, org, role, _future() if role == "auditor" else None)
    assert export(client, org, someone).status_code == 403


def test_a_suspended_organizations_owner_still_takes_the_files(
    client: TestClient, superuser: Engine, workspace: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    upload(client, org, workspace, subs["owner"])
    suspend(superuser, org)
    held, _ = opened(export(client, org, subs["owner"]))
    assert list(held.values()) == [PDF]


def test_a_file_that_no_longer_matches_is_left_out_listed_and_audited(
    client: TestClient, superuser: Engine, workspace: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    changed = upload(client, org, workspace, subs["owner"]).json()
    kept = upload(client, org, workspace, subs["owner"], name="nota.txt", data=b"hola").json()
    stored_path(store, superuser, changed["id"]).write_bytes(PDF[:-1] + b"X")
    held, listed = opened(export(client, org, subs["owner"]))
    assert held == {f"files/{kept['id']}/nota.txt": b"hola"}
    assert [(f["path"], f["left_out"]) for f in listed] == [
        (None, "evidence.file_integrity_failed"),
        (f"files/{kept['id']}/nota.txt", None),
    ]
    assert events(superuser, org, "evidence.file_integrity_failed") == 1


class _Scanned(LocalEvidenceStore):
    scanned = True


@pytest.fixture
def scanned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Scanned]:
    monkeypatch.setenv("ATESTA_ENV", "test")
    app.state.evidence_store = _Scanned(tmp_path / "scanned")
    yield app.state.evidence_store
    del app.state.evidence_store


def test_only_files_the_scanner_passed_are_included(
    client: TestClient, superuser: Engine, workspace: str, scanned: _Scanned
) -> None:
    org, subs = org_with(client, superuser)
    items = [upload(client, org, workspace, subs["owner"]).json()["id"] for _ in range(3)]
    with superuser.begin() as conn:
        for item, status in zip(items, ("no_threats_found", "threats_found"), strict=False):
            conn.execute(
                text(
                    "INSERT INTO evidence_file_scans (organization_id, evidence_id, status)"
                    " VALUES (:o, :e, :s)"
                ),
                {"o": org, "e": item, "s": status},
            )
    held, listed = opened(export(client, org, subs["owner"]))
    assert list(held) == [f"files/{items[0]}/policy.pdf"]
    assert [f["left_out"] for f in listed] == [
        None,
        "evidence.file_malware_found",
        "evidence.file_scan_pending",
    ]


def test_an_outage_answers_503_and_a_later_one_breaks_the_download(
    client: TestClient,
    superuser: Engine,
    workspace: str,
    store: LocalEvidenceStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A partial ZIP must never pass for a whole one."""
    org, subs = org_with(client, superuser)
    for _ in range(2):
        upload(client, org, workspace, subs["owner"])
    real, reads = store.read, 0

    def read(key: str, max_bytes: int, version: str | None = None) -> bytes:
        nonlocal reads
        reads += 1
        if reads == fails_at:
            raise StoreUnavailableError("synthetic outage")
        return real(key, max_bytes, version)

    monkeypatch.setattr(store, "read", read)
    fails_at = 1
    refused = export(client, org, subs["owner"])
    assert (refused.status_code, code(refused)) == (503, "evidence.storage_unavailable")
    assert events(superuser, org, "organization.files_exported") == 0
    reads, fails_at = 0, 2
    with pytest.raises(StoreUnavailableError):
        export(client, org, subs["owner"])


def test_a_file_the_store_refuses_does_not_hold_back_the_others(
    client: TestClient,
    superuser: Engine,
    workspace: str,
    store: LocalEvidenceStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In the bucket a missing object answers 403, because the API may not list."""
    org, subs = org_with(client, superuser)
    gone = upload(client, org, workspace, subs["owner"]).json()["id"]
    big = PDF + bytes(3 * 1024 * 1024)
    kept = upload(client, org, workspace, subs["owner"], data=big).json()["id"]
    real = store.read

    def read(key: str, max_bytes: int, version: str | None = None) -> bytes:
        if gone in key:
            raise ObjectRefusedError("AccessDenied")
        return real(key, max_bytes, version)

    monkeypatch.setattr(store, "read", read)
    held, listed = opened(export(client, org, subs["owner"]))
    assert held == {f"files/{kept}/policy.pdf": big}
    assert [f["left_out"] for f in listed] == ["evidence.storage_unavailable", None]
    assert events(superuser, org, "evidence.file_download_refused") == 1
    # When every file is refused it is an outage: no ZIP that holds only its list.
    gone = ""
    nothing = export(client, org, subs["owner"])
    assert (nothing.status_code, code(nothing)) == (503, "evidence.storage_unavailable")


@pytest.mark.parametrize("files", [1, 2])
@pytest.mark.parametrize(
    ("change", "status"),
    [
        ("DELETE FROM memberships m USING users u", 404),
        ("UPDATE memberships m SET role = 'admin' FROM users u", 403),
    ],
)
def test_whoever_stops_being_an_owner_gets_no_further_file(
    client: TestClient,
    superuser: Engine,
    workspace: str,
    store: LocalEvidenceStore,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
    status: int,
    files: int,
) -> None:
    """Each file checks again, and so does the list that ends the ZIP."""
    org, subs = org_with(client, superuser, eva="admin")
    for _ in range(files):
        upload(client, org, workspace, subs["owner"])
    real, reads = store.read, 0

    def then_changed(key: str, max_bytes: int, version: str | None = None) -> bytes:
        nonlocal reads
        reads += 1
        where = " WHERE u.id = m.user_id AND m.organization_id = :o AND u.cognito_sub = :s"
        with superuser.begin() as conn:
            conn.execute(text(change + where), {"o": org, "s": subs["owner"]})
        return real(key, max_bytes, version)

    monkeypatch.setattr(store, "read", then_changed)
    with pytest.raises(RuntimeError) as cut:
        export(client, org, subs["owner"])
    refused = cut.value.__cause__
    assert isinstance(refused, HTTPException) and refused.status_code == status
    assert reads == 1


@pytest.mark.parametrize("files", [1, 2])
def test_a_first_file_left_out_does_not_skip_the_check(
    client: TestClient,
    superuser: Engine,
    workspace: str,
    store: LocalEvidenceStore,
    monkeypatch: pytest.MonkeyPatch,
    files: int,
) -> None:
    """Nothing is sent yet, so whoever is no longer an owner gets an answer and no list."""
    org, subs = org_with(client, superuser, eva="admin")
    for _ in range(files):
        upload(client, org, workspace, subs["owner"])
    reads = 0

    def tampered(key: str, max_bytes: int, version: str | None = None) -> bytes:
        nonlocal reads
        reads += 1
        with superuser.begin() as conn:
            conn.execute(
                text(
                    "DELETE FROM memberships m USING users u WHERE u.id = m.user_id"
                    " AND m.organization_id = :o AND u.cognito_sub = :s"
                ),
                {"o": org, "s": subs["owner"]},
            )
        return b"other bytes"

    monkeypatch.setattr(store, "read", tampered)
    refused = export(client, org, subs["owner"])
    assert (refused.status_code, reads) == (404, 1)
