"""Monthly report for management (management-report spec), on real PostgreSQL with RLS."""

import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from atesta_api.modules.compliance.report import ACTIONS
from atesta_api.platform.clock import local_today
from atesta_core.dates import MADRID, add_months
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_dossier import mapped as mapped
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import SCOPE, assessment, base
from .test_requirement_register import pack as pack
from .test_risk_register import HIGH, JUDGED, Register
from .test_risk_register import register as register
from .test_routines_b import _incident
from .test_routines_b import clock_pack as clock_pack


def _policy(client: TestClient, org: str, sub: str) -> None:
    policy = client.post(
        f"/api/v1/orgs/{org}/policies",
        json={"title": "Política", "location_url": "https://example.test/p", "review_months": 12},
        headers=auth(sub),
    ).json()
    response = client.post(
        f"/api/v1/orgs/{org}/policies/{policy['id']}/approvals",
        json={"version": "1", "approver_name": "Comité", "approved_on": local_today().isoformat()},
        headers=auth(sub),
    )
    assert response.status_code == 201, response.text


def test_the_report_counts_the_month_and_nothing_else(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    _policy(client, org, subs["owner"])
    _policy(client, other, other_subs["owner"])
    month = local_today().strftime("%Y-%m")
    auditor = _add(superuser, client, org, "auditor", _future())
    response = client.get(f"/api/v1/orgs/{org}/report?month={month}", headers=auth(auditor))
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["month"] == month
    assert report["done"]["policies_approved"] == 1
    assert report["done"]["access_reviews_closed"] == 0
    assert report["status_is_current"] is True
    assert events(superuser, org, "organization.report_viewed") == 1
    with superuser.begin() as conn:  # an event from last year falls outside the month
        conn.execute(
            text(
                "UPDATE audit_events SET occurred_at = occurred_at - interval '400 days'"
                " WHERE organization_id = :o AND action = 'policy.approved'"
            ),
            {"o": org},
        )
    again = client.get(f"/api/v1/orgs/{org}/report?month={month}", headers=auth(subs["owner"]))
    assert again.json()["done"]["policies_approved"] == 0


def test_a_bad_or_future_month_is_refused(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    for month in ("2026-13", "26-11", "2999-01", "nope"):
        response = client.get(
            f"/api/v1/orgs/{org}/report?month={month}", headers=auth(subs["owner"])
        )
        assert response.status_code == 422, month
    default = client.get(f"/api/v1/orgs/{org}/report", headers=auth(subs["owner"]))
    assert default.json()["month"] == local_today().strftime("%Y-%m")


def _last_month() -> tuple[str, datetime, datetime]:
    """The previous calendar month in Madrid, and its first and following-first midnights."""
    first_this = local_today().replace(day=1)
    first_last = (first_this - timedelta(days=1)).replace(day=1)
    start = datetime(first_last.year, first_last.month, 1, tzinfo=MADRID)
    end = datetime(first_this.year, first_this.month, 1, tzinfo=MADRID)
    return first_last.strftime("%Y-%m"), start, end


def test_every_line_counts_its_actions_within_the_madrid_month(
    client: TestClient, superuser: Engine
) -> None:
    """Half an hour after Madrid midnight on the first is still the previous month in UTC: the
    month is cut in Europe/Madrid. The other times are on the same side in both zones."""
    org, subs = org_with(client, superuser)
    month, start, end = _last_month()
    half, hours = timedelta(minutes=30), timedelta(hours=3)
    inside, outside = (start + half, end - hours), (start - hours, end + hours)
    assert (start + half).astimezone(ZoneInfo("UTC")).month != start.month
    with superuser.begin() as conn:
        for line, actions in ACTIONS.items():
            for action in actions:
                for at in (*inside, *outside):
                    conn.execute(
                        text(
                            "INSERT INTO audit_events (id, organization_id, action, target_type,"
                            " target_id, occurred_at) VALUES (gen_random_uuid(), :o, :a, 't',"
                            " :line, :at)"
                        ),
                        {"o": org, "a": action, "line": line, "at": at},
                    )
    report = client.get(f"/api/v1/orgs/{org}/report?month={month}", headers=auth(subs["owner"]))
    assert report.status_code == 200, report.text
    assert report.json()["done"] == {line: 2 * len(a) for line, a in ACTIONS.items()}


def test_recording_an_incident_counts_and_its_clocks_fall_due(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    _incident(client, org, subs["owner"], 1, significant=True, personal_data=True)
    headers = auth(subs["owner"])
    report = client.get(f"/api/v1/orgs/{org}/report", headers=headers).json()
    assert report["done"]["incidents_recorded"] == 1
    due = client.get(f"/api/v1/orgs/{org}/routines/due", headers=headers).json()
    assert any(d.get("clock") for d in due) and report["due"] == due


def test_a_chosen_framework_is_named_until_it_starts(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])

    def report() -> Any:
        return client.get(f"/api/v1/orgs/{org}/report", headers=owner).json()

    assert report()["not_started"] == []  # nobody has chosen, so nothing is claimed
    assert report()["joined_month"] == local_today().strftime("%Y-%m")
    goal = f"/api/v1/orgs/{org}/frameworks/{pack}/goal"
    assert client.post(goal, json={"followed": True}, headers=owner).status_code == 201
    # The other active frameworks have no goal: followed, but nobody chose them.
    assert [f["key"] for f in report()["not_started"]] == [pack]
    client.post(base(org, pack) + "/scope", json={"axis_values": SCOPE}, headers=owner)
    started = report()
    assert pack in {f["key"] for f in started["frameworks"]}
    assert pack not in {f["key"] for f in started["not_started"]}
    assert client.post(goal, json={"followed": False}, headers=owner).status_code == 201
    assert pack not in {f["key"] for f in report()["not_started"]}


def test_the_status_lists_each_framework_in_progress_as_it_is_now(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    before = client.get(f"/api/v1/orgs/{org}/report", headers=owner).json()
    assert pack not in {f["key"] for f in before["frameworks"]}
    client.post(base(org, pack) + "/scope", json={"axis_values": SCOPE}, headers=owner)
    response = client.post(base(org, pack) + "/register/m.cat", json=assessment(), headers=owner)
    assert response.status_code == 201, response.text
    report = client.get(f"/api/v1/orgs/{org}/report", headers=owner).json()
    status = {f["key"]: f for f in report["frameworks"]}[pack]
    assert (status["assessed"], status["implemented"], status["scope_defined"]) == (1, 1, True)
    assert report["status_is_current"] is True
    off = {"followed": False, "audit_on": None}
    goal = f"/api/v1/orgs/{org}/frameworks/{pack}/goal"
    assert client.post(goal, json=off, headers=owner).status_code == 201
    left = client.get(f"/api/v1/orgs/{org}/report", headers=owner).json()
    assert pack not in {f["key"] for f in left["frameworks"]}


def test_each_month_end_shows_the_measures_as_they_stood(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    """Implemented two months ago, put back to planned today: the past stays as it was."""
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    register = base(org, pack) + "/register/m.cat"
    client.post(register, json=assessment(), headers=owner)
    this_month = local_today().replace(day=1)
    middle = add_months(this_month, -2) + timedelta(days=14)
    with superuser.begin() as conn:
        for update in (
            "UPDATE requirement_assessments SET recorded_at = :at WHERE organization_id = :o",
            "UPDATE audit_events SET occurred_at = :at WHERE organization_id = :o",
        ):
            conn.execute(text(update), {"o": org, "at": middle})
    again = client.post(
        register, json=assessment(implementation="partially_implemented"), headers=owner
    )
    assert again.status_code == 201, again.text
    report = client.get(f"/api/v1/orgs/{org}/report", headers=owner).json()
    months = {f["key"]: f for f in report["frameworks"]}[pack]["months"]
    assert [m["month"] for m in months] == [
        add_months(this_month, -back).strftime("%Y-%m") for back in reversed(range(6))
    ]
    assert [(m["assessed"], m["implemented"], m["unevidenced"]) for m in months] == [
        (0, 0, 0),
        (0, 0, 0),
        (0, 0, 0),
        (1, 1, 1),
        (1, 1, 1),
        (1, 0, 0),
    ]
    assert [h["month"] for h in report["history"]] == [m["month"] for m in months[:-1]]
    assert [h["done"]["measures_assessed"] for h in report["history"]] == [0, 0, 0, 1, 0]
    assert report["done"]["measures_assessed"] == 1
    earlier = client.get(
        f"/api/v1/orgs/{org}/report?month={months[-2]['month']}", headers=owner
    ).json()
    last = {f["key"]: f for f in earlier["frameworks"]}[pack]["months"][-1]
    assert (last["assessed"], last["implemented"]) == (1, 1)
    assert earlier["status_is_current"] is False


def test_what_the_organization_does_not_use_is_left_out(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    root = f"/api/v1/orgs/{org}"
    empty = client.get(f"{root}/report", headers=owner).json()
    assert (empty["actions"], empty["risks"], empty["objectives"]) == (None, [], [])
    assert empty["register_risks"] is None
    today = local_today()
    for title, due in (("Tarde", today - timedelta(days=1)), ("A tiempo", today)):
        response = client.post(
            base(org, pack) + "/corrective-actions",
            json={"title": title, "due_on": due.isoformat(), "requirement_codes": []},
            headers=owner,
        )
        assert response.status_code == 201, response.text
    goal = {
        "title": "t",
        "indicator": "i",
        "unit": "horas",
        "direction": "at_most",
        "target": 8,
        "due_on": today.isoformat(),
    }
    assert client.post(f"{root}/objectives", json=goal, headers=owner).status_code == 201
    report = client.get(f"{root}/report", headers=owner).json()
    assert report["actions"] == {"open": 2, "overdue": 1, "closed": 0}
    assert [o["title"] for o in report["objectives"]] == ["t"]
    late = today - timedelta(days=1)
    assert report["work_overdue"] == (late.month == today.month)
    before = client.get(f"{root}/report?month={add_months(today, -1):%Y-%m}", headers=owner).json()
    assert before["work_overdue"] == (late.month != today.month)


def test_a_measure_has_evidence_on_its_control_or_cited_by_its_assessment(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    key, control = mapped  # the control is behind m.cat only
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])

    def without() -> list[int]:
        report = client.get(f"/api/v1/orgs/{org}/report", headers=owner).json()
        return [m["unevidenced"] for m in report["frameworks"][0]["months"]][-2:]

    def save(code: str, **changes: object) -> None:
        url = f"{base(org, key)}/register/{code}"
        assert client.post(url, json=assessment(**changes), headers=owner).status_code == 201

    for code in ("m.cat", "m.none"):
        save(code)
    with superuser.begin() as conn:  # both were implemented before last month ended
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(
            text(
                "UPDATE requirement_assessments SET recorded_at = recorded_at"
                " - interval '40 days' WHERE organization_id = :o"
            ),
            {"o": org},
        )
    assert without() == [2, 2]
    recorded = client.post(
        f"/api/v1/orgs/{org}/controls/{control}/evidence",
        json={
            "submission_id": str(uuid.uuid4()),
            "title": "Acta",
            "statement": "Copia de la revisión.",
            "reference_url": None,
        },
        headers=owner,
    )
    assert recorded.status_code == 201, recorded.text
    assert without() == [2, 1]  # it was not there when last month ended
    save("m.none", evidence_statement_ids=[recorded.json()["id"]])
    assert without() == [2, 0]


def test_the_report_and_the_review_read_the_risk_register(register: Register) -> None:
    high = register.risk("Alto")
    register.risk("Sin valorar", category="legal")
    register.post(f"/risks/{register.risk('Cerrado')}/close", note="Fin")
    register.judge(high, **HIGH)

    def shown() -> dict[str, Any]:
        found: dict[str, Any] = register.get("/report", "auditor")["register_risks"]
        return found

    def line(category: str, above: int | None, unevaluated: int) -> dict[str, Any]:
        counts = {"open": 1, "above": above, "unevaluated": unevaluated, "review_overdue": 0}
        return {"category": category, **counts}

    # with no limit nobody can say what is above it
    assert shown()["categories"] == [line("legal", None, 1), line("financial", None, 0)]
    assert (shown()["above"], shown()["undecided"]) == ([], 0)
    register.limit(financial="B")
    found = shown()
    assert found["categories"] == [line("legal", None, 1), line("financial", 1, 0)]
    assert [(r["title"], r["category"], r["treatment"]) for r in found["above"]] == [
        ("Alto", "financial", JUDGED["treatment"])
    ]
    assert found["undecided"] == 1
    accept = {"treatment": "accept", "accepted_by": "Marta Ruiz", "rationale": "Seguro"}
    register.judge(high, **HIGH, **accept)
    accepted = shown()
    assert (len(accepted["above"]), accepted["undecided"]) == (1, 0)  # still above, but decided
    review = {"title": "Revisión", "kind": "management_review", "held_on": f"{local_today()}"}
    assert register.post("/meetings", **review)["figures"]["register_risks"] == accepted
