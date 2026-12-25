"""Risk register (risk-register spec), on real PostgreSQL with RLS and the catalog's method."""

import csv
import io
import uuid
from datetime import timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.api import due_items
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_corrective_actions import uid
from .test_members import events, org_with
from .test_notify_events import in_org
from .test_rbac import _add, _future
from .test_risk_analysis import SAFE, Workspace

TODAY = local_today()
REVIEW = TODAY + timedelta(days=20)
# Impact A at likelihood M is A (important); B at B is B (low). See the method's table.
JUDGED: dict[str, Any] = {
    "impact": "A",
    "likelihood": "M",
    "residual_impact": "B",
    "residual_likelihood": "B",
    "treatment": "mitigate",
    "evaluated_on": TODAY.isoformat(),
    "review_on": REVIEW.isoformat(),
}
HIGH = {"residual_impact": "A", "residual_likelihood": "M"}


class Register:
    """The endpoints of one organization, with an owner, a member and an auditor."""

    def __init__(self, client: TestClient, superuser: Engine) -> None:
        self.client = client
        self.org, self.subs = org_with(client, superuser, ana="member")
        self.subs["auditor"] = _add(superuser, client, self.org, "auditor", _future())
        self.ana = uid(client, self.subs["ana"])
        self.base = f"/api/v1/orgs/{self.org}"

    def post(self, path: str, who: str = "owner", expect: int = 201, **body: Any) -> Any:
        response = self.client.post(self.base + path, json=body, headers=auth(self.subs[who]))
        assert response.status_code == expect, response.text
        return response.json() if expect == 201 else response.json()["detail"]["code"]

    def put(self, path: str, who: str = "ana", **body: Any) -> Any:
        return self.client.put(self.base + path, json=body, headers=auth(self.subs[who]))

    def get(self, path: str, who: str = "owner") -> Any:
        response = self.client.get(self.base + path, headers=auth(self.subs[who]))
        assert response.status_code == 200, response.text
        return response.json()

    def risk(self, title: str = "Impago de un cliente", **over: Any) -> str:
        body = {"title": title, "category": "financial", **over}
        return str(self.post("/risks", "ana", **body)["id"])

    def judge(self, risk: str, who: str = "owner", expect: int = 201, **over: Any) -> Any:
        limit = self.get(f"/risks/{risk}")["limit"]
        body = {**JUDGED, "limit": limit, **over}
        return self.post(f"/risks/{risk}/evaluations", who, expect, **body)

    def limit(self, **limits: str) -> Any:
        body = {"approver_name": "Consejo", "approved_on": TODAY.isoformat()}
        return self.post("/risk-appetite", limits=limits, **body)


@pytest.fixture
def register(client: TestClient, superuser: Engine) -> Register:
    return Register(client, superuser)


def test_a_risk_is_recorded_changed_closed_and_reopened(
    register: Register, superuser: Engine
) -> None:
    made = register.post(
        "/risks",
        "ana",
        title="  Multa   por protección de datos ",
        description="Causa: brecha.\nConsecuencia: sanción.",
        category="legal",
        owner_user_id=register.ana,
    )
    assert (made["title"], made["owner_user_id"]) == ("Multa por protección de datos", register.ana)
    assert (made["evaluation"], made["above_appetite"], made["status"]) == (None, None, "open")
    url = f"/risks/{made['id']}"
    changed = register.put(
        url, title="Sanción", category="operational", version_id=made["version_id"]
    ).json()
    assert (changed["title"], changed["category"], changed["owner_user_id"]) == (
        "Sanción",
        "operational",
        None,
    )
    assert [v["title"] for v in changed["versions"]] == ["Sanción", made["title"]]
    stale = {"title": "x", "category": "legal", "version_id": made["version_id"]}
    assert register.put(url, **stale).json()["detail"]["code"] == "compliance.risk_changed"

    closed = register.post(url + "/close", note="Contrato terminado")
    assert (closed["status"], closed["versions"][0]["note"]) == ("closed", "Contrato terminado")
    assert register.put(url, **stale).json()["detail"]["code"] == "compliance.risk_closed"
    assert register.judge(made["id"], expect=409) == "compliance.risk_closed"
    assert register.post(url + "/actions", expect=409, title="x") == "compliance.risk_closed"
    assert register.post(url + "/close", expect=409, note="x") == "compliance.risk_closed"
    assert register.post(url + "/reopen", note="Vuelve")["status"] == "open"
    assert register.post(url + "/reopen", expect=409, note="x") == "compliance.risk_open"
    for verb in ("created", "updated", "closed", "reopened"):
        assert events(superuser, register.org, f"risk.{verb}") == 1


def test_levels_come_from_the_table_and_history_is_kept(register: Register) -> None:
    risk = register.risk()
    first = register.judge(risk, "ana", **HIGH)["evaluation"]
    assert (first["level"], first["residual_level"]) == ("A", "A")
    now = register.judge(risk, "ana")
    assert (now["evaluation"]["level"], now["evaluation"]["residual_level"]) == ("A", "B")
    assert [e["residual_level"] for e in now["evaluations"]] == ["B", "A"]


def test_wrong_evaluations_are_refused(register: Register) -> None:
    risk = register.risk()
    assert register.judge(risk, expect=422, impact="X") == "compliance.risk_invalid"
    higher = "compliance.risk_residual_higher"
    assert register.judge(risk, expect=422, residual_impact="MA") == higher
    assert register.judge(risk, expect=422, residual_likelihood="A") == higher
    url = f"{register.base}/risks/{risk}/evaluations"
    far = (TODAY + timedelta(days=400)).isoformat()
    for wrong in (
        {"review_on": TODAY.isoformat()},
        {"review_on": far},
        {"evaluated_on": REVIEW.isoformat(), "review_on": far},
        {"treatment": "accept"},  # nobody accepts it
        {"accepted_by": "Marta"},  # nothing to accept
        {"treatment": "accept", "accepted_by": "  "},
    ):
        response = register.client.post(
            url, json={**JUDGED, **wrong}, headers=auth(register.subs["owner"])
        )
        assert response.status_code == 422, wrong


def test_the_appetite_marks_what_exceeds_it_and_rules_its_acceptance(
    register: Register, superuser: Engine
) -> None:
    risk = register.risk()
    assert register.judge(risk, **HIGH)["above_appetite"] is None  # no limit is not "acceptable"
    register.limit(financial="M")
    register.limit(financial="B", legal="MB")  # the latest approval applies
    found = register.get(f"/risks/{risk}")
    assert (found["limit"], found["above_appetite"]) == ("B", True)
    accept = {"treatment": "accept", "accepted_by": "Marta Ruiz"}
    assert register.judge(risk, "ana", 403, **accept) == "compliance.risk_acceptance_admin"
    refused = register.judge(risk, expect=422, **HIGH, **accept)
    assert refused == "compliance.risk_acceptance_reason"
    kept = register.judge(risk, **HIGH, **accept, rationale="Cubierto por el seguro")
    assert (kept["above_appetite"], kept["evaluation"]["accepted_by"]) == (True, "Marta Ruiz")
    assert register.judge(risk, **accept)["above_appetite"] is False  # at the limit is within it
    assert [a["limits"] for a in register.get("/risk-appetite")] == [
        {"legal": "MB", "financial": "B"},
        {"financial": "M"},
    ]
    assert events(superuser, register.org, "risk_appetite.approved") == 2
    body = {"approver_name": "x", "approved_on": TODAY.isoformat()}
    assert register.post("/risk-appetite", expect=422, limits={"legal": "X"}, **body) == (
        "compliance.risk_invalid"
    )


def test_an_acceptance_stands_only_under_the_limit_it_was_given_with(register: Register) -> None:
    def pending() -> bool:
        return bool(register.get(f"/risks/{risk}")["needs_decision"])

    risk = register.risk()
    accept = {**HIGH, "treatment": "accept", "accepted_by": "Marta Ruiz", "rationale": "Seguro"}
    register.judge(risk, **accept)
    assert not pending()  # no limit yet
    register.limit(financial="M")
    assert pending()  # accepted before there was one
    register.judge(risk, **accept)
    assert not pending()
    register.limit(financial="M", legal="B")
    assert not pending()  # another category's limit changes nothing here
    register.limit(financial="B")
    assert pending()  # stricter than the one it was accepted under
    register.judge(risk, **accept)
    register.limit(financial="M")
    assert not pending()  # accepted under a stricter one
    register.limit(legal="B")
    register.limit(financial="M")
    assert not pending()  # removed for a while and back to the same
    stale = register.judge(risk, expect=409, **{**accept, "limit": "B"})
    assert stale == "compliance.risk_limit_changed"
    found = register.get(f"/risks/{risk}")
    register.limit(financial="M", legal="M")
    moved = {"title": "x", "category": "legal", "version_id": found["version_id"]}
    assert register.put(f"/risks/{risk}", **moved).json()["needs_decision"]


def test_the_export_leaves_out_an_owner_who_left(register: Register) -> None:
    register.risk(owner_user_id=register.ana)
    gone = register.client.delete(
        f"{register.base}/members/{register.ana}", headers=auth(register.subs["owner"])
    )
    assert gone.status_code == 204, gone.text
    response = register.client.get(
        register.base + "/risks/export.csv", headers=auth(register.subs["owner"])
    )
    assert response.status_code == 200
    assert "Impago de un cliente" in response.text


def test_a_task_of_a_risk_reaches_its_owner(
    register: Register, db_commit: sessionmaker[Session]
) -> None:
    risk = register.risk()
    url = f"/risks/{risk}"
    due = (TODAY + timedelta(days=7)).isoformat()
    task = {"title": "Pedir garantía", "owner_user_id": register.ana, "due_on": due}
    made = register.post(url + "/actions", **task)
    assert (made["open_actions"], made["actions"][0]["title"]) == (1, "Pedir garantía")
    mine = register.get("/my-work/corrective-actions", "ana")
    assert [(m["title"], m["risk_id"], m["risk_title"], m["framework_key"]) for m in mine] == [
        ("Pedir garantía", risk, "Impago de un cliente", None)
    ]
    notice = frozenset({TODAY + timedelta(days=7)})
    with in_org(db_commit, register.org) as session:
        found = due_items(session, uuid.UUID(register.org), notice)
    assert [(i.kind, i.title_es) for i in found] == [("corrective_action", "Pedir garantía")]

    assert register.post(url + "/close", expect=409, note="x") == "compliance.risk_open_actions"
    one = f"{url}/actions/{made['actions'][0]['id']}"
    done = register.post(one + "/close", "ana", outcome="done", note="Firmada")
    assert (done["open_actions"], done["actions"][0]["status"]) == (0, "done")
    other = register.risk("Otro")
    stray = f"/risks/{other}/actions/{made['actions'][0]['id']}/reopen"
    assert register.post(stray, expect=404, note="x") == "compliance.action_not_found"
    assert register.post(one + "/reopen", note="Falta")["open_actions"] == 1


def test_accepted_analyses_are_read_live(client: TestClient, superuser: Engine) -> None:
    work = Workspace(client, superuser)
    headers = auth(work.subs["owner"])
    base = f"/api/v1/orgs/{work.org}"
    asset = work.asset("Portal", values={"D": "A"})
    assert work.threat(asset, **SAFE).status_code == 201
    assert client.get(base + "/risks", headers=headers).json()["analyses"] == []  # not accepted
    assert work.accept().status_code == 201
    limits = {"limits": {"technology": "B"}, "approver_name": "x", "approved_on": str(TODAY)}
    assert client.post(base + "/risk-appetite", json=limits, headers=headers).status_code == 201
    (line,) = client.get(base + "/risks", headers=headers).json()["analyses"]
    assert (line["residual_level"], line["residual"], line["above_appetite"]) == ("M", {"M": 1}, 1)
    summary = client.get(base + "/risks/summary", headers=headers).json()
    assert summary["analyses"] == {
        "accepted": 1,
        "levels": {"M": 1},
        "above_appetite": 1,
        "review_overdue": 0,
    }


def test_the_summary_counts_and_goes_back_in_time(register: Register, superuser: Engine) -> None:
    register.limit(financial="B")
    high, low = register.risk("Alto"), register.risk("Bajo", owner_user_id=register.ana)
    register.risk("Sin valorar", category="legal")
    gone = register.risk("Cerrado")
    register.post(f"/risks/{gone}/close", note="Fin")
    register.judge(high, **HIGH)
    register.judge(low)
    found = register.get("/risks/summary", "auditor")
    by = {c["category"]: c for c in found["categories"]}
    assert by["financial"] == {
        "category": "financial",
        "open": 2,
        "levels": {"A": 1, "B": 1},
        "limit": "B",
        "above_appetite": 1,
        "unevaluated": 0,
        "unowned": 1,
        "review_overdue": 0,
    }
    assert (by["legal"]["unevaluated"], by["operational"]["open"]) == (1, 0)
    assert [(e["title"], e["residual_level"]) for e in found["exceeding"]] == [("Alto", "A")]
    # Everything was recorded today, so yesterday held nothing; a future date reads as today.
    before = register.get(f"/risks/summary?on={TODAY - timedelta(days=1)}")
    assert sum(c["open"] for c in before["categories"]) == 0 and before["appetite"] is None
    assert register.get("/risks/summary?on=2999-01-01")["on"] == found["on"]


def test_the_register_orders_and_says_what_is_due(
    register: Register, db_commit: sessionmaker[Session]
) -> None:
    low, high = register.risk("Bajo", owner_user_id=register.ana), register.risk("Alto")
    register.risk("Sin valorar")
    register.judge(low)
    register.judge(high, **HIGH, review_on=(TODAY + timedelta(days=60)).isoformat())
    titles = [r["title"] for r in register.get("/risks", "auditor")["risks"]]
    assert titles == ["Sin valorar", "Alto", "Bajo"]
    due = register.get("/routines/due")
    kinds = {(d["kind"], d["title"]) for d in due if d["kind"].startswith("register_risk")}
    assert kinds == {
        ("register_risk_unevaluated", "Sin valorar"),
        ("register_risk_review", "Bajo"),
    }
    with in_org(db_commit, register.org) as session:
        found = due_items(session, uuid.UUID(register.org), frozenset({REVIEW}))
    assert [(i.kind, str(i.owner_user_id)) for i in found] == [
        ("register_risk_review", register.ana)
    ]


def test_references_are_checked(register: Register) -> None:
    risk = {"title": "x", "category": "legal"}
    nobody = str(uuid.uuid4())
    refused = register.post("/risks", expect=422, **risk, owner_user_id=nobody)
    assert refused == "compliance.owner_not_member"
    auditor = uid(register.client, register.subs["auditor"])
    refused = register.post("/risks", expect=422, **risk, owner_user_id=auditor)
    assert refused == "compliance.owner_not_member"
    refused = register.post("/risks", expect=422, **risk, control_keys=["ctl.nope"])
    assert refused == "compliance.risk_invalid"
    refused = register.post("/risks", expect=404, **risk, supplier_id=nobody)
    assert refused == "compliance.supplier_not_found"
    supplier = register.post(
        "/suppliers", name="Nube", service="Alojamiento", criticality="critical", cloud=True,
        personal_data=False, review_months=12,
    )  # fmt: skip
    made = register.post("/risks", **risk, supplier_id=supplier["id"])
    assert made["supplier_name"] == "Nube"


def test_roles_and_tenants(register: Register, client: TestClient, superuser: Engine) -> None:
    risk = register.risk()
    url = f"/risks/{risk}"
    register.post("/risks", "auditor", 403, title="x", category="legal")
    register.judge(risk, "auditor", 403)
    register.post(url + "/close", "ana", 403, note="x")
    register.post(url + "/actions", "ana", 403, title="x")
    body = {"limits": {}, "approver_name": "x", "approved_on": TODAY.isoformat()}
    register.post("/risk-appetite", "ana", 403, **body)
    other, subs = org_with(client, superuser)
    mine = f"/api/v1/orgs/{other}/risks"
    assert client.get(f"{mine}/{risk}", headers=auth(subs["owner"])).status_code == 404
    assert client.get(mine, headers=auth(subs["owner"])).json()["risks"] == []


def test_the_export_is_safe_and_hides_addresses_from_auditors(
    register: Register, superuser: Engine
) -> None:
    risk = register.risk("=1+1", owner_user_id=register.ana)
    register.limit(financial="MB")
    register.judge(risk)

    def rows(who: str, lang: str = "es") -> list[list[str]]:
        url = f"{register.base}/risks/export.csv?lang={lang}"
        response = register.client.get(url, headers=auth(register.subs[who]))
        assert response.status_code == 200, response.text
        return list(csv.reader(io.StringIO(response.text.removeprefix("\ufeff"))))

    head, row = rows("owner")
    found = dict(zip(head, row, strict=True))
    assert found["Riesgo"] == "'=1+1"
    assert (found["Nivel inherente"], found["Nivel residual"]) == ("Importante", "Bajo")
    assert (found["Límite aceptable"], found["Supera el límite"]) == ("Despreciable", "Sí")
    assert "@" in found["Responsable"]
    head, row = rows("auditor", "en")
    assert dict(zip(head, row, strict=True))["Owner"] == ""
    assert events(superuser, register.org, "risk_register.exported") == 2


def test_an_action_has_one_parent_at_most(superuser: Engine, register: Register) -> None:
    insert = text(
        "INSERT INTO corrective_actions (id, organization_id, framework_key, risk_id, title,"
        " created_by) VALUES (gen_random_uuid(), :o, :f, :r, 't', gen_random_uuid())"
    )
    both = {"o": register.org, "f": "f", "r": register.risk()}
    with pytest.raises(DBAPIError, match="one_parent"), superuser.begin() as conn:
        conn.execute(insert, both)
    with superuser.begin() as conn:  # a general task has none (work-plan spec)
        conn.execute(insert, {"o": register.org, "f": None, "r": None})
