"""Maturity levels and the yearly incident file (status-report-exchange spec), on real PostgreSQL
with RLS."""

import csv
import io
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from .conftest import auth
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import _scoped, assessment, base
from .test_requirement_register import pack as pack

REF = {"guide": "Guide", "edition": "2026-01", "section": "1", "page": 1}
SCALE = {
    "category_axis": "categoría",
    "levels": [
        {"key": "L0", "points": 0, "es": "Inexistente", "en": "Nonexistent"},
        {"key": "L2", "points": 50, "es": "Repetible", "en": "Repeatable"},
        {"key": "L3", "points": 80, "es": "Definido", "en": "Defined"},
    ],
    "required_by_category": {"BÁSICA": "L2", "MEDIA": "L3", "ALTA": "L3"},
    "compliance_target": 95,
    "refs": [REF],
    "reviewed_by": None,
    "reviewed_on": None,
}
EXCHANGE = {
    "platform": "Platform",
    "classification_guide": "Guide 2",
    "classes": ["Código dañino", "Otros"],
    "impacts": ["I0 – Irrelevante", "I4 - Muy Alto"],
    "refused_names": ["SATINET"],
    "refs": [REF],
    "reviewed_by": None,
    "reviewed_on": None,
}
YEAR = datetime.now(UTC).year


@pytest.fixture
def reporting(superuser: Engine, pack: str) -> Iterator[str]:
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
            {
                "k": pack,
                "a": json.dumps({"maturity_scale": SCALE, "incident_exchange": EXCHANGE}),
            },
        )
    yield pack


def _assess(client: TestClient, url: str, code: str, sub: str, **changes: Any) -> Any:
    body = assessment(**changes)
    return client.post(f"{url}/register/{code}", json=body, headers=auth(sub))


# --- maturity --------------------------------------------------------------------------------


def test_indices_follow_the_levels_people_record(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = _scoped(client, superuser, reporting)
    url, owner = base(org, reporting), subs["owner"]
    register = client.get(url + "/register", headers=auth(owner)).json()
    assert [level["key"] for level in register["maturity_scale"]["levels"]] == ["L0", "L2", "L3"]
    empty = client.get(url + "/maturity", headers=auth(owner)).json()
    assert empty["maturity"] == {"value": None, "rated": 0, "total": 2, "target": 80}
    assert (empty["category"], empty["undecided"]) == ("MEDIA", 1)  # m.none has no proposal

    assert _assess(client, url, "m.cat", owner, maturity="L2").status_code == 201
    # The scope does not require m.none, so it counts for maturity alone.
    assert _assess(client, url, "m.none", owner, maturity="L3").status_code == 201
    report = client.get(url + "/maturity", headers=auth(owner)).json()
    assert report["maturity"] == {"value": 65.0, "rated": 2, "total": 3, "target": 80}
    assert report["compliance"] == {"value": 62.5, "rated": 1, "total": 2, "target": 95}
    rows = {r["code"]: r for r in report["rows"]}
    assert (rows["m.cat"]["points"], rows["m.cat"]["adjusted"]) == (50, 62.5)
    assert (rows["m.dim"]["level"], rows["m.dim"]["applies"]) == (None, True)
    assert rows["m.none"]["required"] is False


def test_a_level_must_be_in_the_scale_of_a_measure_that_applies(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = _scoped(client, superuser, reporting)
    url, owner = base(org, reporting), subs["owner"]
    for wrong in (
        {"maturity": "L9"},
        {"maturity": "L2", "applicability": "not_applicable", "justification": "No."},
    ):
        response = _assess(client, url, "m.cat", owner, **wrong)
        assert response.status_code == 422, wrong
        assert response.json()["detail"]["code"] == "compliance.maturity_invalid"


def test_a_framework_without_a_scale_has_no_maturity(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url, owner = base(org, pack), subs["owner"]
    missing = client.get(url + "/maturity", headers=auth(owner))
    assert (missing.status_code, missing.json()["detail"]["code"]) == (
        404,
        "compliance.maturity_unavailable",
    )
    assert _assess(client, url, "m.cat", owner, maturity="L2").status_code == 422
    assert client.get(url + "/register", headers=auth(owner)).json()["maturity_scale"] is None


def test_without_a_category_there_are_levels_but_no_index(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = org_with(client, superuser)
    url, owner = base(org, reporting), subs["owner"]
    assert _assess(client, url, "m.none", owner, maturity="L2").status_code == 201
    report = client.get(url + "/maturity", headers=auth(owner)).json()
    assert (report["category"], report["maturity"], report["compliance"]) == (None, None, None)
    assert next(r for r in report["rows"] if r["code"] == "m.none")["points"] == 50


def test_the_maturity_csv_is_written_for_its_reader(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = _scoped(client, superuser, reporting)
    url, owner = base(org, reporting), subs["owner"]
    _assess(client, url, "m.cat", owner, maturity="L2")
    report = client.get(url + "/maturity.csv", headers=auth(owner))
    assert report.status_code == 200, report.text
    rows = list(csv.reader(io.StringIO(report.text.removeprefix("\ufeff"))))
    assert ["# Compliance index", "62.5", "1 of 2 measures with a level"] in rows
    assert ["m.cat", "Medida sintética", "Yes", "Yes", "L2", "50", "62.5"] in rows
    assert "Maturity level" in report.text
    assert events(superuser, org, "framework.maturity_exported") == 1
    assert "has not validated" not in report.text
    with superuser.begin() as conn:
        draft = text("UPDATE frameworks SET status = 'draft' WHERE key = :k")
        conn.execute(draft, {"k": reporting})
    draft_file = client.get(url + "/maturity.csv", headers=auth(owner))
    assert "# Grulla has not validated this framework yet" in draft_file.text


# --- incident file ---------------------------------------------------------------------------


def _incident(client: TestClient, org: str, sub: str, title: str = "Correo caído") -> str:
    body = {
        "title": title,
        "aware_at": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
        "significant": False,
        "personal_data": False,
    }
    response = client.post(f"/api/v1/orgs/{org}/incidents", json=body, headers=auth(sub))
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _rate(
    client: TestClient, org: str, incident: str, sub: str, framework: str, **changes: str
) -> Any:
    body = {
        "framework_key": framework,
        "incident_class": "Código dañino",
        "impact": "I4 - Muy Alto",
        **changes,
    }
    url = f"/api/v1/orgs/{org}/incidents/{incident}/ratings"
    return client.post(url, json=body, headers=auth(sub))


def _this_year(client: TestClient, org: str, sub: str, framework: str) -> Any:
    listed = client.get(f"/api/v1/orgs/{org}/incidents/exchanges", headers=auth(sub)).json()
    return next(e for e in listed if e["framework_key"] == framework)["years"]


def test_the_year_is_exported_once_every_incident_is_rated(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    owner, ana = subs["owner"], subs["ana"]
    first, second = _incident(client, org, owner, "SECRETO"), _incident(client, org, owner)
    url = f"{base(org, reporting)}/incidents.xml?year={YEAR}"
    refused = client.get(url, headers=auth(owner))
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        409,
        "compliance.incidents_unrated",
    )
    assert _rate(client, org, first, ana, reporting, impact="I0 – Irrelevante").status_code == 201
    corrected = _rate(client, org, first, ana, reporting).json()
    assert [u["rating"]["impact"] for u in corrected["updates"]] == [
        "I0 – Irrelevante",
        "I4 - Muy Alto",
    ]
    closed = client.post(
        f"/api/v1/orgs/{org}/incidents/{second}/updates",
        json={"kind": "closed"},
        headers=auth(owner),
    )
    assert closed.status_code == 201
    assert _this_year(client, org, owner, reporting) == [{"year": YEAR, "incidents": 2, "rated": 1}]
    # The report is filed after the year ends, so a closed incident still takes its rating.
    after = _rate(client, org, second, ana, reporting, incident_class="Otros").json()
    assert after["closed_at"] == closed.json()["closed_at"]

    response = client.get(url, headers=auth(owner))
    assert response.status_code == 200, response.text
    assert "SECRETO" not in response.text
    tickets = ElementTree.fromstring(response.content).findall("TICKET")  # noqa: S314 - our own output
    found = {
        (t.findtext("cyber_incident_classification"), t.findtext("impact"), t.findtext("status"))
        for t in tickets
    }
    assert found == {
        ("Código dañino", "I4 - Muy Alto", "abierto"),
        ("Otros", "I4 - Muy Alto", "resuelto"),
    }
    assert events(superuser, org, "incident.rated") == 3
    assert events(superuser, org, "incidents.exported") == 1


def test_a_year_without_incidents_gives_an_empty_file(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = org_with(client, superuser)
    url = f"{base(org, reporting)}/incidents.xml?year={YEAR - 1}"
    response = client.get(url, headers=auth(subs["owner"]))
    assert response.status_code == 200
    assert "TICKET" not in response.text


def test_ratings_use_the_packs_words_and_need_a_contributor(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    incident = _incident(client, org, owner)
    for wrong in ({"incident_class": "Virus"}, {"impact": "I4 – Muy Alto"}):
        response = _rate(client, org, incident, owner, reporting, **wrong)
        assert (response.status_code, response.json()["detail"]["code"]) == (
            422,
            "compliance.rating_invalid",
        )
    assert _rate(client, org, incident, owner, "missing").status_code == 404
    auditor = _add(superuser, client, org, "auditor", _future())
    assert _rate(client, org, incident, auditor, reporting).status_code == 403
    other, other_subs = org_with(client, superuser)
    assert _rate(client, other, incident, other_subs["owner"], reporting).status_code == 404
    assert _this_year(client, other, other_subs["owner"], reporting) == []


def test_a_name_the_guide_refuses_is_not_exported(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = org_with(client, superuser)
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE organizations SET name = 'Prueba SatInet' WHERE id = :i"), {"i": org}
        )
    url = f"{base(org, reporting)}/incidents.xml?year={YEAR}"
    response = client.get(url, headers=auth(subs["owner"]))
    assert (response.status_code, response.json()["detail"]["code"]) == (
        422,
        "compliance.exchange_name_refused",
    )


def test_the_database_refuses_a_partial_rating(
    client: TestClient, superuser: Engine, reporting: str
) -> None:
    org, subs = org_with(client, superuser)
    incident = _incident(client, org, subs["owner"])
    for kind, impact in (("rated", None), ("note", "I4 - Muy Alto")):
        with pytest.raises(IntegrityError, match="rating_for_rated"), superuser.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO incident_updates (id, organization_id, incident_id, kind,"
                    " framework_key, impact, recorded_by) VALUES (:u, :o, :i, :k,"
                    " CASE WHEN :k = 'rated' THEN 'f' END, CAST(:m AS text), :u)"
                ),
                {"u": uuid.uuid4(), "o": org, "i": incident, "k": kind, "m": impact},
            )
