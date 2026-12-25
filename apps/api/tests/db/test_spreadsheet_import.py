"""Bringing a spreadsheet into the self-assessment and the suppliers (spreadsheet-import spec), on
real PostgreSQL with RLS."""

import io
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from openpyxl import Workbook, load_workbook
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import _scoped, assessment, base
from .test_requirement_register import pack as pack
from .test_suppliers import PROFILE, add, day


def xlsx(*rows: list[object]) -> bytes:
    book = Workbook()
    assert book.active is not None
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def send(
    client: TestClient, url: str, sub: str, data: bytes, name: str = "datos.xlsx", **options: Any
) -> Response:
    return client.post(
        url,
        files={"file": (name, data, "application/octet-stream")},
        data={"options": json.dumps(options)},
        headers=auth(sub),
    )


def preview(
    client: TestClient, url: str, sub: str, data: bytes, name: str = "datos.xlsx", **options: Any
) -> dict[str, Any]:
    response = send(client, url + "/preview", sub, data, name, **options)
    assert response.status_code == 200, response.text
    return dict(response.json())


def states(seen: dict[str, Any]) -> dict[int, str]:
    return {r["row"]: r["state"] for r in seen["rows"]}


def codes(seen: dict[str, Any], row: int) -> list[tuple[str | None, str]]:
    found = next(r for r in seen["rows"] if r["row"] == row)
    return [(p["field"], p["code"]) for p in found["problems"]]


def register(client: TestClient, org: str, pack: str, sub: str) -> dict[str, Any]:
    got = client.get(base(org, pack) + "/register", headers=auth(sub)).json()
    return {i["code"]: i["assessment"] for i in got["items"]}


OWN_SHEET = xlsx(
    ["Autoevaluación ENS 2026"],
    [],
    ["MEDIDA", "Título", "Estado", "Observaciones", "Motivo", "Fecha"],
    ["Marco operacional"],
    ["[M.CAT]", "Medida sintética", "Parcialmente", "Falta el <b>MFA</b>", None, "01/02/2026"],
    ["m.dim Medida", None, "N/A", None, "No hay sistemas de ese tipo", None],
    ["m.none", None, None, None, None, None],
    ["m.zzz", None, "Sí", None, None, None],
)


# --- self-assessment -------------------------------------------------------------------------


def test_a_customers_own_sheet_is_understood_and_nothing_is_written_until_confirmed(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import"
    seen = preview(client, url, subs["owner"], OWN_SHEET)
    assert (seen["header_row"], seen["sheet"]) == (3, "Sheet")
    assert seen["columns"] == {
        "code": 0,
        "implementation": 2,
        "notes": 3,
        "justification": 4,
        "performed_on": 5,
    }
    assert states(seen) == {4: "skipped", 5: "new", 6: "new", 7: "skipped", 8: "error"}
    assert codes(seen, 8) == [("code", "measure_unknown")]
    assert {c["field"]: c["after"] for c in seen["rows"][1]["changes"]} == {
        "applicability": "Applies",
        "implementation": "Partially implemented",
        "regularly_reviewed": "No",
        "performed_on": "01/02/2026",
        "notes": "Falta el <b>MFA</b>",
    }
    assert not any(register(client, org, pack, subs["owner"]).values())
    assert events(superuser, org, "register.imported") == 0

    options = {"fingerprint": seen["fingerprint"], "rows": [5, 6]}
    done = send(client, url + "/apply", subs["owner"], OWN_SHEET, **options)
    assert (done.status_code, done.json()) == (200, {"added": 2, "changed": 0})
    got = register(client, org, pack, subs["owner"])
    assert got["m.cat"]["implementation"] == "partially_implemented"
    assert got["m.cat"]["performed_on"] == "2026-02-01"
    assert got["m.dim"]["applicability"] == "not_applicable"
    assert got["m.none"] is None
    assert events(superuser, org, "requirement.assessed") == 2
    assert events(superuser, org, "register.imported") == 1

    again = send(client, url + "/apply", subs["owner"], OWN_SHEET, **options)
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "import.changed")
    assert events(superuser, org, "requirement.assessed") == 2


def test_the_audit_event_carries_no_name_or_content_of_the_file(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import"
    seen = preview(client, url, subs["owner"], OWN_SHEET, "secreto.xlsx")
    options = {"fingerprint": seen["fingerprint"], "rows": [5]}
    done = send(client, url + "/apply", subs["owner"], OWN_SHEET, "secreto.xlsx", **options)
    assert done.status_code == 200
    with superuser.connect() as conn:
        [metadata] = conn.execute(
            text(
                "SELECT metadata FROM audit_events WHERE organization_id = :o"
                " AND action = 'register.imported'"
            ),
            {"o": org},
        ).scalars()
    assert set(metadata) == {"added", "changed", "sha256"}


def test_a_change_shows_before_and_after_and_empty_cells_erase_nothing(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    recorded = base(org, pack) + "/register/m.cat"
    client.post(recorded, json=assessment(), headers=auth(subs["owner"]))
    url = base(org, pack) + "/import"
    data = xlsx(["Código", "Implantación", "Notas"], ["m.cat", "No implantada", None])
    seen = preview(client, url, subs["owner"], data)
    [row] = seen["rows"]
    assert row["state"] == "change"
    assert row["changes"] == [
        {"field": "implementation", "before": "Implemented", "after": "Not implemented"}
    ]
    options = {"fingerprint": seen["fingerprint"], "rows": [2]}
    done = send(client, url + "/apply", subs["owner"], data, **options)
    assert done.json() == {"added": 0, "changed": 1}
    got = register(client, org, pack, subs["owner"])["m.cat"]
    assert got["implementation"] == "not_implemented"
    assert got["notes"] == "Revisado en el comité de seguridad."
    assert states(preview(client, url, subs["owner"], data)) == {2: "same"}


def test_a_change_made_by_someone_else_after_the_preview_stops_the_import(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import"
    seen = preview(client, url, subs["owner"], OWN_SHEET)
    recorded = base(org, pack) + "/register/m.cat"
    client.post(recorded, json=assessment(), headers=auth(subs["owner"]))
    options = {"fingerprint": seen["fingerprint"], "rows": [5, 6]}
    refused = send(client, url + "/apply", subs["owner"], OWN_SHEET, **options)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "import.changed")
    got = register(client, org, pack, subs["owner"])
    assert got["m.cat"]["implementation"] == "implemented" and got["m.dim"] is None


def test_a_row_with_an_error_cannot_be_confirmed(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import"
    seen = preview(client, url, subs["owner"], OWN_SHEET)
    for rows in ([5, 8], [7], [99]):
        options = {"fingerprint": seen["fingerprint"], "rows": rows}
        assert send(client, url + "/apply", subs["owner"], OWN_SHEET, **options).status_code == 409
    assert not any(register(client, org, pack, subs["owner"]).values())


def test_an_unknown_value_waits_for_a_person_to_say_what_it_means(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import"
    data = xlsx(["Código", "Estado"], ["m.cat", "Casi listo"], ["m.none", "Casi listo"])
    seen = preview(client, url, subs["owner"], data)
    unknown = {"field": "implementation", "value": "Casi listo", "count": 2}
    assert seen["unknown_values"] == [{**unknown, "meaning": None}]
    assert codes(seen, 2) == [("implementation", "unknown_value")]
    meaning = {"values": {"implementation": {"Casi listo": "partially_implemented"}}}
    seen = preview(client, url, subs["owner"], data, **meaning)
    assert seen["unknown_values"] == [{**unknown, "meaning": "partially_implemented"}]
    assert states(seen) == {2: "new", 3: "new"}
    seen = preview(client, url, subs["owner"], data, values={"implementation": {"Casi listo": ""}})
    assert states(seen) == {2: "skipped", 3: "skipped"}


def test_the_person_can_say_which_column_is_which(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import"
    data = xlsx(["Cosa", "Cómo va"], ["m.cat", "Sí"])
    seen = preview(client, url, subs["owner"], data)
    assert (seen["columns"], seen["rows"]) == ({}, [])
    assert [c["title"] for c in seen["file_columns"]] == ["Cosa", "Cómo va"]
    seen = preview(client, url, subs["owner"], data, columns={"code": 0, "implementation": 1})
    assert states(seen) == {2: "new"}


def test_repeated_rows_and_contradictions_are_errors(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import"
    head: list[object] = ["Código", "Applies", "Implantación", "Justificación"]
    data = xlsx(
        head,
        ["m.cat", "Sí", "Sí", None],
        ["M.CAT", "Sí", "No", None],
        ["m.dim", "Sí", "No aplica", None],
        ["m.none", "No", None, None],
    )
    seen = preview(client, url, subs["owner"], data)
    assert states(seen) == {2: "error", 3: "error", 4: "error", 5: "error"}
    assert codes(seen, 2) == [(None, "repeated")]
    assert codes(seen, 4) == [("implementation", "contradiction")]
    assert codes(seen, 5) == [("justification", "justification_required")]


def test_a_value_for_empty_cells_completes_rows_and_invents_none(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import"
    head: list[object] = ["Código", "Applies", "Justificación"]
    data = xlsx(head, ["m.cat", "Sí", "Obligatoria por el RD"], ["m.none", None, None])
    seen = preview(client, url, subs["owner"], data)
    assert codes(seen, 2) == [("implementation", "missing")]
    assert seen["missing_values"] == {"implementation": 1}
    defaults = {"implementation": "not_implemented"}
    seen = preview(client, url, subs["owner"], data, defaults=defaults)
    assert states(seen) == {2: "new", 3: "skipped"}
    bad = send(client, url + "/preview", subs["owner"], data, defaults={"implementation": "quizá"})
    assert (bad.status_code, bad.json()["detail"]["code"]) == (422, "import.default_invalid")


def test_a_contributor_imports_only_the_measures_they_own(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    with superuser.connect() as conn:
        ana = conn.execute(
            text("SELECT id FROM users WHERE cognito_sub = :s"), {"s": subs["ana"]}
        ).scalar_one()
    given = client.post(
        base(org, pack) + "/register/m.cat/assignment",
        json={"owner_user_id": str(ana)},
        headers=auth(subs["owner"]),
    )
    assert given.status_code == 201, given.text
    seen = preview(client, base(org, pack) + "/import", subs["ana"], OWN_SHEET)
    assert states(seen)[5] == "new"
    assert codes(seen, 6) == [(None, "not_owner")]


@pytest.mark.parametrize("lang", ["es", "en"])
def test_the_template_comes_back_unchanged(
    client: TestClient, superuser: Engine, pack: str, lang: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    body = assessment(notes='=HYPERLINK("http://x")\nsegunda línea')
    client.post(base(org, pack) + "/register/m.cat", json=body, headers=auth(subs["owner"]))
    url = base(org, pack) + "/import"
    got = client.get(f"{url}/template.xlsx?lang={lang}", headers=auth(subs["ana"]))
    assert got.status_code == 200
    book = load_workbook(io.BytesIO(got.content))
    page = book.worksheets[0]
    assert all(c.data_type != "f" for row in page.iter_rows() for c in row)
    assert page.max_row == 4  # the header and three measures
    seen = preview(client, url, subs["owner"], got.content, lang=lang)
    assert len(seen["columns"]) == len(seen["fields"])
    assert states(seen) == {2: "same", 3: "skipped", 4: "skipped"}
    page["D4"] = "Implementada" if lang == "es" else "Done"
    out = io.BytesIO()
    book.save(out)
    seen = preview(client, url, subs["owner"], out.getvalue(), lang=lang)
    assert states(seen) == {2: "same", 3: "skipped", 4: "new"}


def test_atestas_own_csv_can_be_brought_back(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    client.post(
        base(org, pack) + "/register/m.cat",
        json=assessment(justification="-sí"),
        headers=auth(subs["owner"]),
    )
    got = client.get(base(org, pack) + "/applicability.csv", headers=auth(subs["owner"]))
    url = base(org, pack) + "/import"
    seen = preview(client, url, subs["owner"], got.content, "a.csv")
    assert seen["counts"] == {"new": 0, "change": 0, "same": 1, "skipped": 2, "error": 0}


def test_requests_without_a_usable_file_are_refused(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/import/preview"
    who = auth(subs["owner"])
    assert client.post(url, json={}, headers=who).json()["detail"]["code"] == "import.file_missing"
    no_file = client.post(url, files={"other": ("a", b"x")}, headers=who)
    assert no_file.json()["detail"]["code"] == "import.file_missing"
    big = client.post(url, content=b"", headers={**who, "content-length": "99999999"})
    assert big.status_code == 413
    for options in ({"columns": "x"}, {"header_row": "x"}):
        bad = send(client, url, subs["owner"], OWN_SHEET, **options)
        assert bad.json()["detail"]["code"] == "import.options_invalid"
    lost = send(client, url, subs["owner"], OWN_SHEET, sheet="Otra")
    assert lost.json()["detail"]["code"] == "import.sheet_not_found"
    lost = send(client, url, subs["owner"], OWN_SHEET, header_row=2)
    assert lost.json()["detail"]["code"] == "import.header_not_found"


# --- suppliers -------------------------------------------------------------------------------

HEAD: list[object] = ["Proveedor", "Servicio", "Criticidad", "Nube", "Datos personales"]


def test_suppliers_are_matched_by_name_and_facts_are_asked_not_assumed(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    known = add(client, org, subs["ana"])
    url = f"/api/v1/orgs/{org}/suppliers/import"
    data = xlsx(
        HEAD,
        ["NUBE  ejemplo", "Correo y archivos", "Alta", "Sí", "Sí"],
        ["Gestoría Pérez", "Nóminas", "Media", "No", "x"],
    )
    seen = preview(client, url, subs["ana"], data)
    assert states(seen) == {2: "change", 3: "error"}
    assert seen["rows"][0]["title"] == "Nube Ejemplo"
    assert seen["rows"][0]["changes"] == [
        {"field": "criticality", "before": "Critical", "after": "Important"}
    ]
    assert codes(seen, 3) == [("review_months", "missing")]
    defaults = {"defaults": {"review_months": "Anual"}}
    seen = preview(client, url, subs["ana"], data, **defaults)
    assert states(seen) == {2: "change", 3: "new"}
    options = {**defaults, "fingerprint": seen["fingerprint"], "rows": [3]}
    done = send(client, url + "/apply", subs["ana"], data, **options)
    assert done.json() == {"added": 1, "changed": 0}, done.text
    listed = client.get(f"/api/v1/orgs/{org}/suppliers", headers=auth(subs["ana"])).json()
    assert [(s["name"], s["criticality"]) for s in listed] == [
        ("Gestoría Pérez", "important"),
        ("Nube Ejemplo", "critical"),  # its change was not ticked
    ]
    assert listed[0]["review_months"] == 12 and listed[0]["personal_data"] is True
    assert events(superuser, org, "supplier.created") == 2
    assert events(superuser, org, "suppliers.imported") == 1

    seen = preview(client, url, subs["ana"], data)
    options = {"fingerprint": seen["fingerprint"], "rows": [2]}
    done = send(client, url + "/apply", subs["ana"], data, **options)
    assert done.json() == {"added": 0, "changed": 1}
    page = client.get(f"/api/v1/orgs/{org}/suppliers/{known['id']}", headers=auth(subs["ana"]))
    assert [v["criticality"] for v in page.json()["versions"]] == ["important", "critical"]


def test_two_suppliers_of_one_name_are_never_merged(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    add(client, org, subs["owner"])
    add(client, org, subs["owner"])
    url = f"/api/v1/orgs/{org}/suppliers/import"
    data = xlsx(HEAD, [PROFILE["name"], "Correo", "Baja", "Sí", "Sí"])
    assert codes(preview(client, url, subs["owner"], data), 2) == [("name", "supplier_ambiguous")]


def test_supplier_values_out_of_bounds_are_explained(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    url = f"/api/v1/orgs/{org}/suppliers/import"
    head = [*HEAD, "Periodicidad", "Fecha de baja"]
    data = xlsx(
        head,
        ["Uno", "x" * 501, "Baja", "Sí", "Sí", 40, day(3)],
        ["Dos", "Copias", "Baja", "Sí", "Sí", "Semestral", day(-3)],
    )
    seen = preview(client, url, subs["owner"], data, lang="en")
    assert codes(seen, 2) == [
        ("service", "too_long"),
        ("review_months", "number"),
        ("ended_on", "future"),
    ]
    assert seen["rows"][0]["problems"][1]["message"].startswith("“Months between reviews” must be")
    assert states(seen)[3] == "new"


def test_a_row_tells_everything_it_lacks_at_once(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    url = f"/api/v1/orgs/{org}/suppliers/import"
    data = xlsx(["Proveedor", "Servicio", "Criticidad"], ["Gestoría", "Nóminas", "Tier 2"])
    seen = preview(client, url, subs["owner"], data)
    assert codes(seen, 2) == [
        ("criticality", "unknown_value"),
        ("cloud", "missing"),
        ("personal_data", "missing"),
        ("review_months", "missing"),
    ]
    assert seen["missing_values"] == {"cloud": 1, "personal_data": 1, "review_months": 1}


def test_the_supplier_template_comes_back_unchanged(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    add(client, org, subs["owner"], ended_on=day(-1), subcontractors="=a, b")
    url = f"/api/v1/orgs/{org}/suppliers/import"
    got = client.get(f"{url}/template.xlsx", headers=auth(subs["owner"]))
    seen = preview(client, url, subs["owner"], got.content)
    assert states(seen) == {2: "same"}


def test_an_import_never_sees_or_touches_another_organization(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    add(client, other, other_subs["owner"])
    url = f"/api/v1/orgs/{org}/suppliers/import"
    data = xlsx([*HEAD, "Frecuencia"], [PROFILE["name"], "Correo", "Baja", "Sí", "Sí", 12])
    assert states(preview(client, url, subs["owner"], data)) == {2: "new"}
    foreign = f"/api/v1/orgs/{other}/suppliers/import/preview"
    assert send(client, foreign, subs["owner"], data).status_code == 404
