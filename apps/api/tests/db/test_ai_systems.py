"""The register of AI systems (ai-systems spec, #878), on real PostgreSQL with RLS."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.due import due_items as notice_items
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with
from .test_notify_daily import in_org
from .test_risk_analysis import TODAY, Workspace
from .test_routines import _statements

CONTROL = "ctl.ai_governance"
SCREENING: dict[str, Any] = {
    "name": "Criba de currículos",
    "purpose": "Ordena las candidaturas",
    "roles": ["deployer"],
    "started_on": TODAY.isoformat(),
}


class Register:
    def __init__(self, client: TestClient, superuser: Engine) -> None:
        self.client, self.work = client, Workspace(client, superuser)
        self.org, self.subs = self.work.org, self.work.subs
        self.base = f"/api/v1/orgs/{self.org}"

    def send(self, method: str, path: str = "", who: str = "owner", **body: Any) -> Any:
        sub = self.work.auditor if who == "auditor" else self.subs[who]
        url = f"{self.base}/ai-systems{path}"
        return self.client.request(method, url, json=body, headers=auth(sub))

    def ok(self, method: str, path: str = "", **body: Any) -> Any:
        response = self.send(method, path, **body)
        assert response.status_code in (200, 201), response.text
        return response.json()

    def refused(self, method: str, path: str = "", **body: Any) -> tuple[int, str]:
        response = self.send(method, path, **body)
        return response.status_code, response.json()["detail"]["code"]

    def assess(self, system: Any, **body: Any) -> Any:
        return self.ok("POST", f"/{system['id']}/assessments", **assessment(system, **body))

    def change(self, system: Any, **body: Any) -> Any:
        kept = {k: system[k] for k in (*SCREENING, "supplier_id", "version_id", "owner")}
        return self.ok("PUT", f"/{system['id']}", **{**kept, **body})

    def dues(self) -> list[tuple[str, str | None]]:
        found = self.client.get(f"{self.base}/routines/due", headers=auth(self.subs["ana"])).json()
        return [(d["kind"], d["due_on"]) for d in found if d["kind"].startswith("ai_system")]


def assessment(system: Any, **body: Any) -> dict[str, Any]:
    return {
        "version_id": system["version_id"],
        "categories": ["art50_1", "annex3_4"],
        "effects": "Puede descartar a una persona por error",
        "outcome": "proceed",
        "reasoning": "Una persona decide siempre",
        "decided_on": TODAY.isoformat(),
        **body,
    }


@pytest.fixture
def register(client: TestClient, superuser: Engine) -> Register:
    return Register(client, superuser)


def test_every_change_is_kept_and_a_name_is_used_once(register: Register) -> None:
    made = register.ok("POST", **{**SCREENING, "name": " Criba  de currículos "})
    assert (made["name"], made["use"], made["state"]) == (
        "Criba de currículos",
        "in_use",
        "unassessed",
    )
    same = {**SCREENING, "name": "criba de curriculos"}
    assert register.refused("POST", **same) == (409, "compliance.ai_system_name_taken")

    after = register.change(made, purpose="Ordena y resume las candidaturas")
    assert [v["purpose"] for v in after["versions"]] == [
        "Ordena y resume las candidaturas",
        "Ordena las candidaturas",
    ]
    assert len(register.change(after)["versions"]) == 2  # nothing changed, nothing recorded
    stale = {**SCREENING, "version_id": made["version_id"]}
    assert register.refused("PUT", f"/{made['id']}", **stale) == (
        409,
        "compliance.ai_system_changed",
    )

    ended = register.change(after, ended_on=TODAY.isoformat())
    assert ended["use"] == "ended"
    register.ok("POST", **same)  # the name is free again
    assert sorted(s["use"] for s in register.ok("GET")) == ["ended", "in_use"]


def test_what_is_recorded_is_checked(register: Register) -> None:
    for wrong in (
        {"roles": ["owner"]},
        {"purpose": "  "},
        {"started_on": (TODAY + timedelta(days=2)).isoformat()},
        {"ended_on": (TODAY - timedelta(days=2)).isoformat()},
    ):
        assert register.send("POST", **{**SCREENING, **wrong}).status_code == 422
    assert register.refused("POST", **SCREENING, supplier_id=str(uuid.uuid4())) == (
        422,
        "compliance.ai_system_supplier_unknown",
    )
    made = register.ok("POST", **SCREENING)
    path = f"/{made['id']}/assessments"
    for wrong in (
        {"categories": ["art99"]},
        {"effects": ""},
        {"next_review_on": TODAY.isoformat()},
    ):
        assert register.send("POST", path, **assessment(made, **wrong)).status_code == 422


def test_an_assessment_is_about_the_version_that_was_read(
    register: Register, superuser: Engine
) -> None:
    made = register.ok("POST", **SCREENING)
    done = register.assess(made)
    assert (done["state"], done["categories"]) == ("proceed", ["annex3_4", "art50_1"])

    renamed = register.change(done, name="Criba {CV}", owner="Personas")
    assert renamed["state"] == "proceed"  # neither is what was assessed
    changed = register.change(renamed, purpose="Descarta candidaturas")
    assert changed["state"] == "changed"
    path = f"/{made['id']}/assessments"
    assert register.refused("POST", path, **assessment(made)) == (
        409,
        "compliance.ai_system_changed",
    )
    again = register.assess(changed, categories=[], outcome="stop")
    assert (again["state"], len(again["assessments"])) == ("stop", 2)

    first, second = sorted(_statements(superuser, register.org, CONTROL), key=len, reverse=True)
    assert "Criba de currículos" in first
    assert "Una persona decide siempre" in first
    assert "Criba {CV}" in second
    ended = register.change(again, ended_on=TODAY.isoformat())
    assert register.refused("POST", path, **assessment(ended)) == (
        409,
        "compliance.ai_system_ended",
    )


def test_the_supplier_is_one_of_the_register(register: Register) -> None:
    supplier = register.client.post(
        f"{register.base}/suppliers",
        json={
            "name": "Talento SA",
            "service": "Selección",
            "criticality": "low",
            "cloud": True,
            "personal_data": True,
            "review_months": 12,
        },
        headers=auth(register.subs["ana"]),
    )
    assert supplier.status_code == 201, supplier.text
    made = register.ok("POST", **SCREENING, supplier_id=supplier.json()["id"])
    assert made["supplier_name"] == "Talento SA"
    assert made["versions"][0]["supplier_name"] == "Talento SA"


def test_what_falls_due(register: Register, db_commit: sessionmaker[Session]) -> None:
    planned = register.ok("POST", name="Asistente", purpose="Responde a clientes")
    assert register.dues() == []  # it is not in use yet
    made = register.ok("POST", **SCREENING)
    assert register.dues() == [("ai_system_assessment", None)]
    soon = (TODAY + timedelta(days=20)).isoformat()
    made = register.assess(made, next_review_on=soon)
    assert register.dues() == [("ai_system_review", soon)]
    made = register.assess(made, next_review_on=(TODAY + timedelta(days=90)).isoformat())
    assert register.dues() == []
    made = register.assess(made, outcome="stop")
    assert register.dues() == [("ai_system_stopped", None)]
    made = register.change(made, model="v2")  # an edit never lifts the decision
    assert made["state"] == "stop"
    assert register.dues() == [("ai_system_stopped", None)]
    register.change(made, ended_on=TODAY.isoformat())
    assert register.dues() == []

    register.assess(planned, next_review_on=soon)
    day = TODAY + timedelta(days=20)
    with in_org(db_commit, register.org) as session:
        [notice] = notice_items(session, uuid.UUID(register.org), frozenset({day}))
    assert (notice.kind, notice.title_es, notice.due_on.isoformat()) == (
        "ai_system_review",
        "Asistente",
        soon,
    )
    assert notice.path == f"/app/ai-system?org={register.org}&id={planned['id']}"


def test_who_may(register: Register, client: TestClient, superuser: Engine) -> None:
    made = register.ok("POST", **SCREENING)
    path = f"/{made['id']}"
    for who, write, assess in (("auditor", 403, 403), ("ana", 201, 403)):
        assert register.send("GET", who=who).status_code == 200
        assert register.send("GET", path, who=who).status_code == 200
        other = {**SCREENING, "name": f"Otro de {who}"}
        assert register.send("POST", who=who, **other).status_code == write
        body = assessment(made)
        assert register.send("POST", f"{path}/assessments", who=who, **body).status_code == assess
    rules = client.get(f"{register.base}/ai-rules", headers=auth(register.work.auditor))
    assert rules.status_code == 200 and rules.json()["reviewed_by"] is None

    other_org, others = org_with(client, superuser)
    stranger = client.get(
        f"/api/v1/orgs/{other_org}/ai-systems{path}", headers=auth(others["owner"])
    )
    assert stranger.status_code == 404


def test_the_trail_carries_no_content(register: Register, superuser: Engine) -> None:
    made = register.ok("POST", **SCREENING)
    register.assess(register.change(made, owner="Personas"))
    for verb in ("created", "updated", "assessed"):
        assert events(superuser, register.org, f"ai_system.{verb}") == 1
    with superuser.connect() as conn:
        trail = conn.execute(
            text("SELECT metadata::text FROM audit_events WHERE organization_id = :o"),
            {"o": register.org},
        ).scalars()
        kept = " ".join(trail)
    assert "Criba" not in kept and "Personas" not in kept and "annex3_4" in kept
