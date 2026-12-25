"""Objectives, committees, meetings and management reviews (governance spec), on real PostgreSQL."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from atesta_api.modules.billing import api as billing
from atesta_api.modules.compliance.api import due_items
from atesta_api.modules.compliance.meetings import ReviewFigures
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_continuity import SERVICE, TEST
from .test_dossier import mapped as mapped
from .test_members import events, org_with
from .test_notify_daily import in_org
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import SCOPE, assessment, base
from .test_requirement_register import pack as pack

TODAY = datetime.now(ZoneInfo("Europe/Madrid")).date()


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


OBJECTIVE: dict[str, Any] = {
    "title": "Responder antes a los incidentes",
    "indicator": "Horas hasta contener un incidente",
    "unit": "horas",
    "direction": "at_most",
    "target": 8,
    "due_on": day(100),
}
STALE = {**OBJECTIVE, "version_id": str(uuid.uuid4())}
MEETING: dict[str, Any] = {
    "title": "Comité de seguridad",
    "held_on": day(0),
    "attendees": "Marta Ejemplo\nLuis Ejemplo",
    "minutes": "Se revisa {todo}.",
}
APPROVAL = {"approver_name": "Marta Ejemplo", "approved_on": day(0)}


class Api:
    """The endpoints of one organization, called as one person."""

    def __init__(self, client: TestClient, org: str, sub: str) -> None:
        self.client, self.root, self.sub = client, f"/api/v1/orgs/{org}", sub

    def send(self, method: str, path: str, body: object = None) -> tuple[int, Any]:
        got = self.client.request(method, self.root + path, json=body, headers=auth(self.sub))
        return got.status_code, got.json()

    def ok(self, method: str, path: str, body: object = None) -> Any:
        status, answer = self.send(method, path, body)
        assert status in (200, 201), answer
        return answer

    def change(self, path: str, body: dict[str, Any], one: dict[str, Any] | None = None) -> Any:
        """The whole record again, on the version `one`, or on the current one."""
        if one is None:
            kind, _, key = path.strip("/").partition("/")
            one = next(x for x in self.ok("GET", f"/{kind}") if x["id"] == key)
            one = one if "version_id" in one else self.ok("GET", path)
        return self.ok("PUT", path, {**body, "version_id": one["version_id"]})

    def approval(self, path: str, **changes: object) -> dict[str, Any]:
        """The approval of the minutes and the decisions as they are now."""
        now = self.ok("GET", path)
        held = [d["id"] for d in now["decision_rows"] if d["withdrawn_at"] is None]
        return {**APPROVAL, "version_id": now["version_id"], "decision_ids": held, **changes}

    def refused(self, method: str, path: str, body: object = None) -> tuple[int, str]:
        status, answer = self.send(method, path, body)
        return status, answer["detail"]["code"]


def saved(meeting: dict[str, Any], **changes: object) -> dict[str, Any]:
    fields = [
        "title",
        "held_on",
        "committee_id",
        "attendees",
        "agenda",
        "minutes",
        "context_changes",
        "feedback",
        "improvements",
        "cancelled_reason",
        "version_id",
    ]
    return {**{k: meeting[k] for k in fields}, **changes}


# --- objectives ----------------------------------------------------------------------------


def test_an_objective_keeps_its_history_and_compares_with_its_target(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api = Api(client, org, subs["owner"])
    made = api.ok("POST", "/objectives", OBJECTIVE)
    one = f"/objectives/{made['id']}"
    assert (made["last"], made["on_target"], made["next_check_on"]) == (None, None, None)
    moved = {**OBJECTIVE, "target": 6.5, "check_months": 1}
    assert api.change(one, moved)["target"] == 6.5
    assert len(api.change(one, moved)["versions"]) == 2  # nothing changed
    api.ok("POST", one + "/measurements", {"value": 6.5, "measured_on": day(-3)})
    api.ok("POST", one + "/measurements", {"value": 9, "measured_on": day(-1)})
    late = api.ok("POST", one + "/measurements", {"value": 4, "measured_on": day(-40)})
    assert late["last"] == {"value": 9.0, "measured_on": day(-1)} and late["on_target"] is False
    fixed = api.ok("POST", one + "/measurements", {"value": 5, "measured_on": day(-1)})
    assert fixed["on_target"] is True
    assert [v["value"] for v in fixed["values"]] == [4.0, 6.5, 5.0]
    assert [m["value"] for m in fixed["measurements"]] == [5.0, 9.0, 6.5, 4.0]
    assert events(superuser, org, "objective.updated") == 1
    assert events(superuser, org, "objective.measured") == 4


def test_closing_an_objective_leaves_evidence_and_fixes_it(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api = Api(client, org, subs["owner"])
    one = f"/objectives/{api.ok('POST', '/objectives', OBJECTIVE)['id']}"
    api.ok("POST", one + "/measurements", {"value": 7.25, "measured_on": day(0)})
    closed = api.ok("POST", one + "/close", {"outcome": "achieved", "note": "Bien {sí}"})
    assert (closed["outcome"], closed["outcome_note"]) == ("achieved", "Bien {sí}")
    gone = (409, "compliance.objective_closed")
    assert api.refused("PUT", one, STALE) == gone
    assert api.refused("POST", one + "/measurements", {"value": 1, "measured_on": day(0)}) == gone
    assert api.refused("POST", one + "/close", {"outcome": "dropped", "note": "x"}) == gone
    with superuser.connect() as conn:
        statement = conn.scalar(
            text("SELECT statement FROM evidence_statements WHERE organization_id = :o"), {"o": org}
        )
    assert "as achieved" in statement and "7.25 horas" in statement and "Bien {sí}" in statement
    assert api.ok("POST", one + "/reopen")["outcome"] is None
    assert api.refused("POST", one + "/reopen") == (409, "compliance.objective_open")
    api.ok("POST", one + "/close", {"outcome": "dropped", "note": "Ya no aplica"})
    with superuser.connect() as conn:  # dropping it is no evidence of anything
        assert (
            conn.scalar(
                text("SELECT count(*) FROM evidence_statements WHERE organization_id = :o"),
                {"o": org},
            )
            == 1
        )


def test_an_indicator_read_from_the_self_assessment_needs_nobody(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    api = Api(client, org, subs["owner"])
    auto = {
        **OBJECTIVE,
        "unit": "%",
        "source": "implemented",
        "framework_key": pack,
        "direction": "at_least",
        "target": 50,
    }
    made = api.ok("POST", "/objectives", auto)
    one = f"/objectives/{made['id']}"
    assert made["last"] is None  # nothing assessed yet: not a zero
    response = client.post(
        base(org, pack) + "/register/m.cat", json=assessment(), headers=auth(subs["owner"])
    )
    assert response.status_code == 201, response.text
    with superuser.begin() as conn:
        total = conn.scalar(
            text("SELECT count(*) FROM requirements WHERE framework_key = :k"), {"k": pack}
        )
        conn.execute(  # as if it had been assessed five weeks ago
            text(
                "UPDATE requirement_assessments SET recorded_at = now() - interval '35 days'"
                " WHERE organization_id = :o"
            ),
            {"o": org},
        )
    read = api.ok("GET", one)
    share = 1000 // total / 10
    assert read["last"] == {"value": share, "measured_on": day(0)}
    assert read["on_target"] is (share >= 50)
    assert len(read["values"]) == 2  # last month's end and today
    assert api.refused("POST", one + "/measurements", {"value": 1, "measured_on": day(0)}) == (
        409,
        "compliance.objective_automatic",
    )


def test_objective_input_and_roles(
    client: TestClient, superuser: Engine, pack: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    other, other_subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api, ana = Api(client, org, subs["owner"]), Api(client, org, subs["ana"])
    for over in (
        {"title": " "},
        {"unit": ""},
        {"target": None},
        {"target": "NaN"},
        {"target": 1.234},
        {"check_months": 13},
        {"source": "implemented"},
        {"framework_key": pack},
        {"source": "implemented", "framework_key": pack, "unit": "horas"},
        {"source": "assessed", "framework_key": pack, "unit": "%", "check_months": 1},
        {"source": "assessed", "framework_key": pack, "unit": "%", "target": 101},
    ):
        assert api.send("POST", "/objectives", {**OBJECTIVE, **over})[0] == 422, over
    assert api.refused(
        "POST", "/objectives", {**OBJECTIVE, "owner_user_id": str(uuid.uuid4())}
    ) == (
        422,
        "compliance.owner_not_member",
    )
    auto = {**OBJECTIVE, "source": "assessed", "framework_key": pack, "unit": "%"}
    with monkeypatch.context() as patch:
        patch.setattr(billing, "has_framework", lambda *_a, **_k: False)
        assert api.send("POST", "/objectives", auto)[0] == 403
    one = f"/objectives/{api.ok('POST', '/objectives', OBJECTIVE)['id']}"
    value = {"value": 3, "measured_on": day(0)}
    assert api.send("POST", one + "/measurements", {**value, "measured_on": day(2)})[0] == 422
    assert ana.ok("POST", one + "/measurements", value)["last"]["value"] == 3.0
    assert ana.send("POST", "/objectives", OBJECTIVE)[0] == 403
    assert ana.send("PUT", one, STALE)[0] == 403
    assert ana.send("POST", one + "/close", {"outcome": "achieved", "note": "x"})[0] == 403
    reader = Api(client, org, auditor)
    assert reader.ok("GET", one)["title"] == OBJECTIVE["title"]
    assert reader.send("POST", one + "/measurements", value)[0] == 403
    theirs = Api(client, other, other_subs["owner"])
    assert theirs.ok("GET", "/objectives") == []
    missing = (404, "compliance.objective_not_found")
    assert theirs.refused("GET", one) == missing
    assert theirs.refused("POST", one + "/measurements", value) == missing
    assert theirs.refused("PUT", one, STALE) == missing


# --- committees and meetings ---------------------------------------------------------------


def test_a_committee_keeps_who_sat_on_it(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api = Api(client, org, subs["owner"])
    body = {"name": "Committee", "purpose": "Decidir", "members": "Marta\n\nLuis"}
    made = api.ok("POST", "/committees", body)
    one = f"/committees/{made['id']}"
    assert made["members"] == "Marta\n\nLuis" and made["active"] is True
    api.change(one, body)
    changed = api.change(one, {**body, "members": "Marta", "active": False})
    assert [v["members"] for v in changed["versions"]] == ["Marta", "Marta\n\nLuis"]
    assert api.send("POST", "/committees", {**body, "members": " "})[0] == 422
    assert Api(client, org, subs["ana"]).send("POST", "/committees", body)[0] == 403
    lost = {**MEETING, "committee_id": str(uuid.uuid4())}
    assert api.refused("POST", "/meetings", lost) == (404, "compliance.committee_not_found")


def test_a_change_never_undoes_another(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api = Api(client, org, subs["owner"])
    body = {"name": "Committee", "members": "Marta"}
    for kind, first, key, code in (
        ("objectives", OBJECTIVE, "title", "objective_changed"),
        ("committees", body, "name", "committee_changed"),
    ):
        made = api.ok("POST", f"/{kind}", first)
        one = f"/{kind}/{made['id']}"
        api.change(one, {**first, key: "Lo de Ana"}, made)
        late = {**first, key: "Lo mío", "version_id": made["version_id"]}
        assert api.refused("PUT", one, late) == (409, f"compliance.{code}")
        assert [x[key] for x in api.ok("GET", f"/{kind}")] == ["Lo de Ana"]


def test_a_measured_objective_keeps_its_unit(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api = Api(client, org, subs["owner"])
    one = f"/objectives/{api.ok('POST', '/objectives', OBJECTIVE)['id']}"
    api.change(one, {**OBJECTIVE, "unit": "minutos"})
    now = api.change(one, OBJECTIVE)
    api.ok("POST", one + "/measurements", {"value": 11, "measured_on": day(0)})
    other = {**OBJECTIVE, "unit": "minutos", "version_id": now["version_id"]}
    assert api.refused("PUT", one, other) == (409, "compliance.objective_measured")
    assert api.change(one, {**OBJECTIVE, "target": 6})["target"] == 6


def test_only_what_was_read_is_approved(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    api = Api(client, org, subs["owner"])
    made = api.ok("POST", "/meetings", MEETING)
    one = f"/meetings/{made['id']}"
    changed = (409, "compliance.minutes_changed")
    read = api.approval(one)
    api.ok("POST", one + "/decisions", {"title": "Contratar"})
    assert api.refused("POST", one + "/approve", read) == changed
    read = api.approval(one)
    api.ok("PUT", one, saved(made, minutes="Otra cosa"))
    assert api.refused("POST", one + "/approve", read) == changed
    assert api.ok("POST", one + "/approve", api.approval(one))["approval"]


def test_minutes_are_written_together_without_losing_text(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api, ana = Api(client, org, subs["owner"]), Api(client, org, subs["ana"])
    assert ana.send("POST", "/meetings", MEETING)[0] == 403
    made = api.ok("POST", "/meetings", {"title": "Committee", "held_on": day(0)})
    one = f"/meetings/{made['id']}"
    first = ana.ok("PUT", one, saved(made, minutes="Punto 1\nPunto 2"))
    assert first["minutes"] == "Punto 1\nPunto 2"
    stale = saved(made, minutes="Otra cosa")
    assert api.refused("PUT", one, stale) == (409, "compliance.meeting_changed")
    assert api.ok("GET", one)["minutes"] == "Punto 1\nPunto 2"
    api.ok("PUT", one, saved(first))  # nothing changed
    assert [c["fields"] for c in api.ok("GET", one)["changes"]] == [["minutes"], []]
    for change in ({"title": "Otra"}, {"held_on": day(300)}):  # an admin plans the meeting
        moved = saved(first, **change)
        assert ana.refused("PUT", one, moved) == (403, "compliance.meeting_admin_plans")
    cancelled = saved(first, cancelled_reason="No hay quórum")
    assert ana.refused("PUT", one, cancelled) == (403, "compliance.meeting_admin_cancels")
    off = api.ok("PUT", one, cancelled)
    assert off["cancelled"] is True
    held = (409, "compliance.meeting_cancelled")
    assert ana.refused("PUT", one, saved(off, minutes="x")) == held
    assert ana.refused("POST", one + "/decisions", {"title": "x"}) == held
    for bad in ({"title": "Contratar\x07"}, {"title": "x", "detail": "\x02"}):  # no action takes it
        assert api.send("POST", one + "/decisions", bad)[0] == 422
    assert api.refused("POST", one + "/approve", api.approval(one)) == held
    assert api.ok("PUT", one, saved(off, cancelled_reason=""))["cancelled"] is False


def test_an_approval_fixes_the_minutes_and_plans_the_next(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api, ana = Api(client, org, subs["owner"]), Api(client, org, subs["ana"])
    committee = api.ok("POST", "/committees", {"name": "CSI", "members": "Marta"})
    bare = api.ok("POST", "/meetings", {**MEETING, "minutes": ""})
    incomplete = (409, "compliance.meeting_incomplete")
    one = f"/meetings/{bare['id']}"
    assert api.refused("POST", one + "/approve", api.approval(one)) == incomplete
    ahead = api.ok("POST", "/meetings", {**MEETING, "held_on": day(3)})
    one = f"/meetings/{ahead['id']}"
    assert api.refused("POST", one + "/approve", api.approval(one)) == incomplete
    made = api.ok("POST", "/meetings", {**MEETING, "committee_id": committee["id"]})
    one = f"/meetings/{made['id']}"
    ana.ok("POST", one + "/decisions", {"title": "Renovar el antivirus {x}"})
    wrong = ana.ok("POST", one + "/decisions", {"title": "Repetida"})["decision_rows"][1]
    ana.ok("POST", f"{one}/decisions/{wrong['id']}/withdraw")
    again = ana.refused("POST", f"{one}/decisions/{wrong['id']}/withdraw")
    assert again == (409, "compliance.decision_withdrawn")
    assert ana.send("POST", one + "/approve", api.approval(one))[0] == 403
    early = api.approval(one, approved_on=day(-1))
    assert api.refused("POST", one + "/approve", early) == (422, "compliance.meeting_approval_date")
    done = api.ok("POST", one + "/approve", api.approval(one, next_on=day(90)))
    assert done["approval"]["approver_name"] == "Marta Ejemplo" and done["decisions"] == 1
    fixed = (409, "compliance.meeting_approved")
    assert api.refused("PUT", one, saved(done, minutes="x")) == fixed
    assert api.refused("POST", one + "/decisions", {"title": "x"}) == fixed
    assert api.refused("POST", one + "/approve", api.approval(one)) == fixed
    following = api.ok("GET", "/meetings")[0]
    assert (following["held_on"], following["committee_name"]) == (day(90), "CSI")
    copy = api.ok("GET", f"/meetings/{following['id']}")
    assert (copy["attendees"], copy["minutes"]) == (MEETING["attendees"], "")
    with superuser.connect() as conn:
        statement = conn.scalar(
            text("SELECT statement FROM evidence_statements WHERE organization_id = :o"), {"o": org}
        )
    assert "Marta Ejemplo; Luis Ejemplo" in statement
    assert "Renovar el antivirus {x}" in statement and "Repetida" not in statement


def test_a_very_long_meeting_still_leaves_its_evidence(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api = Api(client, org, subs["owner"])
    made = api.ok("POST", "/meetings", {**MEETING, "attendees": "a" * 4000})
    one = f"/meetings/{made['id']}"
    for n in range(35):
        api.ok("POST", one + "/decisions", {"title": f"{n:03d}" + "d" * 197})
    assert api.ok("POST", one + "/approve", api.approval(one))["approval"]


def test_a_decision_opens_one_corrective_action_even_after_the_approval(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api, ana = Api(client, org, subs["owner"]), Api(client, org, subs["ana"])
    one = f"/meetings/{api.ok('POST', '/meetings', MEETING)['id']}"
    decision = api.ok("POST", one + "/decisions", {"title": "Contratar copia externa"})
    act = f"{one}/decisions/{decision['decision_rows'][0]['id']}/action"
    api.ok("POST", one + "/approve", api.approval(one))
    body = {"framework_key": pack, "due_on": day(-1)}
    assert ana.send("POST", act, body)[0] == 403
    assert api.refused("POST", act, {"framework_key": "nope"}) == (404, "compliance.not_found")
    done = api.ok("POST", act, body)
    assert done["open_actions"] == 1
    assert done["decision_rows"][0]["action"]["due_on"] == day(-1)
    assert api.refused("POST", act, body) == (409, "compliance.decision_has_action")
    listed = client.get(base(org, pack) + "/corrective-actions", headers=auth(subs["owner"])).json()
    assert [a["title"] for a in listed] == ["Contratar copia externa"]


def test_a_decision_never_lands_in_minutes_already_approved(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    api = Api(client, org, subs["owner"])
    for _ in range(5):
        one = f"/meetings/{api.ok('POST', '/meetings', MEETING)['id']}"
        with ThreadPoolExecutor(2) as pool:
            approve = pool.submit(api.send, "POST", one + "/approve", api.approval(one))
            decide = pool.submit(api.send, "POST", one + "/decisions", {"title": "x"})
        # The first one wins: minutes with a decision nobody had read are not approved either.
        kept = api.ok("GET", one)["decisions"]
        assert (approve.result()[0], decide.result()[0], kept) in ((201, 409, 0), (409, 201, 1))


def test_another_organization_never_reaches_a_meeting(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    made = Api(client, org, subs["owner"]).ok("POST", "/meetings", MEETING)
    one, theirs = f"/meetings/{made['id']}", Api(client, other, other_subs["owner"])
    gone = (404, "compliance.meeting_not_found")
    assert theirs.ok("GET", "/meetings") == [] and theirs.ok("GET", "/committees") == []
    read = {**APPROVAL, "version_id": made["version_id"], "decision_ids": []}
    assert theirs.refused("GET", one) == gone
    assert theirs.refused("PUT", one, saved(made)) == gone
    assert theirs.refused("POST", one + "/approve", read) == gone
    assert theirs.refused("POST", one + "/decisions", {"title": "x"}) == gone


# --- management review ---------------------------------------------------------------------


def test_a_review_gathers_the_figures_and_keeps_them_once_approved(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    api = Api(client, org, subs["owner"])
    client.post(base(org, pack) + "/scope", json={"axis_values": SCOPE}, headers=owner)
    client.post(base(org, pack) + "/register/m.cat", json=assessment(), headers=owner)
    api.ok("POST", "/objectives", OBJECTIVE)
    ended = api.ok("POST", "/continuity", {**SERVICE, "name": "Retirado"})
    api.change(f"/continuity/{ended['id']}", {**SERVICE, "ended_on": day(0)}, ended)
    service = api.ok("POST", "/continuity", SERVICE)
    api.ok("POST", f"/continuity/{service['id']}/tests", TEST)
    review = {**MEETING, "title": "Revisión 2026", "kind": "management_review"}
    made = api.ok("POST", "/meetings", review)
    one = f"/meetings/{made['id']}"
    figures = made["figures"]
    assert figures["first"] is True and figures["earlier_decisions"] == []
    assert [(f["key"], f["assessed"]) for f in figures["frameworks"]] == [(pack, 1)]
    assert [o["title"] for o in figures["objectives"]] == [OBJECTIVE["title"]]
    assert figures["audits"] == [] and figures["risks"] == []
    assert figures["continuity"] == [
        {
            "name": SERVICE["name"],
            "approved": False,
            "tested_on": TEST["tested_on"],
            "outcome": TEST["outcome"],
        }
    ]
    decided = api.ok("POST", one + "/decisions", {"title": "Contratar"})["decision_rows"][0]
    api.ok("POST", one + "/approve", api.approval(one))
    api.ok(
        "POST", f"{one}/decisions/{decided['id']}/action", {"framework_key": pack, "due_on": day(9)}
    )
    other = api.ok("POST", "/objectives", {**OBJECTIVE, "title": "Otro"})
    ended = {"outcome": "not_achieved", "note": "Sin medir"}  # in this period, with no value
    api.ok("POST", f"/objectives/{other['id']}/close", ended)
    kept = api.ok("GET", one)["figures"]
    assert [o["title"] for o in kept["objectives"]] == [OBJECTIVE["title"]]
    assert kept["actions"] == {"open": 0, "overdue": 0, "closed": 0}
    # The next one looks back to this one, with what became of its decisions.
    later = api.ok("POST", "/meetings", {**review, "held_on": day(30)})["figures"]
    assert (later["since"], later["first"]) == (day(0), False)
    assert later["earlier_decisions"] == [
        {"title": "Contratar", "status": "open", "due_on": day(9)}
    ]
    assert later["actions"]["open"] == 1
    assert {o["title"]: o["outcome"] for o in later["objectives"]} == {
        OBJECTIVE["title"]: None,
        "Otro": "not_achieved",
    }
    assert api.ok("POST", "/meetings", MEETING)["figures"] is None  # not a review


# Approved reviews hold these figures for good: a field added to them later needs a default.
KEPT = {
    "since": "2025-12-24",
    "first": True,
    "generated_at": "2026-12-24T10:00:00Z",
    "earlier_decisions": [{"title": "t", "status": None, "due_on": None}],
    "frameworks": [
        {
            "key": "k",
            "name": "n",
            "total": 2,
            "assessed": 1,
            "implemented": 1,
            "not_applicable": 0,
            "overdue": 0,
        }
    ],
    "actions": {"open": 0, "overdue": 0, "closed": 0},
    "audits": [
        {
            "title": "a",
            "finished_on": "2026-01-01",
            "major": 0,
            "minor": 0,
            "observations": 0,
            "without_action": 0,
        }
    ],
    "incidents": {"recorded": 0, "closed": 0, "open": 0},
    "risks": [
        {
            "id": "00000000-0000-4000-8000-000000000001",
            "title": "r",
            "method_name": "m",
            "accepted_on": None,
            "review_on": None,
            "overdue": False,
            "incomplete": 0,
            "levels": [{"es": "Alto", "en": "High", "threats": 1}],
        }
    ],
    "suppliers": {"active": 0, "critical": 0, "unreviewed": 0, "overdue": 0},
    "continuity": [{"name": "c", "approved": False, "tested_on": None, "outcome": None}],
    "objectives": [
        {
            "title": "o",
            "indicator": "i",
            "unit": "%",
            "source": "manual",
            "framework_key": None,
            "direction": "at_least",
            "target": 1.0,
            "due_on": "2026-12-31",
            "owner_user_id": None,
            "check_months": None,
            "outcome": None,
            "outcome_note": "",
            "id": "00000000-0000-4000-8000-000000000002",
            "created_at": "2026-01-01T00:00:00Z",
            "last": None,
            "on_target": None,
            "next_check_on": None,
        }
    ],
}


def test_a_kept_review_always_opens() -> None:
    ReviewFigures.model_validate(KEPT)


# --- what falls due, the digest and the dossier ----------------------------------------------


def test_what_falls_due_reaches_ahora_the_digest_and_the_dossier(
    client: TestClient,
    superuser: Engine,
    mapped: tuple[str, str],
    db_commit: sessionmaker[Session],
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api = Api(client, org, subs["owner"])
    ana_id = next(m["user_id"] for m in api.ok("GET", "/members") if m["role"] == "member")
    soon = {**OBJECTIVE, "due_on": day(7), "owner_user_id": ana_id}
    api.ok("POST", "/objectives", soon)
    checked = api.ok("POST", "/objectives", {**OBJECTIVE, "title": "Mensual", "check_months": 1})
    far = api.ok("POST", "/objectives", {**OBJECTIVE, "title": "Lejano"})
    past = api.ok("POST", "/meetings", {**MEETING, "held_on": day(-2)})
    api.ok("POST", "/meetings", {**MEETING, "held_on": day(60)})
    api.ok(
        "POST",
        f"/objectives/{checked['id']}/measurements",
        {"value": 1, "measured_on": day(-45)},
    )
    due = {(d["kind"], d["title"]): d["overdue"] for d in api.ok("GET", "/routines/due")}
    assert due[("objective", OBJECTIVE["title"])] is False
    assert due[("objective_check", "Mensual")] is True
    assert due[("meeting", MEETING["title"])] is True
    assert not any(title == "Lejano" for _, title in due)
    with in_org(db_commit, org) as session:
        found = due_items(session, uuid.UUID(org), frozenset({TODAY + timedelta(days=7)}))
    assert [(i.kind, str(i.owner_user_id)) for i in found] == [("objective", ana_id)]
    assert found[0].path.startswith("/app/objective?")
    api.ok("POST", f"/meetings/{past['id']}/approve", api.approval(f"/meetings/{past['id']}"))
    api.ok("POST", f"/objectives/{far['id']}/close", {"outcome": "dropped", "note": "x"})
    assert ("meeting", MEETING["title"]) not in {
        (d["kind"], d["title"]) for d in api.ok("GET", "/routines/due")
    }
    client.post(
        base(org, mapped[0]) + "/scope", json={"axis_values": SCOPE}, headers=auth(subs["owner"])
    )
    routines = client.get(base(org, mapped[0]) + "/dossier", headers=auth(subs["owner"])).json()[
        "routines"
    ]
    assert [m["id"] for m in routines["meetings"]] == [past["id"]]
    assert {o["title"] for o in routines["objectives"]} == {OBJECTIVE["title"], "Mensual"}
