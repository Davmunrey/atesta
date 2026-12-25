"""Document readings (document-reading spec) over HTTP, on real PostgreSQL with RLS."""

from typing import Any

import pytest
from atesta_api.modules.compliance import document_readings
from document_samples import docx, pdf, samples
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import events, org_with
from .test_rbac import _add, _future
from .test_suppliers import add

SAMPLES = {s["id"]: s for s in samples("tuning")}


def send(
    client: TestClient, org: str, sub: str, name: str = "cert-es-plain", **data: str
) -> Response:
    file = (f"{name}.pdf", pdf(SAMPLES[name]), "application/pdf")
    return client.post(
        f"/api/v1/orgs/{org}/document-readings", files={"file": file}, data=data, headers=auth(sub)
    )


def body(response: Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_a_certificate_is_read_and_matched_to_its_supplier(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    with superuser.begin() as db:
        db.execute(
            text(
                "INSERT INTO controls (key, title_es, title_en, description_es, description_en)"
                " VALUES ('ctl.supplier_cloud_review', 'P', 'S', 'P', 'S') ON CONFLICT DO NOTHING"
            )
        )
    supplier = add(client, org, owner, name="Nube Clara Hosting")
    add(client, org, owner, name="Datos Ribera")
    seen = body(send(client, org, owner))
    assert seen["kind"] == "certificate"
    assert seen["supplier"] == {"id": supplier["id"], "name": "Nube Clara Hosting"}
    assert seen["fields"]["expires_on"]["value"] == {
        "value": "2027-03-13",
        "page": 1,
        "quote": "Fecha de expiración: 13/03/2027",
        "basis": "stated",
    }
    assert seen["fields"]["version"] == {"value": None, "options": []}
    assert seen["control"]["key"] == "ctl.supplier_cloud_review"
    assert len(seen["sha256"]) == 64 and seen["pages"] == 1


def test_reading_records_nothing_but_the_fact(
    client: TestClient, superuser: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    supplier = add(client, org, owner, name="Nube Clara Hosting")
    body(send(client, org, owner))
    after = client.get(f"/api/v1/orgs/{org}/suppliers/{supplier['id']}", headers=auth(owner))
    assert after.json()["documents"] == []
    assert events(superuser, org, "document.read") == 1
    with superuser.connect() as db:
        query = "SELECT metadata FROM audit_events WHERE organization_id = :o AND action = :a"
        metadata = db.scalar(text(query), {"o": org, "a": "document.read"})
    assert set(metadata) == {"kind", "size_bytes"}  # never a name, a title or a quote
    assert "27001" not in caplog.text


def test_the_supplier_of_another_organization_is_never_named(
    client: TestClient, superuser: Engine
) -> None:
    other, others = org_with(client, superuser)
    add(client, other, others["owner"], name="Nube Clara Hosting")
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    assert body(send(client, org, owner))["supplier"] is None
    assert send(client, org, others["owner"]).status_code == 404


def test_two_suppliers_that_fit_are_left_for_the_person(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    add(client, org, owner, name="Nube Clara")
    add(client, org, owner, name="Nube")
    assert body(send(client, org, owner))["supplier"] is None
    whole = add(client, org, owner, name="Nube Clara Hosting")  # the whole name leaves no doubt
    assert body(send(client, org, owner))["supplier"]["id"] == whole["id"]


def test_each_company_a_contract_may_mean_is_matched_and_none_is_preselected(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    norte = add(client, org, owner, name="Papeles Norte")
    words = "# Contrato de servicios\nEntre Papeles Norte, S.L. y Acme Sur, S.L. se acuerda esto."
    data = docx({"id": "x", "layout": "docx", "pages": [words]})
    path = f"/api/v1/orgs/{org}/document-readings"
    seen = body(client.post(path, headers=auth(owner), files={"file": ("x.docx", data)}))
    assert seen["supplier"] is None
    assert {k: v["id"] for k, v in seen["party_suppliers"].items()} == {
        "Papeles Norte, S.L.": norte["id"]
    }


def test_members_read_and_auditors_do_not(client: TestClient, superuser: Engine) -> None:
    org, _ = org_with(client, superuser)
    ana = _add(superuser, client, org, "member", None)
    auditor = _add(superuser, client, org, "auditor", _future())
    assert send(client, org, ana).status_code == 200
    assert send(client, org, auditor).status_code == 403


def test_a_person_can_say_what_it_is(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    assert body(send(client, org, owner, "other-minutes"))["kind"] is None
    assert body(send(client, org, owner, "other-minutes", kind="contract"))["kind"] == "contract"
    refused = send(client, org, owner, kind="invoice")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "documents.missing")


def test_a_policy_proposes_what_its_approval_needs(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    seen = body(send(client, org, owner, "policy-es-table"))
    got = {k: v["value"]["value"] for k, v in seen["fields"].items() if v["value"]}
    assert got == {
        "title": "Política de Seguridad de la Información",
        "version": "3.1",
        "approver": "Comité de Seguridad de la Información",
        "approved_on": "2025-09-18",
    }


def test_requests_that_carry_no_file(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    path = f"/api/v1/orgs/{org}/document-readings"

    def code(**request: Any) -> tuple[int, str]:
        response = client.post(path, headers={**auth(owner), **request.pop("extra", {})}, **request)
        return response.status_code, response.json()["detail"]["code"]

    assert code(json={}) == (422, "documents.missing")
    assert code(data={"kind": "contract"}, files={"other": b"x"}) == (422, "documents.missing")
    big = {"content-length": str(11 * 1024 * 1024)}
    assert code(content=b"", extra=big) == (413, "documents.too_large")
    assert code(content=iter([b"x"])) == (411, "documents.length_required")


def test_an_ended_supplier_is_neither_proposed_nor_in_the_way(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    ended = add(client, org, owner, name="Nube Clara", ended_on="2026-01-01")
    assert ended["ended_on"]
    assert body(send(client, org, owner))["supplier"] is None
    active = add(client, org, owner, name="Nube Clara Hosting")
    assert body(send(client, org, owner))["supplier"]["id"] == active["id"]


def test_reading_holds_no_database_connection(
    client: TestClient, superuser: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    waiting: list[int] = []
    real = document_readings.read_document

    def look(*args: Any, **kwargs: Any) -> Any:
        query = text(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE state LIKE 'idle in transaction%' AND datname = current_database()"
        )
        with superuser.connect() as db:
            waiting.append(db.scalar(query) or 0)
        return real(*args, **kwargs)

    monkeypatch.setattr(document_readings, "read_document", look)
    body(send(client, org, subs["owner"]))
    assert waiting == [0]
