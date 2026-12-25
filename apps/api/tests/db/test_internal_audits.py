"""Internal audits (internal-audits spec), on real PostgreSQL with RLS."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from atesta_api.modules.billing import api as billing
from atesta_api.modules.compliance.api import due_items
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_dossier import mapped as mapped
from .test_members import events, org_with
from .test_notify_daily import in_org
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base
from .test_requirement_register import pack as pack

TODAY = datetime.now(ZoneInfo("Europe/Madrid")).date()


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


PLAN: dict[str, Any] = {
    "title": "Control de accesos",
    "scope": "Altas, bajas y permisos",
    "criteria": "Política de accesos",
    "planned_on": day(10),
}
FINDING = {"kind": "major", "title": "Cuentas sin baja", "detail": "Tres cuentas de bajas activas."}
REPORT: dict[str, Any] = {
    "finished_on": day(0),
    "auditor": "Marta Ejemplo",
    "independence": "No administra los sistemas auditados.",
    "conclusion": "El proceso {de bajas} no se cumple.",
}


class Audits:
    """The endpoints of one organization."""

    def __init__(self, client: TestClient, org: str) -> None:
        self.client, self.url = client, f"/api/v1/orgs/{org}/internal-audits"

    def send(self, sub: str, path: str = "", body: object = None, method: str = "POST") -> Response:
        return self.client.request(method, self.url + path, json=body, headers=auth(sub))

    def ok(self, sub: str, path: str = "", body: object = None, method: str = "POST") -> Any:
        response = self.send(sub, path, body, method)
        assert response.status_code in (200, 201), response.text
        return response.json()

    def change(self, sub: str, one: str, body: dict[str, Any]) -> Any:
        now = self.ok(sub, one, method="GET")["version_id"]
        return self.ok(sub, one, {**body, "version_id": now}, "PUT")

    def refused(
        self, sub: str, path: str = "", body: object = None, method: str = "POST"
    ) -> tuple[int, str]:
        response = self.send(sub, path, body, method)
        return response.status_code, response.json()["detail"]["code"]


def test_every_change_of_the_plan_is_kept(client: TestClient, superuser: Engine, pack: str) -> None:
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    made = api.ok(me, "", {**PLAN, "frameworks": [pack, pack]})
    assert made["frameworks"] == [pack]
    one = f"/{made['id']}"
    moved = {**PLAN, "frameworks": [pack], "planned_on": day(40), "auditor": " Marta   Ejemplo "}
    changed = api.change(me, one, moved)
    assert (changed["planned_on"], changed["auditor"]) == (day(40), "Marta Ejemplo")
    assert [v["planned_on"] for v in changed["versions"]] == [day(40), day(10)]
    assert len(api.change(me, one, moved)["versions"]) == 2
    assert events(superuser, org, "internal_audit.created") == 1
    assert events(superuser, org, "internal_audit.updated") == 1


def test_a_change_never_undoes_another(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    made = api.ok(me, "", {**PLAN, "scope": "Altas  y bajas \n\n\n\n Permisos"})
    assert made["scope"] == "Altas y bajas\n\nPermisos"
    one = f"/{made['id']}"
    api.change(me, one, {**PLAN, "planned_on": day(40)})
    late = {**PLAN, "title": "Otro", "version_id": made["version_id"]}
    assert api.refused(me, one, late, "PUT") == (409, "compliance.audit_changed")
    assert api.ok(me, one, method="GET")["planned_on"] == day(40)


def test_who_may_do_what(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, ana="member")
    other, other_subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api, me, ana = Audits(client, org), subs["owner"], subs["ana"]
    assert api.send(ana, "", PLAN).status_code == 403
    one = f"/{api.ok(me, '', PLAN)['id']}"
    found = api.ok(ana, one + "/findings", FINDING)["findings"][0]
    for path, body in (("/findings", FINDING), ("/conclude", REPORT)):
        assert api.send(auditor, one + path, body).status_code == 403
    for path, body in (
        ("/conclude", REPORT),
        (f"/findings/{found['id']}/action", {"framework_key": "x"}),
    ):
        assert api.send(ana, one + path, body).status_code == 403
    change = {**PLAN, "version_id": api.ok(me, one, method="GET")["version_id"]}
    assert api.send(ana, one, change, "PUT").status_code == 403
    assert api.ok(auditor, one, method="GET")["major"] == 1
    # The other organization's own context never reaches this audit.
    theirs, own = Audits(client, other), other_subs["owner"]
    assert theirs.ok(own, method="GET") == []
    gone = (404, "compliance.audit_not_found")
    assert theirs.refused(own, one, method="GET") == gone
    assert theirs.refused(own, one, change, "PUT") == gone
    assert theirs.refused(own, one + "/findings", FINDING) == gone
    assert theirs.refused(own, one + "/conclude", REPORT) == gone
    assert theirs.refused(own, f"{one}/findings/{found['id']}/withdraw") == gone


def test_bad_input_is_refused(
    client: TestClient, superuser: Engine, pack: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    for over in ({"title": " "}, {"scope": ""}, {"criteria": " "}, {"planned_on": None}):
        assert api.send(me, "", {**PLAN, **over}).status_code == 422, over
    assert api.refused(me, "", {**PLAN, "frameworks": ["nope"]}) == (404, "compliance.not_found")
    one = f"/{api.ok(me, '', PLAN)['id']}"
    for over in ({"kind": "blocker"}, {"title": " "}, {"detail": " "}):
        assert api.send(me, one + "/findings", {**FINDING, **over}).status_code == 422, over
    for over in (
        {"finished_on": day(2)},
        {"auditor": " "},
        {"independence": " "},
        {"conclusion": " "},
        {"report_url": "http://example.test/r"},
        {"report_url": "https://files.example.test/r?X-Amz-Signature=ff"},
    ):
        assert api.send(me, one + "/conclude", {**REPORT, **over}).status_code == 422, over
    # A framework the plan does not grant is not added, but one it lost may stay named.
    kept = f"/{api.ok(me, '', {**PLAN, 'frameworks': [pack]})['id']}"
    monkeypatch.setattr(billing, "has_framework", lambda *_a, **_k: False)
    now = api.ok(me, one, method="GET")["version_id"]
    added = {**PLAN, "frameworks": [pack], "version_id": now}
    assert api.refused(me, one, added, "PUT")[0] == 403
    api.change(me, kept, {**PLAN, "frameworks": [pack], "title": "Otro"})


def test_a_finding_becomes_a_corrective_action_even_after_the_conclusion(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api, me = Audits(client, org), subs["owner"]
    ana = client.get("/api/v1/me", headers=auth(subs["ana"])).json()["id"]
    one = f"/{api.ok(me, '', PLAN)['id']}"
    finding = api.ok(me, one + "/findings", FINDING)["findings"][0]
    path = f"{one}/findings/{finding['id']}"
    api.ok(me, one + "/conclude", REPORT)
    wrong = {"framework_key": pack, "requirement_code": "nope"}
    assert api.refused(me, path + "/action", wrong) == (404, "compliance.requirement_not_found")
    body = {
        "framework_key": pack,
        "requirement_code": "m.cat",
        "owner_user_id": ana,
        "starts_on": day(2),
        "due_on": day(5),
    }
    out = api.ok(me, path + "/action", body)
    action = out["findings"][0]["action"]
    assert (action["framework_key"], action["status"]) == (pack, "open")
    assert (action["owner_user_id"], action["due_on"], out["without_action"]) == (ana, day(5), 0)
    [listed] = client.get(base(org, pack) + "/corrective-actions", headers=auth(me)).json()
    assert (listed["id"], listed["title"]) == (action["id"], FINDING["title"])
    assert (listed["requirement_code"], listed["starts_on"]) == ("m.cat", day(2))
    # What happens to the action shows in the audit.
    closed = client.post(
        base(org, pack) + f"/corrective-actions/{action['id']}/close",
        json={"outcome": "done", "note": "Cuentas eliminadas"},
        headers=auth(subs["ana"]),
    )
    assert closed.status_code == 201
    assert api.ok(me, one, method="GET")["findings"][0]["action"]["status"] == "done"
    assert api.refused(me, path + "/action", body) == (409, "compliance.audit_finding_has_action")
    assert events(superuser, org, "internal_audit.finding_actioned") == 1
    assert events(superuser, org, "corrective_action.created") == 1


def test_a_withdrawn_finding_stays_and_counts_for_nothing(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api, me = Audits(client, org), subs["owner"]
    one = f"/{api.ok(me, '', PLAN)['id']}"
    first = api.ok(me, one + "/findings", FINDING)["findings"][0]
    out = api.ok(subs["ana"], f"{one}/findings/{first['id']}/withdraw")
    assert out["findings"][0]["withdrawn_at"] and (out["major"], out["without_action"]) == (0, 0)
    again = (409, "compliance.audit_finding_withdrawn")
    assert api.refused(me, f"{one}/findings/{first['id']}/withdraw") == again
    action = {"framework_key": pack}
    assert api.refused(me, f"{one}/findings/{first['id']}/action", action) == again
    second = api.ok(me, one + "/findings", FINDING)["findings"][1]
    api.ok(me, f"{one}/findings/{second['id']}/action", action)
    kept = api.refused(me, f"{one}/findings/{second['id']}/withdraw")
    assert kept == (409, "compliance.audit_finding_has_action")
    missing = api.refused(me, f"{one}/findings/{uuid.uuid4()}/withdraw")
    assert missing == (404, "compliance.audit_finding_not_found")


def test_the_conclusion_leaves_evidence_and_fixes_the_audit(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    one = f"/{api.ok(me, '', PLAN)['id']}"
    finding = api.ok(me, one + "/findings", FINDING)["findings"][0]
    api.ok(me, one + "/findings", {**FINDING, "kind": "observation"})
    url = "https://intranet.example.test/informe.pdf"
    out = api.ok(me, one + "/conclude", {**REPORT, "report_url": url})
    assert out["report"]["auditor"] == "Marta Ejemplo"
    fixed = (409, "compliance.audit_concluded")
    assert api.refused(me, one + "/conclude", REPORT) == fixed
    assert api.refused(me, one + "/findings", FINDING) == fixed
    assert api.refused(me, f"{one}/findings/{finding['id']}/withdraw") == fixed
    assert api.refused(me, one, {**PLAN, "version_id": out["version_id"]}, "PUT") == fixed
    with superuser.begin() as conn:
        statements = conn.scalars(
            text("SELECT statement FROM evidence_statements WHERE organization_id = :o"),
            {"o": org},
        ).all()
        details = conn.scalars(
            text(
                "SELECT metadata::text FROM audit_events WHERE organization_id = :o"
                " AND action LIKE 'internal_audit.%'"
            ),
            {"o": org},
        ).all()
    [mine] = [s for s in statements if "Auditoría interna «Control de accesos»" in s]
    assert "Alcance: Altas, bajas y permisos. Criterios: Política de accesos. " in mine
    assert "Auditoría realizada por Marta Ejemplo." in mine
    assert "No conformidades mayores: 1; no conformidades menores: 0; observaciones: 1." in mine
    assert "Conclusión: El proceso {de bajas} no se cumple." in mine
    assert events(superuser, org, "internal_audit.concluded") == 1
    assert not any("Marta" in d or "ccesos" in d or "bajas" in d for d in details)


def test_a_cancelled_audit_takes_nothing_until_it_is_resumed(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    one = f"/{api.ok(me, '', PLAN)['id']}"
    api.change(me, one, {**PLAN, "cancelled_reason": "Se une a la de marzo"})
    stopped = (409, "compliance.audit_cancelled")
    assert api.refused(me, one + "/findings", FINDING) == stopped
    assert api.refused(me, one + "/conclude", REPORT) == stopped
    assert client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(me)).json() == []
    api.change(me, one, PLAN)
    api.ok(me, one + "/findings", FINDING)


def test_no_finding_enters_while_the_audit_is_concluded(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    one = f"/{api.ok(me, '', PLAN)['id']}"
    with ThreadPoolExecutor(6) as pool:
        ends = [pool.submit(api.send, me, one + "/conclude", REPORT) for _ in range(3)]
        finds = [pool.submit(api.send, me, one + "/findings", FINDING) for _ in range(3)]
    assert sorted(f.result().status_code for f in ends) == [201, 409, 409]
    recorded = [f.result() for f in finds]
    assert {r.status_code for r in recorded} <= {201, 409}
    with superuser.begin() as conn:
        statement = conn.scalar(
            text(
                "SELECT statement FROM evidence_statements WHERE organization_id = :o"
                " AND statement LIKE 'Auditoría interna%'"
            ),
            {"o": org},
        )
    entered = sum(r.status_code == 201 for r in recorded)
    assert f"No conformidades mayores: {entered};" in str(statement)


def test_what_falls_due(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    late = api.ok(me, "", {**PLAN, "title": "Tarde", "planned_on": day(-3)})["id"]
    soon = api.ok(me, "", {**PLAN, "title": "Pronto", "planned_on": day(7)})["id"]
    api.ok(me, "", {**PLAN, "title": "Lejos", "planned_on": day(90)})
    done = api.ok(me, "", {**PLAN, "title": "Hecha", "planned_on": day(-9)})["id"]
    api.ok(me, f"/{done}/findings", FINDING)
    api.ok(me, f"/{done}/findings", {**FINDING, "kind": "observation"})
    api.ok(me, f"/{soon}/findings", FINDING)  # not concluded yet: nothing to answer
    api.ok(me, f"/{done}/conclude", REPORT)
    items = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(me)).json()
    assert {(i["kind"], i["id"], i["due_on"], i["overdue"]) for i in items} == {
        ("internal_audit", late, day(-3), True),
        ("internal_audit", soon, day(7), False),
        ("audit_finding", done, None, False),
    }
    [finding] = [i for i in items if i["kind"] == "audit_finding"]
    assert finding["item_id"] and finding["title"] == FINDING["title"]
    with in_org(db_commit, org) as session:
        digest = due_items(session, uuid.UUID(org), frozenset({TODAY + timedelta(days=7)}))
    assert [(i.kind, i.title_es, i.path) for i in digest] == [
        ("internal_audit", "Pronto", f"/app/audit?org={org}&id={soon}")
    ]


def test_the_report_and_the_dossier_show_audits(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, _ = mapped
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    general = api.ok(me, "", {**PLAN, "title": "General"})["id"]
    api.ok(me, "", {**PLAN, "title": "Del marco", "frameworks": [framework]})
    cancelled = {**PLAN, "title": "Cancelada", "cancelled_reason": "No procede"}
    api.ok(me, "", cancelled)
    old = api.ok(me, "", {**PLAN, "title": "Antigua", "planned_on": day(-500)})["id"]
    api.ok(me, f"/{old}/conclude", {**REPORT, "finished_on": day(-400)})
    api.ok(me, f"/{general}/findings", FINDING)
    api.ok(me, f"/{general}/conclude", REPORT)
    report = client.get(f"/api/v1/orgs/{org}/report", headers=auth(me)).json()
    assert report["done"]["audits_concluded"] == 2
    assert {i["kind"] for i in report["due"]} == {"internal_audit", "audit_finding"}
    dossier = client.get(base(org, framework) + "/dossier", headers=auth(me)).json()
    assert {a["title"] for a in dossier["routines"]["audits"]} == {"General", "Del marco"}
    pending = dossier["summary"]["routines"]
    assert (pending["audits_due"], pending["audit_findings_without_action"]) == (1, 1)


def test_a_dossier_counts_only_the_audits_it_may_list(
    client: TestClient, superuser: Engine, mapped: tuple[str, str], overview_catalog: dict[str, str]
) -> None:
    framework, other = mapped[0], overview_catalog["unassessed"]
    org, subs = org_with(client, superuser)
    api, me = Audits(client, org), subs["owner"]
    api.ok(me, "", {**PLAN, "title": "De otro marco", "frameworks": [other]})
    for title, frameworks in (("Otra", [other]), ("Antigua sin respuesta", [framework])):
        one = f"/{api.ok(me, '', {**PLAN, 'title': title, 'frameworks': frameworks})['id']}"
        api.ok(me, one + "/findings", FINDING)
        api.ok(me, one + "/conclude", {**REPORT, "finished_on": day(-400)})
    dossier = client.get(base(org, framework) + "/dossier", headers=auth(me)).json()
    assert [a["title"] for a in dossier["routines"]["audits"]] == ["Antigua sin respuesta"]
    pending = dossier["summary"]["routines"]
    assert (pending["audits_due"], pending["audit_findings_without_action"]) == (0, 1)


def test_the_app_role_cannot_rewrite_history(superuser: Engine) -> None:
    with superuser.connect() as conn:
        for table in ("internal_audits", "internal_audit_versions", "internal_audit_reports"):
            allowed = conn.scalar(
                text("SELECT has_table_privilege('atesta_app', :t, 'UPDATE, DELETE')"), {"t": table}
            )
            assert allowed is False, table
