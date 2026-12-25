"""External audits (external-audits spec), on real PostgreSQL with RLS."""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.api import due_items
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_audit_rehearsals import TODAY, Org, day
from .test_audit_rehearsals import org as org
from .test_audit_rehearsals import pack as pack
from .test_governance import MEETING, Api
from .test_internal_audits import FINDING, PLAN, REPORT
from .test_members import events, org_with
from .test_notify_daily import in_org
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_risk_analysis import SAFE
from .test_routines_b import clock_pack as clock_pack

EXTERNAL = {**PLAN, "title": "Seguimiento", "kind": "surveillance", "planned_on": day(100)}
RESULT = {"finished_on": day(0), "auditor": "Entidad Ejemplo", "conclusion": "Se mantiene."}


def plan(org: Org, **over: Any) -> str:
    body = {**EXTERNAL, "frameworks": [org.pack], **over}
    return f"/internal-audits/{org.ok('/internal-audits', body)['id']}"


def backdate(superuser: Engine, one: str, days: int) -> None:
    """The audit as if it had been planned earlier: its steps keep their full distance."""
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE internal_audits SET created_at = now() - :d * interval '1 day'"
                 " WHERE id = :i"),
            {"d": days, "i": one.rsplit("/", 1)[1]},
        )  # fmt: skip


def readiness(org: Org) -> Any:
    found = org.ok("/readiness", method="GET")
    return next(r for r in found if r["key"] == org.pack)


def steps(org: Org, one: str) -> dict[str, Any]:
    return {s["key"]: s for s in org.ok(one + "/preparation", method="GET")["steps"]}


def due(org: Org, sub: str = "") -> set[tuple[str, str, str | None]]:
    items = org.ok("/routines/due", method="GET", sub=sub)
    return {(i["kind"], i["title"], i["due_on"]) for i in items}


def finding(org: Org, one: str, **over: Any) -> str:
    out = org.ok(one + "/findings", {**FINDING, **over})
    return f"{one}/findings/{out['findings'][-1]['id']}"


def state(org: Org, path: str) -> str:
    one, _, key = path.rpartition("/findings/")
    found = org.ok(one, method="GET")["findings"]
    return str(next(f["state"] for f in found if f["id"] == key))


def close(org: Org, path: str, **over: Any) -> str:
    one, _, key = path.rpartition("/findings/")
    found = next(f for f in org.ok(one, method="GET")["findings"] if f["id"] == key)
    action = f"/frameworks/{org.pack}/corrective-actions/{found['action']['id']}"
    org.ok(action + "/close", {"outcome": "done", "note": "Hecho", **over})
    return action


@pytest.fixture
def other_pack(clock_pack: str, superuser: Engine) -> Iterator[str]:
    """A second framework, which asks for internal audits too."""
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO requirements (framework_key, code, title_es, source)"
                " VALUES (:f, 'R-1', 'Requisito', 'synthetic')"
            ),
            {"f": clock_pack},
        )
        conn.execute(
            text(
                "INSERT INTO mappings (framework_key, requirement_code, control_key, rationale,"
                " source) VALUES (:f, 'R-1', 'ctl.internal_audit_review', 'candidate', 'synthetic')"
            ),
            {"f": clock_pack},
        )
    yield clock_pack
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM mappings WHERE framework_key = :f"), {"f": clock_pack})
        conn.execute(text("DELETE FROM requirements WHERE framework_key = :f"), {"f": clock_pack})


# --- the date ------------------------------------------------------------------------------


def test_the_audit_sets_the_date_of_its_framework(org: Org, superuser: Engine) -> None:
    refused = org.refused("/internal-audits", {**EXTERNAL, "frameworks": []})
    assert refused == (422, "compliance.audit_needs_framework")
    goal = f"/frameworks/{org.pack}/goal"
    org.ok(goal, {"followed": True, "audit_on": day(300)})
    one = plan(org)
    mine = readiness(org)
    assert (mine["audit_on"], mine["audit_id"]) == (day(100), one.rsplit("/", 1)[1])
    taken = (409, "compliance.audit_date_in_register")
    assert org.refused(goal, {"followed": True, "audit_on": day(5)}) == taken
    org.ok(goal, {"followed": False, "audit_on": day(100)})  # leaving it is still possible
    org.ok(goal, {"followed": True, "audit_on": day(100)})

    now = org.ok(one, method="GET")
    keep = {k: EXTERNAL[k] for k in ("title", "scope", "criteria")} | {"frameworks": [org.pack]}
    moved = {**keep, "planned_on": day(120), "version_id": now["version_id"]}
    now = org.ok(one, moved, "PUT")
    assert (now["kind"], readiness(org)["audit_on"]) == ("surveillance", day(120))
    bare = {**moved, "frameworks": [], "version_id": now["version_id"]}
    assert org.send(one, bare, "PUT").json()["detail"]["code"] == "compliance.audit_needs_framework"

    sooner = plan(org, kind="renewal", planned_on=day(60))
    assert readiness(org)["audit_on"] == day(60)  # the soonest of the two
    version = org.ok(sooner, method="GET")["version_id"]
    stop = {**keep, "planned_on": day(60), "cancelled_reason": "Cambio", "version_id": version}
    org.ok(sooner, stop, "PUT")
    assert readiness(org)["audit_on"] == day(120)
    org.ok(one + "/conclude", RESULT)
    mine = readiness(org)
    assert (mine["audit_on"], mine["audit_id"]) == (None, None)
    for verb, count in (("created", 2), ("updated", 2), ("concluded", 1)):
        assert events(superuser, org.id, f"external_audit.{verb}") == count
        assert events(superuser, org.id, f"internal_audit.{verb}") == 0


def test_finishing_one_plans_the_next(org: Org, superuser: Engine) -> None:
    one = plan(org, planned_on=day(0))
    for over in (
        {"certificate_until": day(0)},
        {"answers_due_on": day(-1)},
        {"next_audit": {"kind": "surveillance", "title": "x", "planned_on": day(-1)}},
        {"next_audit": {"kind": "internal", "title": "x", "planned_on": day(300)}},
    ):
        assert org.send(one + "/conclude", {**RESULT, **over}).status_code == 422, over
    following = {"kind": "renewal", "title": "Renovación", "planned_on": day(360)}
    dates = {"answers_due_on": day(40), "certificate_until": day(700)}
    out = org.ok(one + "/conclude", {**RESULT, **dates, "next_audit": following})
    assert {k: out["report"][k] for k in dates} == dates
    ahead = org.ok("/internal-audits", method="GET")[0]
    assert (ahead["kind"], ahead["title"]) == ("renewal", "Renovación")
    assert (ahead["scope"], ahead["frameworks"]) == (EXTERNAL["scope"], [org.pack])
    assert readiness(org)["audit_on"] == day(360)
    with superuser.connect() as conn:
        written = conn.scalar(
            text("SELECT count(*) FROM evidence_statements WHERE organization_id = :o"),
            {"o": org.id},
        )
    assert written == 0  # it is not the internal audit a framework asks for
    dossier = org.ok(f"/frameworks/{org.pack}/dossier", method="GET")
    assert dossier["routines"]["audits"] == []


def test_an_internal_audit_takes_nothing_of_an_external_one(org: Org) -> None:
    one = f"/internal-audits/{org.ok('/internal-audits', PLAN)['id']}"
    bare = {**REPORT, "independence": " "}
    assert org.refused(one + "/conclude", bare) == (422, "compliance.audit_needs_independence")
    dated = {**REPORT, "certificate_until": day(300)}
    assert org.refused(one + "/conclude", dated) == (422, "compliance.audit_not_external")
    ahead = (409, "compliance.audit_not_ahead")
    response = org.send(one + "/preparation", method="GET")
    assert (response.status_code, response.json()["detail"]["code"]) == ahead


# --- nonconformities -----------------------------------------------------------------------


def test_a_nonconformity_is_followed_until_it_is_closed(org: Org, superuser: Engine) -> None:
    one = plan(org, planned_on=day(0))
    path = finding(org, one)
    seen = finding(org, one, kind="observation")
    org.ok(one + "/conclude", {**RESULT, "answers_due_on": day(42)})
    assert state(org, path) == "unanswered"
    assert ("audit_finding", FINDING["title"], day(42)) in due(org)
    nothing = (409, "compliance.audit_finding_no_followup")
    assert org.refused(seen + "/cause", {"cause": "x"}) == nothing

    org.ok(path + "/action", {"framework_key": org.pack})
    assert state(org, path) == "unanswered"  # the certifier asks for the cause too
    org.ok(path + "/cause", {"cause": "Nadie avisa"})
    out = org.ok(path + "/cause", {"cause": "RR. HH. no avisa de las bajas"})
    notes = [f["note"] for f in out["findings"][0]["followups"]]
    assert notes == ["RR. HH. no avisa de las bajas", "Nadie avisa"]
    assert (state(org, path), out["without_action"], out["not_closed"]) == ("correcting", 0, 1)
    early = {"worked": True, "note": "Revisado"}
    not_yet = (409, "compliance.audit_finding_not_to_check")
    assert org.refused(path + "/check", early) == not_yet

    close(org, path)
    assert state(org, path) == "to_check"
    assert ("audit_finding_check", FINDING["title"], None) in due(org)
    org.ok(path + "/check", {"worked": False, "note": "Sigue una cuenta"})
    assert state(org, path) == "correcting"  # the same action, open again
    action = close(org, path)
    org.ok(path + "/check", {"worked": True, "note": "Diez bajas, diez cuentas cerradas"})
    assert state(org, path) == "closed"
    assert not {k for k, _, _ in due(org)} & {"audit_finding", "audit_finding_check"}
    org.ok(action + "/reopen", {"note": "Ha vuelto a pasar"})
    assert state(org, path) == "correcting"
    close(org, path, outcome="dropped")
    assert state(org, path) == "dropped"
    assert events(superuser, org.id, "external_audit.finding_cause") == 2
    assert events(superuser, org.id, "external_audit.finding_checked") == 2
    with superuser.connect() as conn:
        kept = conn.scalars(
            text("SELECT metadata::text FROM audit_events WHERE organization_id = :o"),
            {"o": org.id},
        ).all()
    assert not any("avisa" in k or "cuenta" in k or "Seguimiento" in k for k in kept)


def test_an_internal_nonconformity_needs_no_cause(org: Org) -> None:
    one = f"/internal-audits/{org.ok('/internal-audits', PLAN)['id']}"
    path = finding(org, one)
    org.ok(path + "/action", {"framework_key": org.pack})
    assert state(org, path) == "correcting"
    org.ok(path + "/cause", {"cause": "Falta un aviso"})
    close(org, path)
    org.ok(one + "/conclude", REPORT)
    assert ("audit_finding_check", FINDING["title"], None) in due(org)


# --- preparation ---------------------------------------------------------------------------


def test_each_step_is_done_when_the_records_say_so(org: Org, superuser: Engine) -> None:
    one = plan(org)
    backdate(superuser, one, 30)
    before = steps(org, one)
    weeks = {
        "nonconformities": 8,
        "internal_audit": 8,
        "risk_analysis": 8,
        "measures": 6,
        "rehearsal": 6,
        "management_review": 4,
        "falls_due": 2,
    }
    assert {k: s["by"] for k, s in before.items()} == {
        k: day(100 - 7 * n) for k, n in weeks.items()
    }
    done = {k for k, s in before.items() if s["done"]}
    assert done == {"nonconformities", "falls_due"}
    assert before["internal_audit"]["frameworks"] == [org.pack]
    assert before["measures"]["count"] == readiness(org)["total"]

    internal = f"/internal-audits/{org.ok('/internal-audits', PLAN)['id']}"
    assert steps(org, one)["internal_audit"]["planned_on"] == PLAN["planned_on"]
    assert steps(org, one)["falls_due"]["count"] == 1  # the internal audit, before this one
    path = finding(org, internal)
    org.ok(internal + "/conclude", REPORT)
    after = steps(org, one)
    assert after["internal_audit"]["done"] is True
    assert (after["nonconformities"]["done"], after["nonconformities"]["count"]) == (False, 1)
    org.ok(path + "/action", {"framework_key": org.pack})
    close(org, path)
    org.ok(path + "/check", {"worked": True, "note": "Revisado"})
    assert steps(org, one)["nonconformities"]["done"] is True

    api = Api(org.client, org.id, org.me)
    review = api.ok("POST", "/meetings", {**MEETING, "kind": "management_review"})
    assert steps(org, one)["management_review"]["planned_on"] == day(0)
    path = f"/meetings/{review['id']}"
    api.ok("POST", path + "/approve", api.approval(path))
    assert steps(org, one)["management_review"]["done"] is True

    rehearsal = org.rehearse(5)
    left = steps(org, one)["rehearsal"]
    assert (left["done"], left["frameworks"]) == (False, [])
    assert left["count"] == len(rehearsal["questions"]) > 0
    for q in rehearsal["questions"]:
        answer = f"/audit-rehearsals/{rehearsal['id']}/questions/{q['id']}/answer"
        org.ok(answer, {"answer": "shown"})
    assert steps(org, one)["rehearsal"]["done"] is True


@pytest.mark.parametrize(("review_in", "in_force"), [(90, False), (110, True)])
def test_the_risk_analysis_is_in_force_on_the_day(org: Org, review_in: int, in_force: bool) -> None:
    one = plan(org)
    made = org.ok("/risk-analyses", {"title": "Análisis", "scope": "Sede"})
    risk = f"/risk-analyses/{made['id']}"
    asset = org.ok(risk + "/assets", {"name": "Portal", "asset_type": "S", "values": {"D": "A"}})
    threat = {
        "asset_id": asset["asset_rows"][0]["asset_id"],
        "threat": "A.24",
        "likelihood": "A",
        "degradation": {"D": "100"},
        "revision": None,
        **SAFE,
    }
    now = org.ok(risk + "/threats", threat)
    accepted = {
        "approver_name": "Marta Ruiz",
        "accepted_on": day(0),
        "review_on": day(review_in),
        "version": now["version"],
    }
    org.ok(risk + "/acceptance", accepted)
    found = steps(org, one)["risk_analysis"]
    assert (found["done"], found["planned_on"]) == (in_force, day(review_in))


def test_steps_follow_what_the_framework_asks_for(org: Org, superuser: Engine) -> None:
    with superuser.begin() as conn:
        conn.execute(
            text(
                "DELETE FROM mappings WHERE framework_key = :f AND control_key IN"
                " ('ctl.internal_audit_review', 'ctl.risk_analysis', 'ctl.security_governance')"
            ),
            {"f": org.pack},
        )
    assert set(steps(org, plan(org))) == {"nonconformities", "measures", "rehearsal", "falls_due"}


def test_what_changed_and_what_there_is_to_show(org: Org, superuser: Engine) -> None:
    org.declare("doc.1", implementation="not_implemented")
    org.declare("doc.2")
    with superuser.begin() as conn:  # both declared before the last audit
        conn.execute(
            text(
                "UPDATE requirement_assessments SET recorded_at = now() - interval '400 days'"
                " WHERE organization_id = :o"
            ),
            {"o": org.id},
        )
    old = plan(org, planned_on=day(-360), title="La anterior")
    org.ok(old + "/conclude", {**RESULT, "finished_on": day(-360)})
    one = plan(org, planned_on=day(5))
    first = org.ok(one + "/preparation", method="GET")
    assert (first["since"], first["previous"]["title"]) == (day(-360), "La anterior")
    assert (first["changed"], first["first_assessed"], first["new"]) == ([], 0, [])
    asked = {s["key"]: (s["count"], s["last_on"]) for s in first["shown"]}
    assert asked["training"] == (0, None)  # asked for, and nothing recorded
    assert "incidents" not in asked and "corrective_actions" not in asked

    org.declare("doc.1", implementation="implemented")
    org.declare("doc.3")
    review = org.ok(
        "/access-reviews",
        {"title": "Marzo", "system": "Directorio", "accounts": [{"account": "ana"}]},
    )
    entry = org.ok(f"/access-reviews/{review['id']}", method="GET")["entries"][0]["id"]
    decided = {"entry_id": entry, "decision": "keep"}
    org.ok(f"/access-reviews/{review['id']}/decisions", decided)
    org.ok(f"/access-reviews/{review['id']}/close")
    after = org.ok(one + "/preparation", method="GET")
    [change] = after["changed"]
    assert (change["code"], change["before"], change["now"]) == (
        "doc.1",
        "not_implemented",
        "implemented",
    )
    assert after["first_assessed"] == 1
    shown = {s["key"]: (s["count"], s["months"], s["last_on"]) for s in after["shown"]}
    assert shown["access_reviews"] == (1, 1, day(0))


def test_with_no_earlier_audit_the_cycle_is_a_year(org: Org) -> None:
    found = org.ok(plan(org) + "/preparation", method="GET")
    planned = TODAY + timedelta(days=100)
    assert found["previous"] is None
    assert found["since"][:7] == f"{planned.year - 1}-{planned.month:02}"


def test_each_framework_has_its_own_cycle(org: Org, other_pack: str) -> None:
    """An audit of two frameworks, each last audited on its own day."""
    for key, ago in ((org.pack, -330), (other_pack, -30)):
        old = plan(org, planned_on=day(ago), frameworks=[key])
        org.ok(old + "/conclude", {**RESULT, "finished_on": day(ago)})
    made = org.ok("/internal-audits", {**PLAN, "frameworks": [org.pack], "planned_on": day(-150)})
    org.ok(f"/internal-audits/{made['id']}/conclude", {**REPORT, "finished_on": day(-150)})
    one = plan(org, frameworks=[org.pack, other_pack])
    assert org.ok(one + "/preparation", method="GET")["since"] == day(-330)
    assert steps(org, one)["internal_audit"]["frameworks"] == [other_pack]


def test_a_plan_for_one_framework_does_not_hide_the_other(org: Org, other_pack: str) -> None:
    one = plan(org, frameworks=[org.pack, other_pack], planned_on=day(20))
    org.ok("/internal-audits", {**PLAN, "frameworks": [org.pack], "planned_on": day(8)})
    found = steps(org, one)["internal_audit"]
    assert (set(found["frameworks"]), found["planned_on"]) == ({org.pack, other_pack}, None)
    org.ok("/internal-audits", {**PLAN, "frameworks": [other_pack], "planned_on": day(9)})
    assert steps(org, one)["internal_audit"]["planned_on"] == day(9)


def test_only_frameworks_that_ask_for_an_internal_audit_wait_for_one(
    org: Org, clock_pack: str
) -> None:
    one = plan(org, frameworks=[org.pack, clock_pack])  # the second maps nothing to it
    assert steps(org, one)["internal_audit"]["frameworks"] == [org.pack]
    made = org.ok("/internal-audits", {**PLAN, "frameworks": [org.pack], "planned_on": day(0)})
    org.ok(f"/internal-audits/{made['id']}/conclude", {**REPORT, "finished_on": day(0)})
    assert steps(org, one)["internal_audit"]["done"] is True


def test_a_first_audit_far_ahead_counts_what_is_done_today(org: Org) -> None:
    one = plan(org, planned_on=day(430))
    assert org.ok(one + "/preparation", method="GET")["since"] == day(-1)
    made = org.ok("/internal-audits", {**PLAN, "frameworks": [org.pack], "planned_on": day(0)})
    org.ok(f"/internal-audits/{made['id']}/conclude", {**REPORT, "finished_on": day(0)})
    assert steps(org, one)["internal_audit"]["done"] is True


@pytest.mark.parametrize("early", ["0001-01-01", "0001-12-31", "1999-12-31"])
def test_a_date_of_another_age_is_refused(org: Org, early: str) -> None:
    """The cycle counts a year back from it, for everything that falls due."""
    one = plan(org, planned_on=day(0))
    body = {**EXTERNAL, "frameworks": [org.pack], "planned_on": early}
    version = org.ok(one, method="GET")["version_id"]
    keep = {k: body[k] for k in ("title", "scope", "criteria", "frameworks", "planned_on")}
    following = {"kind": "renewal", "title": "x", "planned_on": early}
    for path, sent, method in (
        ("/internal-audits", body, "POST"),
        (one, {**keep, "version_id": version}, "PUT"),
        (one + "/conclude", {**RESULT, "finished_on": early}, "POST"),
        (one + "/conclude", {**RESULT, "next_audit": following}, "POST"),
    ):
        assert org.send(path, sent, method).status_code == 422, path
    assert ("external_audit", EXTERNAL["title"], day(0)) in due(org)


def test_a_cancelled_audit_no_longer_touches_the_date(org: Org) -> None:
    one = plan(org)
    body = {k: EXTERNAL[k] for k in ("title", "scope", "criteria", "planned_on")}
    body |= {"frameworks": [org.pack], "cancelled_reason": "Cambio"}
    version = org.ok(one, method="GET")["version_id"]
    version = org.ok(one, {**body, "version_id": version}, "PUT")["version_id"]
    org.ok(f"/frameworks/{org.pack}/goal", {"followed": True, "audit_on": day(200)})
    version = org.ok(one, {**body, "title": "Otro", "version_id": version}, "PUT")["version_id"]
    assert readiness(org)["audit_on"] == day(200)
    org.ok(one, {**body, "cancelled_reason": "", "version_id": version}, "PUT")
    assert readiness(org)["audit_on"] == day(100)  # it stands again


def test_a_renewal_without_its_date_ends_the_earlier_certificate(org: Org) -> None:
    def certificates() -> list[str | None]:
        return [on for kind, _, on in due(org) if kind == "audit_certificate"]

    first = plan(org, kind="certification", planned_on=day(-300))
    until = {"finished_on": day(-300), "certificate_until": day(10)}
    org.ok(first + "/conclude", {**RESULT, **until})
    watched = plan(org, planned_on=day(-100))
    org.ok(watched + "/conclude", {**RESULT, "finished_on": day(-100)})
    assert certificates() == [day(10)]  # a surveillance leaves the certificate as it was
    org.ok(plan(org, kind="renewal", planned_on=day(0)) + "/conclude", RESULT)
    assert certificates() == []


def test_a_review_of_another_cycle_is_no_plan(org: Org) -> None:
    old = plan(org, planned_on=day(-100))
    org.ok(old + "/conclude", {**RESULT, "finished_on": day(-100)})
    org.ok("/meetings", {**MEETING, "kind": "management_review", "held_on": day(-200)})
    found = steps(org, plan(org))["management_review"]
    assert (found["done"], found["planned_on"]) == (False, None)


def test_tasks_and_actions_fall_due_too_and_only_corrections_are_shown(org: Org) -> None:
    one = plan(org)
    org.ok("/tasks", {"title": "Pedir el informe", "detail": "", "due_on": day(3)})
    base = f"/frameworks/{org.pack}/corrective-actions"
    actions = [org.ok(base, {"title": f"A{n}", "due_on": day(5)})["id"] for n in range(3)]
    assert steps(org, one)["falls_due"]["count"] == 4
    org.ok(f"{base}/{actions[0]}/close", {"outcome": "done", "note": "Hecho"})
    org.ok(f"{base}/{actions[1]}/close", {"outcome": "dropped", "note": "No procede"})
    shown = org.ok(one + "/preparation", method="GET")["shown"]
    [mine] = [s for s in shown if s["key"] == "corrective_actions"]
    assert (mine["count"], mine["months"], mine["last_on"]) == (1, 1, day(0))


def test_two_audits_planned_at_once_leave_the_soonest_date(org: Org) -> None:
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda n: plan(org, planned_on=day(n)), (60, 100, 140, 80)))
    mine = readiness(org)
    assert mine["audit_on"] == day(60)


# --- what falls due ------------------------------------------------------------------------


def test_steps_and_the_next_audit_fall_due(
    org: Org, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    one = plan(org, planned_on=day(70))
    backdate(superuser, one, 30)
    found = {(k, t.split(" (")[0], d) for k, t, d in due(org)}
    assert found == {
        ("audit_step", "Finish an internal audit", day(14)),
        ("audit_step", "Rehearse the audit", day(28)),
    }  # the management review is due in 42 days, and the audit in 70
    planned = {i["kind"] for i in org.ok("/plan", method="GET")["items"]}
    assert {"external_audit", "audit_step"} <= planned
    with in_org(db_commit, org.id) as session:
        digest = due_items(session, uuid.UUID(org.id), frozenset({TODAY + timedelta(days=14)}))
    assert [(i.kind, i.path) for i in digest] == [
        ("audit_step", f"/app/audit?org={org.id}&id={one.rsplit('/', 1)[1]}")
    ]
    org.ok("/internal-audits", {**PLAN, "planned_on": day(20)})  # planned in time: no reminder
    assert "Finish an internal audit" not in {t.split(" (")[0] for _, t, _ in due(org)}

    org.ok(one + "/conclude", {**RESULT, "certificate_until": day(20)})
    left = {i for i in due(org) if i[0] != "internal_audit"}
    assert left == {
        ("audit_next", "Seguimiento", None),
        ("audit_certificate", "Seguimiento", day(20)),
    }
    plan(org, planned_on=day(300))
    assert "audit_next" not in {k for k, _, _ in due(org)}


# --- who -----------------------------------------------------------------------------------


def test_who_may_do_what(client: TestClient, superuser: Engine, pack: str) -> None:
    made, subs = org_with(client, superuser, ana="member")
    org, ana = Org(client, made, subs["owner"], pack), subs["ana"]
    auditor = _add(superuser, client, made, "auditor", _future())
    one = plan(org, planned_on=day(20))
    path = finding(org, one)
    assert org.send(one + "/preparation", method="GET", sub=ana).status_code == 200
    assert org.send(one + "/preparation", method="GET", sub=auditor).status_code == 403
    assert "audit_step" in {k for k, _, _ in due(org, ana)}
    assert "audit_step" not in {k for k, _, _ in due(org, auditor)}
    assert org.send(path + "/cause", {"cause": "x"}, sub=auditor).status_code == 403
    assert org.send(path + "/cause", {"cause": "x"}, sub=ana).status_code == 201
    checked = {"worked": True, "note": "x"}
    assert org.send(path + "/check", checked, sub=ana).status_code == 403

    other, others = org_with(client, superuser)
    theirs = Org(client, other, others["owner"], pack)
    gone = (404, "compliance.audit_not_found")
    assert theirs.refused(path + "/cause", {"cause": "x"}) == gone
    assert theirs.refused(path + "/check", checked) == gone
    assert theirs.send(one + "/preparation", method="GET").status_code == 404
    assert client.get(org.url + one + "/preparation", headers=auth(theirs.me)).status_code != 200


def test_the_app_role_cannot_rewrite_the_follow_up(superuser: Engine) -> None:
    with superuser.connect() as conn:
        allowed = conn.scalar(
            text(
                "SELECT has_table_privilege('atesta_app', 'internal_audit_followups',"
                " 'UPDATE, DELETE')"
            )
        )
    assert allowed is False
