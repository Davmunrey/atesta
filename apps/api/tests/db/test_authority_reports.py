"""Reports for an authority (incident-reports spec), on real PostgreSQL with RLS."""

import io
import json
import uuid
import zipfile
from collections.abc import Iterator
from html import escape
from typing import Any

import pytest
from atesta_api.modules.compliance.catalog_schema import ReportSet
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from test_authority_reports import RAW

from .conftest import auth
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base

DEFINITION = ReportSet.model_validate(RAW)
MAJOR, THREAT = DEFINITION.reports


@pytest.fixture
def pack(superuser: Engine, overview_catalog: dict[str, str]) -> Iterator[str]:
    key = overview_catalog["active"]
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
            {"a": json.dumps({"reports": DEFINITION.model_dump(mode="json")}), "k": key},
        )
    yield key


def template(report: Any) -> bytes:
    """A workbook with the sheets and codes of the authority's, and one answer already in it."""
    sheets: dict[str, list[tuple[str, str]]] = {}
    for field in report.fields:
        sheets.setdefault(field.sheet, []).append((field.column, field.code))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        names = "".join(
            f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
            for i, name in enumerate(sheets, 1)
        )
        archive.writestr("xl/workbook.xml", f"<workbook><sheets>{names}</sheets></workbook>")
        links = "".join(
            f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(sheets) + 1)
        )
        archive.writestr("xl/_rels/workbook.xml.rels", f"<Relationships>{links}</Relationships>")
        for i, columns in enumerate(sheets.values(), 1):
            heads = "".join(f'<c r="{c}2" t="str"><v>{code}</v></c>' for c, code in columns)
            held = "".join(f'<c r="{c}4" t="str"><v>before</v></c>' for c, _ in columns)
            archive.writestr(
                f"xl/worksheets/sheet{i}.xml",
                f'<worksheet><sheetData><row r="2">{heads}</row><row r="4">{held}</row>'
                "</sheetData></worksheet>",
            )
    return out.getvalue()


class Desk:
    """One person at the reports of one framework."""

    def __init__(self, client: TestClient, org: str, framework: str, sub: str) -> None:
        self.client, self.org, self.sub = client, org, sub
        self.url = base(org, framework) + "/reports"

    def call(self, method: str, path: str, body: object = None) -> Response:
        return self.client.request(method, self.url + path, json=body, headers=auth(self.sub))

    def listed(self) -> dict[str, Any]:
        url = f"/api/v1/orgs/{self.org}/authority-reports"
        return dict(self.client.get(url, headers=auth(self.sub)).json())

    def incident(self, **extra: object) -> str:
        body = {
            "title": "Caída del portal",
            "aware_at": "2026-11-02T08:30:00+01:00",
            "significant": True,
            "personal_data": False,
            "classified_at": "2026-11-02T10:00:00+01:00",
        } | extra
        found = self.client.post(
            f"/api/v1/orgs/{self.org}/incidents", json=body, headers=auth(self.sub)
        )
        assert found.status_code == 201, found.text
        return str(found.json()["id"])

    def start(self, report: str, incident: str | None = None) -> dict[str, Any]:
        found = self.call("POST", "/records", {"report": report, "incident_id": incident})
        assert found.status_code == 201, found.text
        return dict(found.json())

    def save(self, held: dict[str, Any], **answers: object) -> Response:
        body = {
            "version": held["version"],
            "answers": held["answers"] | {k.replace("_", "."): v for k, v in answers.items()},
        }
        return self.call("PUT", f"/records/{held['id']}", body)

    def fill(self, report_id: str, content: bytes) -> Response:
        return self.client.post(
            f"{self.url}/records/{report_id}/workbook",
            content=content,
            headers=auth(self.sub) | {"content-type": "application/octet-stream"},
        )


def code(response: Response) -> tuple[int, object]:
    return response.status_code, response.json()["detail"]["code"]


def test_a_report_starts_from_the_incident_and_the_last_report(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Desk(client, org, pack, subs["ana"])
    first = ana.incident()
    started = ana.start(MAJOR.id, first)
    assert started["answers"] == {
        "1.1": "initial_notification",
        "2.1": f"INC-20261102-{first[:8]}",
        "2.2": "2026-11-02T07:30:00Z",
        "2.3": "2026-11-02T09:00:00Z",
    }
    assert started["incident_title"] == "Caída del portal"
    assert (started["stage"], started["version"]) == ("initial_notification", 1)
    # Only the initial notification's fields; an entity code is asked for until one is given.
    assert started["missing_fields"][:3] == ["1.2", "1.3a", "1.3b"]
    assert not [f for f in started["missing_fields"] if f.startswith(("3.", "4."))]

    saved = ana.save(
        started, **{"1_2": " Banco Sintético ", "1_7": "Ana", "2_4": "Uno\r\ndos", "2_10": "  "}
    ).json()
    assert saved["version"] == 2
    assert saved["answers"]["1.2"] == "Banco Sintético"
    assert saved["answers"]["2.4"] == "Uno\ndos"
    assert "2.10" not in saved["answers"]

    second = ana.start(MAJOR.id, ana.incident(classified_at=None))
    assert {k: second["answers"].get(k) for k in ("1.2", "1.7", "2.3", "2.4")} == {
        "1.2": "Banco Sintético",
        "1.7": "Ana",
        "2.3": None,
        "2.4": None,
    }
    assert code(ana.call("POST", "/records", {"report": MAJOR.id, "incident_id": first})) == (
        409,
        "compliance.report_exists",
    )
    threat = ana.start(THREAT.id)
    assert (threat["answers"], threat["stage"], threat["incident_id"]) == ({}, "notification", None)
    listed = ana.listed()
    assert [o["report"] for o in listed["offers"]] == [MAJOR.id, THREAT.id]
    assert [r["id"] for r in listed["records"]] == [threat["id"], second["id"], saved["id"]]
    assert events(superuser, org, "authority_report.started") == 3


def test_a_stage_asks_for_what_its_answers_make_mandatory(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Desk(client, org, pack, subs["ana"])
    held = ana.start(MAJOR.id, ana.incident())
    held = ana.save(held, **{"1_1": "intermediate_report", "3_23": ["process_failure"]}).json()
    assert {"3.2", "3.4"} <= set(held["missing_fields"])
    assert not {"3.24", "3.25", "3.35", "4.1"} & set(held["missing_fields"])
    held = ana.save(held, **{"3_23": ["cybersecurity_related"]}).json()
    assert {"3.25", "3.35"} <= set(held["missing_fields"])
    held = ana.save(held, **{"1_1": "major_incident_reclassified_as_non_major"}).json()
    assert held["missing_fields"] == ["2.10"]


def test_a_save_over_a_newer_version_is_refused(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member", luis="member")
    ana, luis = (Desk(client, org, pack, subs[n]) for n in ("ana", "luis"))
    held = ana.start(THREAT.id)
    assert ana.save(held, **{"13": "Campaña de phishing"}).status_code == 200
    assert code(luis.save(held, **{"13": "Otra cosa"})) == (409, "compliance.report_changed")
    now = luis.call("GET", f"/records/{held['id']}").json()
    assert now["answers"] == {"13": "Campaña de phishing"}
    assert luis.save(now).json()["version"] == 2  # no change, no version
    assert events(superuser, org, "authority_report.saved") == 1


def test_an_answer_of_another_type_is_refused(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Desk(client, org, pack, subs["ana"])
    held = ana.start(MAJOR.id, ana.incident())
    refused = ana.save(held, **{"2_2": "ayer", "2_5": ["nothing"], "9_9": "x", "3_4": "-1"})
    assert code(refused) == (422, "compliance.report_answers")
    assert refused.json()["detail"]["columns"] == ["2.2", "2.5", "9.9", "3.4"]
    wrong = {"report": MAJOR.id, "incident_id": None}
    assert code(ana.call("POST", "/records", wrong)) == (422, "compliance.report_incident")
    unknown = {"report": "other", "incident_id": None}
    assert code(ana.call("POST", "/records", unknown)) == (404, "compliance.report_not_found")


def test_the_workbook_comes_back_filled_in(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Desk(client, org, pack, subs["ana"])
    held = ana.start(MAJOR.id, ana.incident())
    held = ana.save(
        held, **{"1_4": ["payment_institution", "credit_institution"], "4_13": "2500", "2_9": "no"}
    ).json()
    filled = ana.fill(held["id"], template(MAJOR))
    assert filled.status_code == 200, filled.text
    with zipfile.ZipFile(io.BytesIO(filled.content)) as archive:
        sheets = [archive.read(n).decode() for n in archive.namelist() if "sheet" in n]
    whole = "".join(sheets)
    assert "before" not in whole
    assert ">Initial notification</t>" in whole
    assert whole.index(">Credit institution</t>") < whole.index(">Payment institution</t>")
    assert '<c r="M4"><v>2.5</v></c>' in whole
    assert events(superuser, org, "authority_report.filled") == 1

    for content in (b"no", template(THREAT)):
        assert code(ana.fill(held["id"], content)) == (422, "compliance.report_workbook")
    assert code(ana.fill(held["id"], b"0" * 2_000_001)) == (413, "compliance.report_workbook_size")
    with superuser.connect() as conn:
        kept = conn.execute(
            text(
                "SELECT string_agg(metadata::text, '') FROM audit_events WHERE organization_id=:o"
            ),
            {"o": org},
        ).scalar_one()
    assert "Sintético" not in kept
    assert "INC-" not in kept


def test_who_may_do_what(client: TestClient, superuser: Engine, pack: str) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = Desk(client, org, pack, subs["ana"])
    held = ana.start(THREAT.id)
    auditor = Desk(client, org, pack, _add(superuser, client, org, "auditor", _future()))
    assert auditor.call("GET", f"/records/{held['id']}").status_code == 200
    assert len(auditor.listed()["records"]) == 1
    assert auditor.call("POST", "/records", {"report": THREAT.id}).status_code == 403
    assert auditor.save(held, **{"13": "x"}).status_code == 403
    assert auditor.fill(held["id"], template(THREAT)).status_code == 403

    other_org, others = org_with(client, superuser, eva="member")
    eva = Desk(client, other_org, pack, others["eva"])
    assert code(eva.call("GET", f"/records/{held['id']}")) == (404, "compliance.report_not_found")
    assert eva.save(held, **{"13": "x"}).status_code == 404
    assert eva.fill(held["id"], template(THREAT)).status_code == 404
    assert eva.listed()["records"] == []
    foreign = {"report": MAJOR.id, "incident_id": ana.incident()}
    assert code(eva.call("POST", "/records", foreign)) == (404, "compliance.incident_not_found")
    assert Desk(client, org, pack, others["eva"]).call("GET", "").status_code == 404
    assert ana.call("GET", f"/records/{uuid.uuid4()}").status_code == 404
