"""Business continuity (business-continuity spec), on real PostgreSQL with RLS."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from atesta_api.modules.compliance.api import due_items
from atesta_core.dates import add_months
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


SERVICE: dict[str, Any] = {
    "name": "Tienda en línea",
    "purpose": "Vender a clientes",
    "impact_4h": "low",
    "impact_1d": "moderate",
    "impact_3d": "severe",
    "impact_1w": "severe",
    "tolerated_minutes": 1440,
    "rto_minutes": 480,
    "rpo_minutes": 90,
    "depends_on": "Base de datos, pasarela de pago",
    "leader": "Marta Ejemplo",
    "plan": "Restaurar la copia {diaria} en el servidor alternativo.",
    "review_months": 12,
    "test_months": 6,
}
TEST: dict[str, Any] = {
    "tested_on": day(0),
    "kind": "restore",
    "scenario": "Se restauró la copia del lunes.",
    "outcome": "with_problems",
    "recovery_minutes": 600,
    "data_loss_minutes": 60,
    "improvements": "Automatizar el arranque.",
}


class Continuity:
    """The endpoints of one organization."""

    def __init__(self, client: TestClient, org: str) -> None:
        self.client, self.url = client, f"/api/v1/orgs/{org}/continuity"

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

    def approve(self, sub: str, service: dict[str, Any], on: str = day(0)) -> Any:
        body = {
            "version_id": service["version_id"],
            "approver_name": "Dirección",
            "approved_on": on,
        }
        return self.ok(sub, f"/{service['id']}/approvals", body)


def due(client: TestClient, org: str, sub: str) -> set[tuple[str, str | None, bool]]:
    items = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(sub)).json()
    return {(i["kind"], i["due_on"], i["overdue"]) for i in items}


def test_every_change_is_kept(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api, ana = Continuity(client, org), subs["ana"]
    one = f"/{api.ok(ana, '', SERVICE)['id']}"
    changed = api.change(ana, one, {**SERVICE, "rto_minutes": 240})
    assert [v["rto_minutes"] for v in changed["versions"]] == [240, 480]
    assert (changed["rto_minutes"], changed["version_id"]) == (240, changed["versions"][0]["id"])
    assert len(api.change(ana, one, {**SERVICE, "rto_minutes": 240})["versions"]) == 2
    assert events(superuser, org, "continuity.created") == 1
    assert events(superuser, org, "continuity.updated") == 1


def test_a_change_never_undoes_another(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    made = api.ok(me, "", SERVICE)
    one = f"/{made['id']}"
    api.change(me, one, {**SERVICE, "rto_minutes": 240})
    late = {**SERVICE, "leader": "Otra persona", "version_id": made["version_id"]}
    assert api.refused(me, one, late, "PUT") == (409, "compliance.continuity_changed")
    assert api.ok(me, one, method="GET")["rto_minutes"] == 240


def test_the_steps_of_a_plan_keep_their_lines(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    typed = " 1. Restaurar   la copia \r\n2. Avisar a ventas\n\n\n\n3. Comprobar\n"
    made = api.ok(me, "", {**SERVICE, "plan": typed})
    assert made["plan"] == "1. Restaurar la copia\n2. Avisar a ventas\n\n3. Comprobar"
    assert api.send(me, "", {**SERVICE, "plan": " \n "}).status_code == 422


def test_a_test_recorded_late_keeps_the_objectives_of_its_day(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    one = f"/{api.ok(me, '', {**SERVICE, 'rto_minutes': 720})['id']}"
    with superuser.begin() as conn:  # that was written forty days ago
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(
            text(
                "UPDATE continuity_service_versions"
                " SET recorded_at = recorded_at - interval '40 days' WHERE organization_id = :o"
            ),
            {"o": org},
        )
    api.change(me, one, {**SERVICE, "rto_minutes": 240})
    for ago in (0, 20, 90):  # today, before the change, and before the service was recorded
        out = api.ok(me, one + "/tests", {**TEST, "tested_on": day(-ago)})
    assert [t["rto_minutes"] for t in out["tests"]] == [240, 720, 720]
    with superuser.begin() as conn:
        statements = conn.scalars(
            text("SELECT statement FROM evidence_statements WHERE organization_id = :o"),
            {"o": org},
        ).all()
    assert sorted(s.count("(objetivo: 12 h)") for s in statements) == [0, 1, 1]


def test_who_may_do_what(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, ana="member")
    other, other_subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api, me, ana = Continuity(client, org), subs["owner"], subs["ana"]
    made = api.ok(me, "", SERVICE)
    one = f"/{made['id']}"
    approval = {"version_id": made["version_id"], "approver_name": "a", "approved_on": day(0)}
    change = {**SERVICE, "version_id": made["version_id"]}
    for path, body, method in (
        ("", SERVICE, "POST"),
        (one, change, "PUT"),
        (one + "/tests", TEST, "POST"),
        (one + "/approvals", approval, "POST"),
    ):
        assert api.send(auditor, path, body, method).status_code == 403, path
    assert api.send(ana, one + "/approvals", approval).status_code == 403
    api.ok(ana, one + "/tests", TEST)
    assert api.ok(auditor, one, method="GET")["name"] == SERVICE["name"]
    # The other organization's own context never reaches this service.
    theirs, own = Continuity(client, other), other_subs["owner"]
    assert theirs.ok(own, method="GET") == []
    gone = (404, "compliance.continuity_not_found")
    assert theirs.refused(own, one, method="GET") == gone
    assert theirs.refused(own, one, change, "PUT") == gone
    assert theirs.refused(own, one + "/tests", TEST) == gone
    assert theirs.refused(own, one + "/approvals", approval) == gone


def test_bad_input_is_refused(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    for over in (
        {"name": " "},
        {"purpose": " "},
        {"leader": " "},
        {"plan": " "},
        {"impact_4h": "severe", "impact_1d": "low"},
        {"impact_4h": "huge"},
        {"rto_minutes": 1441},
        {"rpo_minutes": -1},
        {"tolerated_minutes": 999999},
        {"test_months": 0},
        {"review_months": 37},
        {"ended_on": day(2)},
        {"plan_url": "http://example.test/plan"},
        {"plan_url": "https://files.example.test/p?X-Amz-Signature=ff"},
    ):
        assert api.send(me, "", {**SERVICE, **over}).status_code == 422, over
    one = f"/{api.ok(me, '', SERVICE)['id']}"
    for over in (
        {"tested_on": day(2)},
        {"kind": "other"},
        {"scenario": " "},
        {"recovery_minutes": None},
        {"data_loss_minutes": None},
        {"improvements": " "},
    ):
        assert api.send(me, one + "/tests", {**TEST, **over}).status_code == 422, over
    desk = {"kind": "desk", "recovery_minutes": None, "data_loss_minutes": None}
    api.ok(me, one + "/tests", {**TEST, **desk, "outcome": "worked", "improvements": ""})


def test_an_approval_covers_what_was_read(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    made = api.ok(me, "", SERVICE)
    one = f"/{made['id']}"
    out = api.approve(me, made, day(-10))
    assert out["approval"]["approver_name"] == "Dirección"
    assert out["next_review_on"] == add_months(TODAY - timedelta(days=10), 12).isoformat()
    # Changing how often it is reviewed keeps the approval; changing the plan does not.
    out = api.change(me, one, {**SERVICE, "review_months": 6})
    assert out["next_review_on"] == add_months(TODAY - timedelta(days=10), 6).isoformat()
    out = api.change(me, one, {**SERVICE, "plan": "Otro plan"})
    assert (out["approval"], out["next_review_on"], len(out["approvals"])) == (None, None, 1)
    stale = {"version_id": made["version_id"], "approver_name": "a", "approved_on": day(0)}
    assert api.refused(me, one + "/approvals", stale) == (409, "compliance.continuity_changed")
    future = {**stale, "version_id": out["version_id"], "approved_on": day(2)}
    assert api.send(me, one + "/approvals", future).status_code == 422
    api.approve(me, out, day(-3))
    assert len(api.approve(me, out)["approvals"]) == 3  # a review with no changes approves again
    assert events(superuser, org, "continuity.approved") == 3


def test_the_latest_test_is_the_one_with_the_latest_date(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    one = f"/{api.ok(me, '', SERVICE)['id']}"
    api.ok(me, one + "/tests", TEST)
    out = api.ok(me, one + "/tests", {**TEST, "tested_on": day(-60)})
    assert [t["tested_on"] for t in out["tests"]] == [day(0), day(-60)]
    assert out["last_test"]["tested_on"] == day(0)
    assert out["next_test_on"] == add_months(TODAY, 6).isoformat()


def test_approvals_and_tests_leave_evidence(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    made = api.ok(me, "", SERVICE)
    api.approve(me, made)
    api.ok(me, f"/{made['id']}/tests", TEST)
    with superuser.begin() as conn:
        statements = conn.scalars(
            text("SELECT statement FROM evidence_statements WHERE organization_id = :o"),
            {"o": org},
        ).all()
        details = conn.scalars(
            text(
                "SELECT metadata::text FROM audit_events WHERE organization_id = :o"
                " AND action LIKE 'continuity.%'"
            ),
            {"o": org},
        ).all()
    [approved] = [s for s in statements if "aprobados por Dirección" in s]
    objectives = "Tiempo de recuperación objetivo: 8 h. Pérdida de datos máxima: 90 min."
    assert f"{objectives} Dirige el plan: Marta Ejemplo." in approved
    [tested] = [s for s in statements if s.startswith("Prueba del plan")]
    assert "Tipo: restauración de una copia. Resultado: funcionó con problemas." in tested
    assert "Tiempo de recuperación medido: 10 h (objetivo: 8 h)." in tested
    assert "Qué hay que mejorar: Automatizar el arranque." in tested
    assert len(details) == 3
    assert not any("Marta" in d or "ienda" in d or "copia" in d for d in details)


def test_an_ended_service_takes_nothing_until_it_is_resumed(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    one = f"/{api.ok(me, '', SERVICE)['id']}"
    out = api.change(me, one, {**SERVICE, "ended_on": day(0)})
    ended = (409, "compliance.continuity_ended")
    approval = {"version_id": out["version_id"], "approver_name": "a", "approved_on": day(0)}
    assert api.refused(me, one + "/approvals", approval) == ended
    assert api.refused(me, one + "/tests", TEST) == ended
    assert due(client, org, me) == set()
    api.change(me, one, SERVICE)
    api.ok(me, one + "/tests", TEST)


def test_an_approval_racing_a_change_never_covers_the_change(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    made = api.ok(me, "", SERVICE)
    one = f"/{made['id']}"
    body = {"version_id": made["version_id"], "approver_name": "a", "approved_on": day(0)}
    with ThreadPoolExecutor(2) as pool:
        change = pool.submit(api.change, me, one, {**SERVICE, "plan": "Otro"})
        approve = pool.submit(api.send, me, one + "/approvals", body)
    assert change.result()["plan"] == "Otro"
    assert approve.result().status_code in (201, 409)
    assert api.ok(me, one, method="GET")["approval"] is None


def test_what_falls_due(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    made = api.ok(me, "", {**SERVICE, "review_months": 1, "test_months": 1})
    assert due(client, org, me) == {("continuity_unapproved", None, False)}
    old = TODAY - timedelta(days=20)
    api.approve(me, made, old.isoformat())
    review = add_months(old, 1)
    assert due(client, org, me) == {
        ("continuity_review", review.isoformat(), False),
        ("continuity_untested", None, False),
    }
    late = TODAY - timedelta(days=100)
    api.ok(me, f"/{made['id']}/tests", {**TEST, "tested_on": late.isoformat()})
    assert due(client, org, me) == {
        ("continuity_review", review.isoformat(), False),
        ("continuity_test", add_months(late, 1).isoformat(), True),
    }
    far = api.ok(me, "", {**SERVICE, "name": "Lejos"})
    api.approve(me, far)
    api.ok(me, f"/{far['id']}/tests", TEST)
    assert len(due(client, org, me)) == 2
    with in_org(db_commit, org) as session:
        digest = due_items(session, uuid.UUID(org), frozenset({review}))
    assert [(i.kind, i.title_es, i.path) for i in digest] == [
        (
            "continuity_review",
            SERVICE["name"],
            f"/app/continuity-service?org={org}&id={made['id']}",
        )
    ]


def test_the_report_and_the_dossier_show_continuity(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, _ = mapped
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    made = api.ok(me, "", SERVICE)
    api.ok(me, f"/{made['id']}/tests", TEST)
    api.ok(me, "", {**SERVICE, "name": "Antiguo", "ended_on": day(-1)})
    report = client.get(f"/api/v1/orgs/{org}/report", headers=auth(me)).json()
    assert report["done"]["continuity_tests"] == 1
    assert {i["kind"] for i in report["due"]} == {"continuity_unapproved"}
    dossier = client.get(base(org, framework) + "/dossier", headers=auth(me)).json()
    [listed] = dossier["routines"]["continuity"]
    assert (listed["name"], listed["last_test"]["recovery_minutes"]) == (SERVICE["name"], 600)
    pending = dossier["summary"]["routines"]
    assert [
        pending[k]
        for k in (
            "continuity_unapproved",
            "continuity_reviews_due",
            "continuity_untested",
            "continuity_tests_due",
        )
    ] == [1, 0, 0, 0]


@pytest.mark.parametrize(
    "table",
    [
        "continuity_services",
        "continuity_service_versions",
        "continuity_approvals",
        "continuity_tests",
    ],
)
def test_the_app_role_cannot_rewrite_history(superuser: Engine, table: str) -> None:
    with superuser.connect() as conn:
        allowed = conn.scalar(
            text("SELECT has_table_privilege('atesta_app', :t, 'UPDATE, DELETE')"), {"t": table}
        )
    assert allowed is False
