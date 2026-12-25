"""Official forms (official-forms spec), on real PostgreSQL with RLS."""

import io
import json
import uuid
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from atesta_api.modules.compliance.catalog_schema import OfficialForm
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from test_official_forms import RAW

from .conftest import auth
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base
from .test_suppliers import add, contract, day, post

LEI = "959800SYNTHETIC00001"[:18] + "42"
ENTITY = {
    "c0010": LEI,
    "c0020": "Entidad Sintética, S.A.",
    "c0030": "eba_GA:ES",
    "c0040": "eba_CT:x599",
    "c0050": "CNMV",
    "c0060": "2026-12-31",
}


@pytest.fixture
def form(superuser: Engine, overview_catalog: dict[str, str]) -> Iterator[str]:
    key = overview_catalog["active"]
    content = OfficialForm.model_validate(RAW).model_dump(mode="json")
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
            {"a": json.dumps({"form": content}), "k": key},
        )
    yield key


class Form:
    def __init__(self, client: TestClient, org: str, framework: str, sub: str) -> None:
        self.client, self.url, self.sub = client, base(org, framework) + "/form", sub

    def call(self, method: str, path: str, body: object = None) -> Response:
        return self.client.request(method, self.url + path, json=body, headers=auth(self.sub))

    def rows(self) -> dict[str, Any]:
        return dict(self.call("GET", "/rows").json())

    def add(self, table: str, **values: str) -> str:
        """Add a row and return its id."""
        response = self.call("POST", "/rows", {"table": table, "values": values})
        assert response.status_code == 201, response.text
        return str([r for r in response.json()["rows"] if r["table"] == table][-1]["id"])

    def save(self, row: str, version: int, **values: str) -> Response:
        return self.call("PUT", f"/rows/{row}", {"version": version, "values": values})

    def version(self, row: str) -> int:
        return int(next(r["version"] for r in self.rows()["rows"] if r["id"] == row))


def code(response: Response) -> object:
    return response.json()["detail"]["code"]


def test_a_code_typed_once_follows_everywhere(
    client: TestClient, superuser: Engine, form: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Form(client, org, form, subs["ana"])
    provider = ana.add("B_05.01", c0010=LEI, c0020="eba_qCO:qx2000", c0050="  Nube  ", c0110="self")
    agreement = ana.add("B_02.01", c0010="C-1")
    signed = ana.add("B_03.02", c0010=agreement, c0020=provider)

    def shown(row: str) -> dict[str, str]:
        return next(r["shown"] for r in ana.rows()["rows"] if r["id"] == row)

    assert shown(signed) == {"c0010": "C-1", "c0020": LEI, "c0030": "eba_qCO:qx2000"}
    assert shown(provider)["c0110"] == LEI
    changed = {"c0010": "ES.0001", "c0020": "eba_qCO:qx2002", "c0050": "Nube", "c0110": "self"}
    first = ana.version(provider)
    assert ana.save(provider, first, **changed).status_code == 200
    assert shown(signed)["c0020"] == "ES.0001"
    assert ana.save(provider, first, **changed).status_code == 200  # sent twice, saved once
    assert events(superuser, org, "form.row_updated") == 1

    in_use = ana.call("DELETE", f"/rows/{provider}")
    assert (in_use.status_code, code(in_use)) == (409, "compliance.form_row_in_use")
    assert ana.call("DELETE", f"/rows/{signed}").status_code == 200
    left = ana.call("DELETE", f"/rows/{provider}").json()
    assert [r["table"] for r in left["rows"]] == ["B_02.01"]
    assert ana.call("DELETE", f"/rows/{provider}").status_code == 404
    with superuser.connect() as conn:
        kept = conn.execute(
            text("SELECT count(*) FROM form_row_versions WHERE row_id = :r"), {"r": provider}
        ).scalar_one()
    assert kept == 3


def test_a_row_somebody_else_changed_is_not_overwritten(
    client: TestClient, superuser: Engine, form: str
) -> None:
    org, subs = org_with(client, superuser, ana="member", luis="member")
    ana, luis = (Form(client, org, form, subs[who]) for who in ("ana", "luis"))
    row = ana.add("B_02.01", c0010="C-1")
    opened = luis.version(row)
    assert ana.save(row, opened, c0010="C-2").status_code == 200
    stale = luis.save(row, opened, c0010="C-9")
    assert (stale.status_code, code(stale)) == (409, "compliance.form_row_changed")
    assert luis.save(row, luis.version(row), c0010="C-9").status_code == 200


def test_two_people_at_once_leave_one_row_each(
    client: TestClient, superuser: Engine, form: str
) -> None:
    org, subs = org_with(client, superuser, ana="member", luis="member")
    ana, luis = (Form(client, org, form, subs[who]) for who in ("ana", "luis"))
    add(client, org, subs["owner"])
    with ThreadPoolExecutor(4) as pool:
        brought = [pool.submit(who.call, "POST", "/bring-in") for who in (ana, luis) * 2]
    assert sorted(b.result().json()["suppliers"] for b in brought) == [0, 0, 0, 1]
    body = {"table": "B_01.01", "values": ENTITY}
    with ThreadPoolExecutor(4) as pool:
        added = [pool.submit(who.call, "POST", "/rows", body) for who in (ana, luis) * 2]
    assert sorted(a.result().status_code for a in added) == [201, 409, 409, 409]


@pytest.mark.parametrize(
    ("table", "values", "columns"),
    [
        ("B_01.01", {"c0060": "2026-02-30", "c0030": "ES"}, ["c0030", "c0060"]),
        ("B_02.01", {"c0050": "-1", "c9999": "x"}, ["c0050", "c9999"]),
        ("B_03.02", {"c0010": str(uuid.uuid4()), "c0020": "self"}, ["c0010", "c0020"]),
        ("B_03.02", {"c0030": "eba_qCO:qx2000"}, ["c0030"]),  # read from the provider
    ],
)
def test_text_that_is_not_of_the_column_is_refused(  # noqa: PLR0913, PLR0917 - parametrized
    client: TestClient,
    superuser: Engine,
    form: str,
    table: str,
    values: dict[str, str],
    columns: list[str],
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Form(client, org, form, subs["ana"])
    response = ana.call("POST", "/rows", {"table": table, "values": values})
    assert response.status_code == 422, response.text
    assert response.json()["detail"] == {"code": "compliance.form_values", "columns": columns}
    assert ana.rows()["rows"] == []


def test_suppliers_and_contracts_are_brought_in_once(
    client: TestClient, superuser: Engine, form: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Form(client, org, form, subs["ana"])
    ana.add("B_01.01", **ENTITY)
    entity = ana.add("B_01.02", c0010=LEI)
    supplier = add(client, org, subs["ana"], name="Nube Ejemplo")
    add(client, org, subs["ana"], name="Terminado", ended_on=day(-1))
    post(client, org, subs["ana"], f"{supplier['id']}/documents", contract(expires_on=day(90)))
    old = contract(starts_on=day(-90), expires_on=day(-1))
    post(client, org, subs["ana"], f"{supplier['id']}/documents", old)

    first = ana.call("POST", "/bring-in")
    assert first.status_code == 200, first.text
    assert (first.json()["suppliers"], first.json()["contracts"]) == (1, 1)
    rows = {r["table"]: r for r in first.json()["rows"]}
    provider, agreement = rows["B_05.01"], rows["B_02.01"]
    assert provider["values"] == {"c0050": "Nube Ejemplo", "c0060": "Nube Ejemplo"}
    assert (provider["origin"], agreement["origin"]) == ("supplier", "contract")
    assert provider["origin_name"] == "Nube Ejemplo"
    assert agreement["origin_name"] == "Contrato marco (Nube Ejemplo)"
    assert agreement["values"] == {}  # the reference number is not in the supplier register
    assert rows["B_02.02"]["values"] == {
        "c0010": agreement["id"],
        "c0020": entity,
        "c0030": provider["id"],
        "c0070": day(-30),
        "c0080": day(90),
    }
    assert rows["B_05.02"]["values"]["c0050"] == "1"
    again = ana.call("POST", "/bring-in").json()
    assert (again["suppliers"], again["contracts"]) == (0, 0)
    assert len(again["rows"]) == len(first.json()["rows"]) == 9
    assert events(superuser, org, "form.brought_in") == 1


def test_the_file_is_refused_until_nothing_blocks_it(
    client: TestClient, superuser: Engine, form: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Form(client, org, form, subs["ana"])
    body = {"reference_date": "2025-12-31", "level": "individual"}
    ana.add("B_01.01", **{**ENTITY, "c0010": "not a LEI"})
    ana.add("B_01.02", c0010=LEI)
    refused = ana.call("POST", "/package", body)
    assert (refused.status_code, code(refused)) == (409, "compliance.form_blocked")
    second = ana.call("POST", "/rows", {"table": "B_01.01", "values": ENTITY})
    assert (second.status_code, code(second)) == (409, "compliance.form_single_row")

    row = next(r["id"] for r in ana.rows()["rows"] if r["table"] == "B_01.01")
    ana.save(row, ana.version(row), **ENTITY)
    findings = ana.rows()["findings"]
    assert findings and not any(f["blocking"] for f in findings)
    assert ana.call("POST", "/package", {**body, "reference_date": day(1)}).status_code == 422
    done = ana.call("POST", "/package", body)
    assert done.status_code == 200, done.text
    assert (
        f'filename="{LEI}.IND_ES_DORA010100_DORA_2025-12-31_'
        in (done.headers["content-disposition"])
    )
    with zipfile.ZipFile(io.BytesIO(done.content)) as archive:
        names = [n.split("/", 1)[1] for n in archive.namelist()]
    assert len([n for n in names if n.startswith("reports/b_")]) == 15
    with superuser.connect() as conn:
        told = conn.execute(
            text(
                "SELECT metadata FROM audit_events"
                " WHERE organization_id = :o AND action = 'form.exported'"
            ),
            {"o": org},
        ).scalar_one()
    assert told == {"reference_date": "2025-12-31", "level": "individual"}


def test_only_contributors_write_and_another_organization_sees_nothing(
    client: TestClient, superuser: Engine, form: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Form(client, org, form, subs["ana"])
    row = ana.add("B_02.01", c0010="C-1")
    raul = Form(client, org, form, _add(superuser, client, org, "auditor", _future()))
    assert len(raul.rows()["rows"]) == 1
    assert raul.call("GET", "").json()["tables"][0]["code"] == "B_01.01"
    for method, path, body in (
        ("POST", "/rows", {"table": "B_02.01", "values": {}}),
        ("PUT", f"/rows/{row}", {"version": 1, "values": {}}),
        ("DELETE", f"/rows/{row}", None),
        ("POST", "/bring-in", None),
        ("POST", "/package", {"reference_date": "2025-12-31", "level": "individual"}),
    ):
        assert raul.call(method, path, body).status_code == 403, path
    other, others = org_with(client, superuser, eva="member")
    eva = Form(client, other, form, others["eva"])
    assert eva.rows()["rows"] == []
    assert eva.call("DELETE", f"/rows/{row}").status_code == 404
    assert Form(client, org, form, others["eva"]).call("GET", "/rows").status_code == 404


def test_the_framework_says_it_has_a_form(client: TestClient, superuser: Engine, form: str) -> None:
    org, subs = org_with(client, superuser)
    detail = client.get(base(org, form), headers=auth(subs["owner"])).json()
    assert detail["form"] == {"title_es": RAW["title_es"], "title_en": RAW["title_en"]}


def test_a_framework_without_a_form_says_so(
    client: TestClient, superuser: Engine, overview_catalog: dict[str, str]
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    response = Form(client, org, overview_catalog["active"], subs["ana"]).call("GET", "")
    assert (response.status_code, code(response)) == (404, "compliance.form_not_found")
