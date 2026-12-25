"""A failure proposes its task (linked-records spec, #734), on real PostgreSQL with RLS."""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.api import due_items
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_continuity import SERVICE, TEST, Continuity
from .test_continuity import day as day_of
from .test_dossier import mapped as mapped
from .test_members import events, org_with
from .test_notify_events import in_org
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future, uid
from .test_requirement_register import pack as pack
from .test_work_plan import SOON, Work

NOT_APPLICABLE = """
    INSERT INTO requirement_assessments (id, organization_id, framework_key, requirement_code,
      applicability, implementation, regularly_reviewed, recorded_by)
    SELECT gen_random_uuid(), :o, framework_key, requirement_code, 'not_applicable',
      'not_implemented', false, :u
    FROM mappings WHERE framework_key = :f AND control_key = :c"""


@pytest.fixture
def scanned(superuser: Engine, mapped: tuple[str, str]) -> Iterator[tuple[str, str, str]]:
    """A framework, its control, and the check that decides the control."""
    check = f"check_{uuid.uuid4().hex[:10]}"
    with superuser.begin() as conn:
        conn.execute(text("UPDATE controls SET manual = false WHERE key = :k"), {"k": mapped[1]})
        conn.execute(
            text(
                "INSERT INTO checks (engine, check_id, engine_version)"
                " VALUES ('prowler', :c, '5.52.0')"
            ),
            {"c": check},
        )
        conn.execute(
            text(
                "INSERT INTO control_checks (control_key, engine, check_id)"
                " VALUES (:k, 'prowler', :c)"
            ),
            {"k": mapped[1], "c": check},
        )
    yield (*mapped, check)
    with superuser.begin() as conn:
        for statement in (
            "DELETE FROM scan_check_results WHERE check_id = :c",
            "DELETE FROM control_checks WHERE check_id = :c",
            "DELETE FROM checks WHERE check_id = :c",
        ):
            conn.execute(text(statement), {"c": check})


def scan(
    superuser: Engine, org: str, check: str, status: str, connection: uuid.UUID, **ago: float
) -> str:
    """A scan of the connection, read some time ago (now unless said)."""
    one, at = str(uuid.uuid4()), datetime.now(UTC) - timedelta(**ago)
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO scans (id, organization_id, connection_id, provider, trigger, status,"
                " engine, engine_version, ingested_at) VALUES (:id, :org, :connection, 'm365',"
                " 'user', 'succeeded', 'prowler', '5.52.0', :at)"
            ),
            {"id": one, "org": org, "connection": connection, "at": at},
        )
        conn.execute(
            text(
                "INSERT INTO scan_check_results (organization_id, scan_id, engine, check_id,"
                " status, reason) VALUES (:org, :scan, 'prowler', :check, :status, :reason)"
            ),
            {
                "org": org,
                "scan": one,
                "check": check,
                "status": status,
                "reason": "no_findings" if status == "not_evaluated" else None,
            },
        )
    return one


def worsen(superuser: Engine, org: str, control: str, scan_id: str) -> None:
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO control_regressions (id, organization_id, control_key, scan_id)"
                " VALUES (gen_random_uuid(), :o, :c, :s)"
            ),
            {"o": org, "c": control, "s": scan_id},
        )


def proposals(work: Work, sub: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = work.get(sub, "/task-proposals")
    return found


def test_a_failing_control_becomes_a_task_once_a_person_accepts_it(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    scanned: tuple[str, str, str],
) -> None:
    pack, control, check = scanned
    org, subs = org_with(client, superuser, ana="member")
    work, connection = Work(client, org), uuid.uuid4()
    assert proposals(work, subs["ana"]) == []
    scan(superuser, org, check, "fail", connection, hours=1)
    [one] = proposals(work, subs["ana"])
    assert (one["kind"], one["control_key"], one["title_en"]) == ("control", control, "Policy")
    assert (one["framework_key"], one["requirement_code"]) == (pack, "m.cat")
    assert (one["worsened"], one["again"]) == (False, False)
    assert work.get(subs["ana"], "/tasks") == []  # proposing creates nothing
    body = {"control_key": control, "title": "Activar MFA", "detail": "Todos", "due_on": SOON}
    made = work.post(subs["ana"], "/task-proposals", body)
    assert (made["title"], made["due_on"], made["status"]) == ("Activar MFA", SOON, "open")
    assert proposals(work, subs["ana"]) == []
    assert work.post(subs["owner"], "/task-proposals", body, 409)["code"] == (
        "compliance.failure_not_proposed"
    )
    task = work.get(subs["ana"], f"/tasks/{made['id']}")
    assert (task["control_key"], task["control_title_en"]) == (control, "Policy")
    assert task["control_now"] == "fails"
    assert (task["control_framework_key"], task["control_requirement_code"]) == (pack, "m.cat")
    assert task["framework_key"] is None
    # It corrects something, so it counts with the corrective actions.
    assert work.plan(subs["ana"])["Activar MFA"]["kind"] == "corrective_action"
    with in_org(db_commit, org) as session:
        dues = due_items(session, uuid.UUID(org), frozenset({date.fromisoformat(SOON)}))
    assert [d.kind for d in dues if d.title_es == "Activar MFA"] == ["corrective_action"]
    with superuser.connect() as conn:
        [metadata] = conn.scalars(
            text(
                "SELECT metadata FROM audit_events WHERE organization_id = :o"
                " AND action = 'corrective_action.created'"
            ),
            {"o": org},
        )
    assert metadata["control"] == control
    assert "MFA" not in str(metadata)
    # The control passes: the task says so and stays open until a person closes it.
    scan(superuser, org, check, "pass", connection)
    task = work.get(subs["ana"], f"/tasks/{made['id']}")
    assert (task["control_now"], task["status"]) == ("passes", "open")


def test_a_task_done_is_proposed_again_only_if_a_later_scan_still_fails(
    client: TestClient, superuser: Engine, scanned: tuple[str, str, str]
) -> None:
    _, control, check = scanned
    org, subs = org_with(client, superuser)
    work, me, connection = Work(client, org), subs["owner"], uuid.uuid4()
    scan(superuser, org, check, "fail", connection, hours=1)
    body = {"control_key": control, "title": "Activar MFA"}
    made = work.post(me, "/task-proposals", body)
    one = f"/tasks/{made['id']}"
    work.post(me, one + "/close", {"outcome": "done", "note": "Hecho"})
    assert proposals(work, me) == []  # no scan has looked since
    scan(superuser, org, check, "fail", connection)
    assert [p["again"] for p in proposals(work, me)] == [True]
    second = work.post(me, "/task-proposals", body)
    # The first cannot come back while the second is open.
    assert work.post(me, one + "/reopen", {"note": "Falta"}, 409)["code"] == (
        "compliance.failure_has_task"
    )
    work.post(me, f"/tasks/{second['id']}/close", {"outcome": "done", "note": "Hecho"})
    assert work.post(me, one + "/reopen", {"note": "Falta"})["status"] == "open"


def test_a_scan_that_could_not_look_does_not_renew_a_failure(
    client: TestClient, superuser: Engine, scanned: tuple[str, str, str]
) -> None:
    _, control, check = scanned
    org, subs = org_with(client, superuser)
    work, me, connection = Work(client, org), subs["owner"], uuid.uuid4()
    scan(superuser, org, check, "fail", connection, hours=1)
    made = work.post(me, "/task-proposals", {"control_key": control, "title": "Activar MFA"})
    work.post(me, f"/tasks/{made['id']}/close", {"outcome": "done", "note": "Hecho"})
    scan(superuser, org, check, "not_evaluated", connection)
    assert proposals(work, me) == []


def test_a_control_of_measures_that_do_not_apply_is_not_proposed(
    client: TestClient, superuser: Engine, scanned: tuple[str, str, str]
) -> None:
    pack, control, check = scanned
    org, subs = org_with(client, superuser)
    work, me = Work(client, org), subs["owner"]
    failed = scan(superuser, org, check, "fail", uuid.uuid4())
    assert len(proposals(work, me)) == 1
    with superuser.begin() as conn:
        conn.execute(
            text(NOT_APPLICABLE), {"o": org, "f": pack, "c": control, "u": uid(client, me)}
        )
    assert proposals(work, me) == []
    worsen(superuser, org, control, failed)  # what got worse is always said
    assert len(proposals(work, me)) == 1


def test_a_dismissal_keeps_its_reason_and_lasts_until_the_control_gets_worse(
    client: TestClient, superuser: Engine, scanned: tuple[str, str, str]
) -> None:
    _, control, check = scanned
    org, subs = org_with(client, superuser, ana="member")
    work, ana, connection = Work(client, org), subs["ana"], uuid.uuid4()
    scan(superuser, org, check, "fail", connection, hours=1)
    path, body = "/task-proposals/dismissals", {"control_key": control, "title": "Política"}
    work.post(ana, path, {**body, "note": " "}, 422)
    gone = work.post(ana, path, {**body, "note": "Riesgo aceptado"})
    assert (gone["status"], gone["history"][0]["note"]) == ("dropped", "Riesgo aceptado")
    later = scan(superuser, org, check, "fail", connection)
    assert proposals(work, ana) == []
    worsen(superuser, org, control, later)
    [one] = proposals(work, ana)
    assert (one["worsened"], one["again"]) == (True, True)


def test_a_test_that_did_not_work_is_proposed_once(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    work, api, me = Work(client, org), Continuity(client, org), subs["owner"]
    service = api.ok(me, "", SERVICE)
    one = f"/{service['id']}"
    api.ok(me, one + "/tests", {**TEST, "outcome": "failed", "tested_on": day_of(-2)})
    api.ok(me, one + "/tests", TEST)  # the last one is what counts
    [found] = proposals(work, me)
    assert (found["title_es"], found["service_id"]) == (SERVICE["name"], service["id"])
    assert (found["outcome"], found["improvements"]) == ("with_problems", TEST["improvements"])
    made = work.post(
        me,
        "/task-proposals",
        {"continuity_test_id": found["continuity_test_id"], "title": "Automatizar"},
    )
    task = work.get(me, f"/tasks/{made['id']}")
    assert (task["service_id"], task["service_name"]) == (service["id"], SERVICE["name"])
    assert (task["control_key"], task["control_now"]) == (None, None)
    work.post(me, f"/tasks/{made['id']}/close", {"outcome": "dropped", "note": "No"})
    assert proposals(work, me) == []
    # A later test that fails is another failure; one that works ends it.
    api.ok(me, one + "/tests", TEST)
    assert len(proposals(work, me)) == 1
    api.ok(me, one + "/tests", {**TEST, "outcome": "worked", "improvements": ""})
    assert proposals(work, me) == []


def test_a_service_that_ended_proposes_nothing(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api, me = Continuity(client, org), subs["owner"]
    one = f"/{api.ok(me, '', SERVICE)['id']}"
    api.ok(me, one + "/tests", TEST)
    api.change(me, one, {**SERVICE, "ended_on": day_of(0)})
    assert proposals(Work(client, org), me) == []


def test_two_people_accepting_at_once_make_one_task(
    client: TestClient, superuser: Engine, scanned: tuple[str, str, str]
) -> None:
    _, control, check = scanned
    org, subs = org_with(client, superuser, ana="member")
    scan(superuser, org, check, "fail", uuid.uuid4(), hours=1)
    url = f"/api/v1/orgs/{org}/task-proposals"
    body = {"control_key": control, "title": "Activar MFA"}
    with ThreadPoolExecutor(2) as pool:
        sent = [
            pool.submit(client.post, url, json=body, headers=auth(subs[who]))
            for who in ("owner", "ana")
        ]
    assert sorted(s.result().status_code for s in sent) == [201, 409]
    assert events(superuser, org, "corrective_action.created") == 1


def test_who_may_and_what_is_proposed(
    client: TestClient, superuser: Engine, scanned: tuple[str, str, str]
) -> None:
    pack, control, check = scanned
    org, subs = org_with(client, superuser)
    other, others = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    work, me, connection = Work(client, org), subs["owner"], uuid.uuid4()
    failing = scan(superuser, org, check, "fail", connection, hours=1)
    work.get(auditor, "/task-proposals", 403)
    body = {"control_key": control, "title": "Activar MFA"}
    work.post(auditor, "/task-proposals", body, 403)
    assert proposals(Work(client, other), others["owner"]) == []
    Work(client, other).post(others["owner"], "/task-proposals", body, 409)
    for wrong in ({}, {"control_key": control, "continuity_test_id": str(uuid.uuid4())}):
        work.post(me, "/task-proposals", {"title": "x", **wrong}, 422)
    # Nobody follows the framework that asks for it: it is proposed only if it got worse.
    goal = client.post(
        f"/api/v1/orgs/{org}/frameworks/{pack}/goal", json={"followed": False}, headers=auth(me)
    )
    assert goal.status_code == 201, goal.text
    assert proposals(work, me) == []
    worsen(superuser, org, control, failing)
    [one] = proposals(work, me)
    assert (one["worsened"], one["framework_key"]) == (True, None)
