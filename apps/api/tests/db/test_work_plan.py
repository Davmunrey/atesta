"""Tasks for people, who is in charge of each record, and the plan (work-plan spec), on real
PostgreSQL with RLS."""

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from atesta_api.modules.compliance.api import due_items
from atesta_api.modules.notifications.api import MemoryMailer, handle_event, send_due_digest
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_corrective_actions import uid
from .test_governance import OBJECTIVE
from .test_members import events, org_with
from .test_notify_events import in_org
from .test_notify_events import mailer as mailer
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base
from .test_requirement_register import pack as pack
from .test_routines_b import clock_pack as clock_pack
from .test_suppliers import PROFILE

TODAY = local_today()
SOON, LATER = (TODAY + timedelta(days=7)).isoformat(), (TODAY + timedelta(days=30)).isoformat()


class Work:
    """The plan's endpoints of one organization."""

    def __init__(self, client: TestClient, org: str) -> None:
        self.client, self.url = client, f"/api/v1/orgs/{org}"

    def post(self, sub: str, path: str, body: dict[str, Any], expect: int = 201) -> Any:
        response = self.client.post(self.url + path, json=body, headers=auth(sub))
        assert response.status_code == expect, response.text
        return response.json() if expect == 201 else response.json()["detail"]

    def get(self, sub: str, path: str, expect: int = 200) -> Any:
        response = self.client.get(self.url + path, headers=auth(sub))
        assert response.status_code == expect, response.text
        return response.json()

    def plan(self, sub: str) -> dict[str, Any]:
        """The plan's items by title."""
        return {i["title_es"]: i for i in self.get(sub, "/plan")["items"]}


def test_a_member_gives_a_task_to_another_who_hands_it_on_and_it_is_closed(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member", leo="member", eva="member")
    work = Work(client, org)
    ana, leo, eva = (uid(client, subs[n]) for n in ("ana", "leo", "eva"))
    made = work.post(
        subs["ana"],
        "/tasks",
        {
            "title": "Pedir el informe de copias",
            "owner_user_id": leo,
            "starts_on": TODAY.isoformat(),
            "due_on": SOON,
        },
    )
    assert (made["starts_on"], made["due_on"], made["created_by"]) == (TODAY.isoformat(), SOON, ana)
    one = f"/tasks/{made['id']}"
    # Leo has it: he hands it on, and moves neither date.
    for wrong in ({"owner_user_id": eva, "due_on": LATER}, {"owner_user_id": None}):
        assert work.post(subs["leo"], one + "/plan", wrong, 403)["code"] == (
            "compliance.action_not_yours"
        )
    handed = work.post(
        subs["leo"], one + "/plan", {"owner_user_id": eva, "note": "Lo lleva sistemas"}
    )
    assert (handed["owner_user_id"], handed["due_on"], handed["starts_on"]) == (
        eva,
        SOON,
        TODAY.isoformat(),
    )
    assert handed["history"][0]["note"] == "Lo lleva sistemas"
    work.post(subs["leo"], one + "/plan", {"owner_user_id": leo}, 403)  # no longer his
    # Ana set it, so she moves the date; Eva closes it.
    moved = work.post(subs["ana"], one + "/plan", {"owner_user_id": eva, "due_on": LATER})
    assert (moved["due_on"], moved["starts_on"]) == (LATER, None)
    done = {"outcome": "done", "note": "Recibido"}
    work.post(subs["leo"], one + "/close", done, 403)
    assert work.post(subs["eva"], one + "/close", done)["status"] == "done"
    work.post(subs["eva"], one + "/reopen", {"note": "x"}, 403)
    assert work.post(subs["ana"], one + "/reopen", {"note": "Falta"})["status"] == "open"
    dropped = {"outcome": "dropped", "note": "Ya no hace falta"}
    assert work.post(subs["ana"], one + "/close", dropped)["status"] == "dropped"
    assert [t["title"] for t in work.get(subs["leo"], "/tasks")] == ["Pedir el informe de copias"]


def test_what_a_task_refuses(client: TestClient, superuser: Engine, pack: str) -> None:
    org, subs = org_with(client, superuser, ana="member")
    other, theirs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    work, owner = Work(client, org), subs["owner"]
    backwards = {"title": "x", "starts_on": LATER, "due_on": SOON}
    assert work.post(owner, "/tasks", backwards, 422)["code"] == "compliance.starts_after_due"
    to_auditor = {"title": "x", "owner_user_id": uid(client, auditor)}
    assert work.post(owner, "/tasks", to_auditor, 422)["code"] == "compliance.owner_not_member"
    work.post(owner, "/tasks", {"title": " "}, 422)
    task = work.post(owner, "/tasks", {"title": "Copias", "starts_on": LATER})
    one = f"/tasks/{task['id']}"
    assert work.post(owner, one + "/plan", {"starts_on": LATER, "due_on": SOON}, 422)["code"] == (
        "compliance.starts_after_due"
    )
    # An auditor neither reads nor writes them; another organization has none of it.
    work.get(auditor, "/tasks", 403)
    work.get(auditor, "/plan", 403)
    work.get(auditor, one, 403)
    work.post(auditor, "/tasks", {"title": "x"}, 403)
    elsewhere = Work(client, other)
    assert elsewhere.get(theirs["owner"], "/tasks") == []
    assert elsewhere.get(theirs["owner"], "/plan")["items"] == []
    elsewhere.get(theirs["owner"], one, 404)
    elsewhere.post(theirs["owner"], one + "/close", {"outcome": "done", "note": "x"}, 404)
    # A task is not a framework's action, nor the other way round.
    action = client.post(
        base(org, pack) + "/corrective-actions", json={"title": "MFA"}, headers=auth(owner)
    ).json()
    work.post(owner, f"/tasks/{action['id']}/close", {"outcome": "done", "note": "x"}, 404)
    assert [t["title"] for t in work.get(owner, "/tasks")] == ["Copias"]
    listed = client.get(base(org, pack) + "/corrective-actions", headers=auth(owner)).json()
    assert [a["title"] for a in listed] == ["MFA"]
    assert work.get(owner, f"/tasks/{action['id']}")["framework_key"] == pack


def test_whoever_has_a_corrective_action_or_a_measure_hands_it_on(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member", leo="member")
    ana, leo = uid(client, subs["ana"]), uid(client, subs["leo"])
    auditor = uid(client, _add(superuser, client, org, "auditor", _future()))
    url = base(org, pack)

    def post(sub: str, path: str, body: dict[str, Any], expect: int = 201) -> Any:
        response = client.post(url + path, json=body, headers=auth(sub))
        assert response.status_code == expect, response.text
        return response.json()

    action = post(
        subs["owner"],
        "/corrective-actions",
        {"title": "MFA", "owner_user_id": ana, "due_on": SOON},
    )
    one = f"/corrective-actions/{action['id']}/plan"
    assert post(subs["ana"], one, {"owner_user_id": leo})["due_on"] == SOON
    post(subs["ana"], one, {"owner_user_id": ana}, 403)
    measure = "/register/m.cat/assignment"
    post(subs["ana"], measure, {"owner_user_id": leo}, 403)
    post(subs["owner"], measure, {"owner_user_id": ana, "due_on": SOON})
    post(subs["ana"], measure, {"owner_user_id": leo, "due_on": LATER}, 403)
    post(subs["ana"], measure, {"owner_user_id": None}, 403)
    post(subs["ana"], measure, {"owner_user_id": auditor}, 422)
    assert post(subs["ana"], measure, {"owner_user_id": leo})["due_on"] == SOON
    post(subs["ana"], measure, {"owner_user_id": ana}, 403)
    # Several at once, each with its own date; one that is not theirs stops them all.
    several = {"requirement_codes": ["m.cat", "m.dim"]}
    post(subs["leo"], "/assignments", {**several, "owner_user_id": ana}, 403)
    post(subs["owner"], "/register/m.dim/assignment", {"owner_user_id": leo, "due_on": LATER})
    assert post(subs["leo"], "/assignments", {**several, "owner_user_id": ana})["assigned"] == 2
    given = {
        i["code"]: (i["owner_user_id"], i["due_on"])
        for i in Work(client, org).get(subs["ana"], "/plan")["items"]
        if i["kind"] == "measure"
    }
    assert given == {"m.cat": (ana, SOON), "m.dim": (ana, LATER)}


def test_who_is_in_charge_of_a_record_gets_what_falls_due_on_it(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    mailer: MemoryMailer,
) -> None:
    org, subs = org_with(client, superuser, ana="member", leo="member")
    work = Work(client, org)
    ana, leo = uid(client, subs["ana"]), uid(client, subs["leo"])
    review = work.post(
        subs["owner"],
        "/access-reviews",
        {"title": "Accesos Q1", "system": "ERP", "due_on": SOON, "accounts": [{"account": "a@b"}]},
    )
    charge = {"kind": "access_review", "record_id": review["id"], "owner_user_id": ana}
    work.post(subs["ana"], "/record-owners", charge, 403)
    work.post(subs["owner"], "/record-owners", charge)
    assert work.plan(subs["owner"])["Accesos Q1"]["owner_user_id"] == ana
    with in_org(db_commit, org) as session:
        items = due_items(session, uuid.UUID(org), frozenset({date.fromisoformat(SOON)}))
        send_due_digest(session, uuid.UUID(org), items, now=datetime.now(UTC))
    told = {m.to for m in mailer.sent}
    assert len(told) == 2  # the owner and Ana; Leo has nothing
    # Ana hands it on and no longer decides; the owner clears it.
    work.post(subs["ana"], "/record-owners", {**charge, "owner_user_id": None}, 403)
    work.post(subs["ana"], "/record-owners", {**charge, "owner_user_id": leo})
    work.post(subs["ana"], "/record-owners", charge, 403)
    work.post(subs["owner"], "/record-owners", {**charge, "owner_user_id": None})
    assert work.plan(subs["owner"])["Accesos Q1"]["owner_user_id"] is None
    assert events(superuser, org, "record.owner_set") == 3
    missing = {**charge, "record_id": str(uuid.uuid4())}
    assert work.post(subs["owner"], "/record-owners", missing, 404)["code"] == (
        "compliance.record_not_found"
    )
    other, theirs = org_with(client, superuser)
    Work(client, other).post(
        theirs["owner"], "/record-owners", {**charge, "owner_user_id": None}, 404
    )


def test_who_is_in_charge_of_a_training_or_a_review_is_told_before_its_date(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    mailer: MemoryMailer,
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    work, ana = Work(client, org), uid(client, subs["ana"])
    campaign = {"title": "Phishing", "material_url": "https://example.test/x", "closes_on": SOON}
    made = work.post(subs["owner"], "/training-campaigns", campaign)
    review = {"title": "ERP", "system": "ERP", "due_on": SOON, "accounts": [{"account": "a@b"}]}
    asked = work.post(subs["owner"], "/access-reviews", review)
    for kind, record in (("training", made), ("access_review", asked)):
        charge = {"kind": kind, "record_id": record["id"], "owner_user_id": ana}
        work.post(subs["owner"], "/record-owners", charge)
    with in_org(db_commit, org) as session:
        items = due_items(session, uuid.UUID(org), frozenset({date.fromisoformat(SOON)}))
        send_due_digest(session, uuid.UUID(org), items, now=datetime.now(UTC))
    assert {i.kind: i.owner_user_id for i in items} == {
        "training_open": uuid.UUID(ana),
        "access_review": uuid.UUID(ana),
    }
    assert len({m.to for m in mailer.sent}) == 2
    assert all("Phishing" in m.body for m in mailer.sent)
    due = work.get(subs["ana"], "/routines/due")  # Mi trabajo, before it is late
    assert {(d["kind"], d["overdue"], d["owner_user_id"]) for d in due} == {
        ("access_review", False, ana),
        ("training_open", False, ana),
    }


def test_a_general_task_is_not_counted_as_a_corrective_action(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    work, owner = Work(client, org), subs["owner"]
    late = {"title": "Pedir copias", "due_on": (TODAY - timedelta(days=1)).isoformat()}
    task = work.post(owner, "/tasks", late)["id"]
    report = work.get(owner, "/report")
    assert (report["actions"], report["work_overdue"]) == (None, 0)
    work.post(owner, f"/tasks/{task}/close", {"outcome": "done", "note": "Hecho"})
    assert work.get(owner, "/report")["actions"] is None


def test_a_person_in_charge_who_left_counts_as_nobody(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    work, ana = Work(client, org), uid(client, subs["ana"])
    policy = work.post(subs["owner"], "/policies", {"title": "Accesos", "locale": "es"})
    body = {"kind": "policy", "record_id": policy["id"], "owner_user_id": ana}
    work.post(subs["owner"], "/record-owners", body)
    work.post(subs["owner"], "/tasks", {"title": "Copias", "owner_user_id": ana})
    client.delete(f"/api/v1/orgs/{org}/members/{ana}", headers=auth(subs["owner"]))
    plan = work.plan(subs["owner"])
    assert plan["Accesos"]["owner_user_id"] is None
    assert plan["Copias"]["owner_user_id"] is None
    due = work.get(subs["owner"], "/routines/due")
    assert [d["owner_user_id"] for d in due] == [None]


def test_a_person_who_can_no_longer_do_the_work_is_in_charge_of_nothing(
    client: TestClient, superuser: Engine
) -> None:
    """Whoever became an auditor has no Mi trabajo: what they had must reach the others."""
    org, subs = org_with(client, superuser, leo="member")
    work, leo = Work(client, org), uid(client, subs["leo"])
    policy = work.post(subs["owner"], "/policies", {"title": "Accesos", "locale": "es"})
    body = {"kind": "policy", "record_id": policy["id"], "owner_user_id": leo}
    work.post(subs["owner"], "/record-owners", body)
    risk = {"title": "Impago", "category": "financial", "owner_user_id": leo}
    work.post(subs["owner"], "/risks", risk)
    due = work.get(subs["owner"], "/routines/due")
    assert {d["owner_user_id"] for d in due} == {leo}
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE memberships SET role = 'auditor', access_expires_at = :d"
                " WHERE organization_id = :o AND user_id = :u"
            ),
            {"d": TODAY + timedelta(days=30), "o": org, "u": leo},
        )
    due = work.get(subs["owner"], "/routines/due")
    assert [d["owner_user_id"] for d in due] == [None, None]
    assert {i["owner_user_id"] for i in work.plan(subs["owner"]).values()} == {None}


def test_what_is_open_and_not_yet_due_can_have_somebody_in_charge(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    work, owner = Work(client, org), subs["owner"]
    campaign = {"title": "Phishing", "material_url": "https://example.test/x", "closes_on": SOON}
    work.post(owner, "/training-campaigns", campaign)
    accounts = [{"account": "a@b"}]
    work.post(owner, "/access-reviews", {"title": "ERP", "system": "ERP", "accounts": accounts})
    incident = {
        "title": "Portátil perdido",
        "aware_at": datetime.now(UTC).isoformat(),
        "significant": False,
        "personal_data": False,
    }
    work.post(owner, "/incidents", incident)
    work.post(owner, "/risk-analyses", {"title": "ERP y copias", "scope": ""})
    found = {
        title: (i["kind"], i["due_on"], i["record"]["kind"], i["may"])
        for title, i in work.plan(owner).items()
    }
    assert found == {
        "Phishing": ("training_open", SOON, "training", "set"),
        "ERP": ("access_review", None, "access_review", "set"),
        "Portátil perdido": ("incident_open", None, "incident", "set"),
        "ERP y copias": ("risk_analysis_open", None, "risk_analysis", "set"),
    }
    # A draft that an accepted copy replaced asks nothing of anybody.
    draft = work.plan(owner)["ERP y copias"]["record"]["id"]
    copy = {"title": "ERP, revisado", "scope": "", "copy_from": draft}
    newer = work.post(owner, "/risk-analyses", copy)["id"]
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE risk_analyses SET approved_at = now(), approved_by = :u,"
                " approver_name = 'Ana', accepted_on = current_date,"
                " review_on = current_date + 90 WHERE id = :i"
            ),
            {"i": newer, "u": uid(client, owner)},
        )
    assert set(work.plan(owner)) == {"Phishing", "ERP", "Portátil perdido", "ERP, revisado"}


def test_the_other_registers_are_in_the_plan_with_the_person_each_one_names(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    work, owner, ana = Work(client, org), subs["owner"], uid(client, subs["ana"])
    objective = {**OBJECTIVE, "title": "Contener antes", "due_on": SOON, "owner_user_id": ana}
    work.post(owner, "/objectives", objective)
    meeting = {"title": "Comité", "held_on": SOON, "attendees": "Ana", "minutes": ""}
    work.post(owner, "/meetings", meeting)
    request = {"reference": "SOL-1", "right": "access", "received_on": TODAY.isoformat()}
    work.post(owner, "/privacy/requests", request)
    supplier = work.post(owner, "/suppliers", PROFILE)["id"]
    followup = {"title": "Copias diarias", "owner_user_id": ana, "due_on": SOON}
    work.post(owner, f"/suppliers/{supplier}/followups", followup)
    work.post(owner, f"/suppliers/{supplier}/followups", followup)
    twins = [i for i in work.get(owner, "/plan")["items"] if i["kind"] == "supplier_followup"]
    assert len({i["item_id"] for i in twins} - {None}) == 2  # alike, and still told apart

    def found() -> dict[str, Any]:
        return {i["kind"]: i for i in work.get(owner, "/plan")["items"]}

    kinds = found()
    # What names its own person says where that is changed; the rest take one here.
    for kind, place in (("objective", "objective"), ("supplier_followup", "followup")):
        item = kinds[kind]
        assert (item["owner_user_id"], item["may"], item["record"]) == (ana, None, None)
        assert item["owned_in"]["kind"] == place
    for kind in ("meeting", "privacy_request", "supplier_unreviewed"):
        assert kinds[kind]["may"] == "set", kind
        record = {
            "kind": kinds[kind]["record"]["kind"],
            "record_id": kinds[kind]["record"]["id"],
            "owner_user_id": uid(client, owner),
        }
        work.post(owner, "/record-owners", record)
        assert found()[kind]["owner_user_id"] == uid(client, owner), kind
    # The follow-up keeps its own person, not the supplier's; without them it is everybody's.
    assert found()["supplier_followup"]["owner_user_id"] == ana
    with superuser.begin() as conn:
        change = text(
            "UPDATE memberships SET role = 'auditor', access_expires_at = :d WHERE user_id = :u"
        )
        conn.execute(change, {"d": TODAY + timedelta(days=30), "u": ana})
    due = {d["kind"]: d["owner_user_id"] for d in work.get(owner, "/routines/due")}
    assert (due["supplier_followup"], due["objective"]) == (None, None)
    assert found()["objective"]["owner_user_id"] is None


def test_an_incident_deadline_says_which_and_is_late_at_its_hour(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    work, owner = Work(client, org), subs["owner"]
    body = {
        "title": "Intrusión",
        "aware_at": (datetime.now(UTC) - timedelta(hours=25)).isoformat(),
        "significant": True,
        "personal_data": False,
    }
    work.post(owner, "/incidents", body)
    items = [i for i in work.get(owner, "/plan")["items"] if i["kind"] == "incident_clock"]
    due = {d["clock"]["es"]: d for d in work.get(owner, "/routines/due")}
    assert len(items) == len(due) > 1
    for i in items:
        clock = due[i["clock"]["es"]]
        assert (i["due_at"], i["overdue"]) == (clock["due_at"], clock["overdue"])
        assert (
            i["due_on"]
            == (
                datetime.fromisoformat(i["due_at"]).astimezone(ZoneInfo("Europe/Madrid")).date()
            ).isoformat()
        )
    assert {i["overdue"] for i in items} == {True, False}


def test_who_gave_a_task_is_who_gave_it_to_the_person_who_has_it(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, adm="admin", ana="member")
    work, adm, ana = Work(client, org), subs["adm"], uid(client, subs["ana"])
    task = work.post(subs["owner"], "/tasks", {"title": "Copias"})
    assert work.plan(adm)["Copias"]["given_by"] is None  # nobody has it yet
    work.post(adm, f"/tasks/{task['id']}/plan", {"owner_user_id": ana})
    work.post(
        subs["owner"], f"/tasks/{task['id']}/plan", {"owner_user_id": ana, "due_on": SOON}
    )  # only the date: who gave it does not change
    assert work.plan(adm)["Copias"]["given_by"] == uid(client, adm)


def test_the_plan_lists_open_work_with_who_and_when(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    work, ana, owner = Work(client, org), uid(client, subs["ana"]), subs["owner"]
    url = base(org, pack)
    client.post(url + "/goal", json={"followed": True, "audit_on": LATER}, headers=auth(owner))
    plan = {"owner_user_id": ana, "due_on": SOON}
    client.post(url + "/register/m.cat/assignment", json=plan, headers=auth(owner))
    client.post(url + "/corrective-actions", json={"title": "MFA", **plan}, headers=auth(owner))
    work.post(owner, "/tasks", {"title": "Sin nadie"})
    closed = work.post(owner, "/tasks", {"title": "Hecha"})
    work.post(owner, f"/tasks/{closed['id']}/close", {"outcome": "done", "note": "ok"})
    work.post(owner, "/policies", {"title": "Política de accesos", "locale": "es"})

    got = work.get(owner, "/plan")
    assert [(m["framework_key"], m["audit_on"]) for m in got["milestones"]] == [(pack, LATER)]
    kinds = sorted(
        (i["kind"], i["owner_user_id"], i["due_on"]) for i in got["items"] if i["due_on"]
    )
    assert kinds == [("corrective_action", ana, SOON), ("measure", ana, SOON)]
    undated = {i["title_es"]: (i["kind"], i["may"]) for i in got["items"] if not i["due_on"]}
    assert undated == {
        "Sin nadie": ("task", "set"),
        "Política de accesos": ("policy_unapproved", "set"),
    }
    mine = {i["kind"]: i["may"] for i in work.get(subs["ana"], "/plan")["items"]}
    assert mine == {
        "measure": "hand_on",
        "corrective_action": "hand_on",
        "task": None,
        "policy_unapproved": None,
    }
    measure = next(i for i in got["items"] if i["kind"] == "measure")
    assert (measure["code"], measure["framework_key"], measure["since"]) == (
        "m.cat",
        pack,
        TODAY.isoformat(),
    )
    # Whoever hands work out finds it again: the plan says who gave each piece.
    policy = next(i for i in got["items"] if i["kind"] == "policy_unapproved")
    work.post(
        owner,
        "/record-owners",
        {"kind": "policy", "record_id": policy["record"]["id"], "owner_user_id": ana},
    )
    givers = {(i["owner_user_id"], i["given_by"]) for i in work.get(owner, "/plan")["items"]}
    assert givers == {(ana, uid(client, owner)), (None, None)}
    # Assessed as implemented, the measure is done and leaves the plan; so does the audit
    # of a framework nobody follows, but not an action somebody has to finish.
    client.post(
        url + "/register/m.cat",
        json={
            "applicability": "applies",
            "implementation": "implemented",
            "regularly_reviewed": True,
            "justification": "x",
            "performed_by": "Ana",
            "performed_on": TODAY.isoformat(),
        },
        headers=auth(subs["ana"]),
    ).raise_for_status()
    assert "measure" not in {i["kind"] for i in work.get(owner, "/plan")["items"]}
    client.post(url + "/goal", json={"followed": False}, headers=auth(owner))
    assert work.get(owner, "/plan")["milestones"] == []
    assert work.plan(subs["ana"])["MFA"]["framework_name"]


def test_my_work_lists_the_tasks_a_person_has(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, ana="member")
    work, ana = Work(client, org), uid(client, subs["ana"])
    work.post(subs["owner"], "/tasks", {"title": "Copias", "owner_user_id": ana, "due_on": SOON})
    [mine] = work.get(subs["ana"], "/my-work/corrective-actions")
    assert (mine["title"], mine["framework_key"], mine["risk_id"]) == ("Copias", None, None)


def _assigned(superuser: Engine, org: str) -> list[tuple[uuid.UUID, str, str]]:
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, metadata ->> 'assigned_to', metadata::text FROM audit_events"
                " WHERE organization_id = :o AND metadata ? 'assigned_to' ORDER BY occurred_at, id"
            ),
            {"o": org},
        ).all()
    return [(r[0], r[1], r[2]) for r in rows]


def test_who_is_given_work_by_someone_else_is_told_once_a_day_without_its_title(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    mailer: MemoryMailer,
    pack: str,
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    work, ana = Work(client, org), uid(client, subs["ana"])
    work.post(subs["owner"], "/tasks", {"title": "Secreta", "owner_user_id": ana})
    work.post(subs["owner"], "/tasks", {"title": "Otra", "owner_user_id": ana})
    work.post(subs["ana"], "/tasks", {"title": "Mía", "owner_user_id": ana})  # her own: no notice
    client.post(
        base(org, pack) + "/register/m.cat/assignment",
        json={"owner_user_id": ana},
        headers=auth(subs["owner"]),
    )
    found = _assigned(superuser, org)
    assert [to for _, to, _ in found] == [ana] * 3
    assert "Secreta" not in json.dumps([m for _, _, m in found])
    with superuser.connect() as conn:
        queued = conn.execute(
            text(
                "SELECT count(*) FROM procrastinate_jobs WHERE task_name = 'atesta:notify_event'"
                " AND args ->> 'organization_id' = :o"
            ),
            {"o": org},
        ).scalar_one()
    assert queued == 3
    with in_org(db_commit, org) as session:
        for event, _, _ in found:
            handle_event(session, uuid.UUID(org), event, now=datetime.now(UTC))
    assert len(mailer.sent) == 1
    [message] = mailer.sent
    assert "Secreta" not in message.subject + message.body
    assert "/app/plan" in message.body


def test_the_database_keeps_the_rules(superuser: Engine, client: TestClient) -> None:
    org, subs = org_with(client, superuser)
    task = Work(client, org).post(subs["owner"], "/tasks", {"title": "Copias"})
    insert = text(
        "INSERT INTO corrective_action_updates (id, organization_id, action_id, status,"
        " starts_on, due_on, recorded_by)"
        " VALUES (gen_random_uuid(), :o, :a, 'open', :s, :d, gen_random_uuid())"
    )
    with pytest.raises(DBAPIError, match="starts_before_due"), superuser.begin() as conn:
        conn.execute(insert, {"o": org, "a": task["id"], "s": LATER, "d": SOON})
    with pytest.raises(DBAPIError, match="record_kind"), superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO record_owners (id, organization_id, record_kind, record_id, set_by)"
                " VALUES (gen_random_uuid(), :o, 'nope', gen_random_uuid(), gen_random_uuid())"
            ),
            {"o": org},
        )
