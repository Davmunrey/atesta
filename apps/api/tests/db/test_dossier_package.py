"""The auditor's package (auditor-package spec, #872): a signed copy and its documents, in one
ZIP, on real PostgreSQL with RLS."""

import hashlib
import io
import json
import zipfile
from collections.abc import Callable
from typing import Any

import pytest
from atesta_api.modules.compliance.copy_keys import CopyKeys, configure_copies
from atesta_api.modules.evidence.api import LocalEvidenceStore, StoreUnavailableError
from copy_support import unb64, verify
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, TextClause, text

from .conftest import auth
from .test_dossier import mapped as mapped
from .test_dossier_copies import signing as signing
from .test_evidence_files import PDF, code, stored_path, upload
from .test_evidence_files import store as store
from .test_files_export import REMOVED
from .test_files_export import scanned as scanned
from .test_members import events, org_with
from .test_org_standing import end_trial, pause
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base
from .test_requirement_register import pack as pack

pytestmark = pytest.mark.usefixtures("signing")
DEMOTED = text(
    "UPDATE memberships m SET role = 'member' FROM users u"
    " WHERE u.id = m.user_id AND m.organization_id = :o AND u.cognito_sub = :s"
)


def package(client: TestClient, org: str, framework: str, sub: str) -> Response:
    return client.get(base(org, framework) + "/dossier/package", headers=auth(sub))


def opened(response: Response) -> tuple[dict[str, str], dict[str, bytes]]:
    """The signed file, and the documents by their path."""
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        held = {name: archive.read(name) for name in archive.namelist()}
    signed: dict[str, str] = json.loads(held.pop("verifiable-copy.json"))
    return signed, held


def path(data: bytes, name: str) -> str:
    return f"documents/{hashlib.sha256(data).hexdigest()[:12]}/{name}"


def test_the_package_holds_the_signed_copy_and_each_document_once(
    client: TestClient, superuser: Engine, mapped: tuple[str, str], store: LocalEvidenceStore
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser, eva="admin")
    other, other_subs = org_with(client, superuser)
    note = b"nota"
    for data, name in ((PDF, "policy.pdf"), (PDF, "again.pdf"), (note, "nota.txt")):
        assert upload(client, org, control, subs["owner"], data=data, name=name).status_code == 201
    upload(client, other, control, other_subs["owner"], data=PDF + b"other")

    response = package(client, org, framework, subs["eva"])
    signed, held = opened(response)
    assert held == {path(PDF, "policy.pdf"): PDF, path(note, "nota.txt"): note}
    assert response.headers["content-type"] == "application/zip"
    assert f'filename="grulla-dossier-{framework}-' in response.headers["content-disposition"]

    (key,) = client.get("/api/v1/dossier-copy-keys").json()["keys"]
    verify(key, signed["protected"], signed["payload"], signed["signature"])
    payload = unb64(signed["payload"])
    listed = {
        e["sha256"]
        for r in json.loads(payload)["dossier"]["requirements"]
        for c in r["controls"]
        for e in c["evidence"]
    }
    assert listed == {hashlib.sha256(d).hexdigest() for d in held.values()}

    copies = client.get(base(org, framework) + "/dossier/copies", headers=auth(subs["owner"]))
    (copy,) = copies.json()["copies"]
    assert copy["sha256"] == hashlib.sha256(payload).hexdigest()
    assert (copy["contents"], copy["documents"]) == ("complete", 2)


def test_a_dossier_without_documents_is_a_package_with_its_copy(
    client: TestClient, superuser: Engine, mapped: tuple[str, str], store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    _, held = opened(package(client, org, mapped[0], subs["owner"]))
    assert held == {}


@pytest.mark.parametrize("role", ["member", "auditor"])
def test_only_who_issues_copies_takes_the_package(
    client: TestClient,
    superuser: Engine,
    mapped: tuple[str, str],
    store: LocalEvidenceStore,
    role: str,
) -> None:
    org, _ = org_with(client, superuser)
    someone = _add(superuser, client, org, role, _future() if role == "auditor" else None)
    assert package(client, org, mapped[0], someone).status_code == 403
    assert events(superuser, org, "framework.copy_issued") == 0


def test_what_a_download_refuses_is_left_out(
    client: TestClient, superuser: Engine, mapped: tuple[str, str], scanned: LocalEvidenceStore
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    statuses = {"clean.txt": "no_threats_found", "bad.txt": "threats_found", "new.txt": None}
    for name, status in statuses.items():
        item = upload(client, org, control, subs["owner"], data=name.encode(), name=name).json()
        if status:
            with superuser.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO evidence_file_scans (organization_id, evidence_id, status)"
                        " VALUES (:o, :e, :s)"
                    ),
                    {"o": org, "e": item["id"], "s": status},
                )
    _, held = opened(package(client, org, framework, subs["owner"]))
    assert list(held.values()) == [b"clean.txt"]


def test_a_document_blocked_in_another_upload_is_left_out(
    client: TestClient, superuser: Engine, mapped: tuple[str, str], scanned: LocalEvidenceStore
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    for status in ("no_threats_found", "threats_found"):
        item = upload(client, org, control, subs["owner"]).json()
        with superuser.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO evidence_file_scans (organization_id, evidence_id, status)"
                    " VALUES (:o, :e, :s)"
                ),
                {"o": org, "e": item["id"], "s": status},
            )
    _, held = opened(package(client, org, framework, subs["owner"]))
    assert held == {}


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        (pause, "identity.organization_paused"),
        (None, "billing.trial_ended"),
    ],
)
def test_an_organization_that_cannot_write_issues_no_package(
    client: TestClient,
    superuser: Engine,
    mapped: tuple[str, str],
    store: LocalEvidenceStore,
    change: Callable[[TestClient, str, str], None] | None,
    refusal: str,
) -> None:
    org, subs = org_with(client, superuser)
    if change:
        change(client, org, subs["owner"])
    else:
        end_trial(superuser, org)
    refused = package(client, org, mapped[0], subs["owner"])
    assert (refused.status_code, code(refused)) == (403, refusal)
    assert events(superuser, org, "framework.copy_issued") == 0


def test_an_altered_document_is_left_out_and_audited(
    client: TestClient, superuser: Engine, mapped: tuple[str, str], store: LocalEvidenceStore
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    changed = upload(client, org, control, subs["owner"]).json()
    upload(client, org, control, subs["owner"], name="nota.txt", data=b"hola")
    stored_path(store, superuser, changed["id"]).write_bytes(PDF[:-1] + b"X")
    _, held = opened(package(client, org, framework, subs["owner"]))
    assert list(held.values()) == [b"hola"]
    assert events(superuser, org, "evidence.file_integrity_failed") == 1


def test_another_upload_of_the_same_document_takes_the_place_of_a_damaged_one(
    client: TestClient, superuser: Engine, mapped: tuple[str, str], store: LocalEvidenceStore
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    damaged = upload(client, org, control, subs["owner"], name="one.pdf").json()
    upload(client, org, control, subs["owner"], name="two.pdf")
    stored_path(store, superuser, damaged["id"]).write_bytes(b"X")
    _, held = opened(package(client, org, framework, subs["owner"]))
    assert held == {path(PDF, "two.pdf"): PDF}


def test_a_link_on_another_site_issues_nothing(
    client: TestClient, superuser: Engine, mapped: tuple[str, str], store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    refused = client.get(
        base(org, mapped[0]) + "/dossier/package",
        headers={**auth(subs["owner"]), "Sec-Fetch-Site": "cross-site"},
    )
    assert refused.status_code == 403
    assert events(superuser, org, "framework.copy_issued") == 0


def test_an_outage_or_no_key_is_an_answer_and_no_copy(
    client: TestClient,
    superuser: Engine,
    mapped: tuple[str, str],
    store: LocalEvidenceStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    upload(client, org, control, subs["owner"])

    def down(*_: Any, **__: Any) -> bytes:
        raise StoreUnavailableError("synthetic outage")

    monkeypatch.setattr(store, "read", down)
    refused = package(client, org, framework, subs["owner"])
    assert (refused.status_code, code(refused)) == (503, "evidence.storage_unavailable")
    configure_copies(CopyKeys())
    refused = package(client, org, framework, subs["owner"])
    assert (refused.status_code, code(refused)) == (503, "dossier.copies_unavailable")
    assert events(superuser, org, "framework.copy_issued") == 0


@pytest.mark.parametrize("change", [REMOVED, DEMOTED])
def test_whoever_loses_the_role_gets_no_further_document(
    client: TestClient,
    superuser: Engine,
    mapped: tuple[str, str],
    store: LocalEvidenceStore,
    monkeypatch: pytest.MonkeyPatch,
    change: TextClause,
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser, eva="admin")
    for data in (b"one", b"two"):
        upload(client, org, control, subs["owner"], data=data, name="nota.txt")
    real, reads = store.read, 0

    def then_changed(key: str, max_bytes: int, version: str | None = None) -> bytes:
        nonlocal reads
        reads += 1
        with superuser.begin() as conn:
            conn.execute(change, {"o": org, "s": subs["eva"]})
        return real(key, max_bytes, version)

    monkeypatch.setattr(store, "read", then_changed)
    with pytest.raises(RuntimeError):
        package(client, org, framework, subs["eva"])
    assert reads == 1
