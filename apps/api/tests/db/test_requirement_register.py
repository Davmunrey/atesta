"""Requirement register and statement of applicability (requirement-register spec), on real
PostgreSQL with RLS."""

import csv
import io
import json
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.identity.activity import chart_days
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from .conftest import auth
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog

CATEGORY = {
    "selection_basis": "categoría · Todas",
    "selection_rules": [
        {"level": "BÁSICA", "rule": "n.a."},
        {"level": "MEDIA", "rule": "aplica"},
        {"level": "ALTA", "rule": "+ R1"},
    ],
}
DIMENSION = {
    "selection_basis": "nivel · C T",
    "selection_rules": [
        {"level": "BAJO", "rule": "aplica"},
        {"level": "MEDIO", "rule": "+ R1"},
        {"level": "ALTO", "rule": "+ R1+R2"},
    ],
}
SCOPE = {"categoría": "MEDIA", "nivel": {"C": "BAJO", "T": "MEDIO"}}


@pytest.fixture
def pack(superuser: Engine, overview_catalog: dict[str, str]) -> Iterator[str]:
    key = overview_catalog["active"]
    with superuser.begin() as conn:
        for code, attributes in (("m.cat", CATEGORY), ("m.dim", DIMENSION), ("m.none", {})):
            conn.execute(
                text(
                    "INSERT INTO requirements (framework_key, code, title_es, title_en, source,"
                    " attributes) VALUES (:k, :c, 'Medida sintética', NULL, 'synthetic',"
                    " CAST(:a AS jsonb))"
                ),
                {"k": key, "c": code, "a": json.dumps(attributes)},
            )
    yield key
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM requirements WHERE framework_key = :k"), {"k": key})


def base(org: str, framework: str) -> str:
    return f"/api/v1/orgs/{org}/frameworks/{framework}"


def assessment(**changes: Any) -> dict[str, Any]:
    return {
        "applicability": "applies",
        "implementation": "implemented",
        "regularly_reviewed": True,
        "performed_by": "Responsable de sistemas",
        "performed_on": "2026-11-20",
        "notes": "Revisado en el comité de seguridad.",
        **changes,
    }


def _scoped(client: TestClient, superuser: Engine, pack: str) -> tuple[str, dict[str, str]]:
    org, subs = org_with(client, superuser, ana="member")
    response = client.post(
        base(org, pack) + "/scope", json={"axis_values": SCOPE}, headers=auth(subs["owner"])
    )
    assert response.status_code == 201, response.text
    return org, subs


def test_scope_proposals_follow_the_pack_rules(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    register = client.get(base(org, pack) + "/register", headers=auth(subs["ana"])).json()
    proposals = {item["code"]: item["proposal"] for item in register["items"]}
    plain = {"source": None, "criterion": None}  # no profile in the scope
    assert proposals["m.cat"] == {
        "decision": "applies",
        "rule": "aplica",
        "level": "MEDIA",
        **plain,
    }
    # C is BAJO and T is MEDIO: the highest listed dimension decides.
    assert proposals["m.dim"] == {"decision": "applies", "rule": "+ R1", "level": "MEDIO", **plain}
    assert proposals["m.none"]["decision"] == "undecided"
    assert register["axes"]["categoría"]["levels"] == ["BÁSICA", "MEDIA", "ALTA"]
    assert events(superuser, org, "framework.scope_recorded") == 1


def test_a_scope_with_undeclared_levels_is_refused(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    for bad in ({"categoría": "MEDIUM"}, {"nivel": {"Z": "ALTO"}}, {"other": "x"}):
        response = client.post(
            base(org, pack) + "/scope", json={"axis_values": bad}, headers=auth(subs["owner"])
        )
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "compliance.scope_invalid"


def test_an_admin_records_an_assessment_and_members_read_it(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/register/m.cat"
    assert client.post(url, json=assessment(), headers=auth(subs["ana"])).status_code == 403
    response = client.post(url, json=assessment(), headers=auth(subs["owner"]))
    assert response.status_code == 201, response.text
    item = next(
        i
        for i in client.get(base(org, pack) + "/register", headers=auth(subs["ana"])).json()[
            "items"
        ]
        if i["code"] == "m.cat"
    )
    assert item["assessment"]["implementation"] == "implemented"
    assert item["assessment"]["performed_by"] == "Responsable de sistemas"


def test_a_decision_against_the_proposal_needs_a_justification(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    url = base(org, pack) + "/register/m.cat"  # the proposal is "applies"
    refused = client.post(
        url, json=assessment(applicability="not_applicable"), headers=auth(subs["owner"])
    )
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "compliance.justification_required"
    accepted = client.post(
        url,
        json=assessment(
            applicability="not_applicable", justification="El sistema no presta ese servicio."
        ),
        headers=auth(subs["owner"]),
    )
    assert accepted.status_code == 201, accepted.text


def test_evidence_from_another_organization_is_refused(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    response = client.post(
        base(org, pack) + "/register/m.cat",
        json=assessment(evidence_statement_ids=[str(uuid.uuid4())]),
        headers=auth(subs["owner"]),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "compliance.evidence_not_found"


def test_an_unknown_requirement_or_framework_is_not_found(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    headers = auth(subs["owner"])
    assert (
        client.post(
            base(org, pack) + "/register/nope", json=assessment(), headers=headers
        ).status_code
        == 404
    )
    assert client.get(base(org, "nope") + "/register", headers=headers).status_code == 404


def test_audit_metadata_carries_no_free_text(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    secret = "Texto del cliente que no debe salir del registro"
    client.post(
        base(org, pack) + "/register/m.cat",
        json=assessment(notes=secret, performed_by="Ana"),
        headers=auth(subs["owner"]),
    )
    client.post(
        base(org, pack) + "/assessment-reviews",
        json={
            "reviewer_name": "Ana",
            "reviewer_role": "Responsable de la seguridad",
            "reviewed_on": "2026-11-21",
            "conclusions": secret,
            "corrective_actions": secret,
        },
        headers=auth(subs["owner"]),
    )
    with superuser.connect() as conn:
        rows = conn.execute(
            text("SELECT action, metadata::text FROM audit_events WHERE organization_id = :o"),
            {"o": org},
        ).all()
    actions = {action for action, _ in rows}
    assert {"requirement.assessed", "framework.assessment_reviewed"} <= actions
    assert all(secret not in metadata and "Ana" not in metadata for _, metadata in rows)


def test_the_review_is_recorded_and_listed(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    review = {
        "reviewer_name": "Ana Pérez",
        "reviewer_role": "Responsable de la seguridad",
        "reviewed_on": "2026-11-21",
        "conclusions": "Autoevaluación revisada.",
        "corrective_actions": "Completar op.exp.2 antes de marzo.",
    }
    url = base(org, pack) + "/assessment-reviews"
    assert client.post(url, json=review, headers=auth(subs["ana"])).status_code == 403
    assert client.post(url, json=review, headers=auth(subs["owner"])).status_code == 201
    listed = client.get(url, headers=auth(subs["ana"])).json()
    assert [r["reviewer_role"] for r in listed] == ["Responsable de la seguridad"]
    register = client.get(base(org, pack) + "/register", headers=auth(subs["ana"])).json()
    assert register["review"]["conclusions"] == "Autoevaluación revisada."


def test_the_statement_of_applicability_exports_every_requirement(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    client.post(
        base(org, pack) + "/register/m.dim",
        json=assessment(notes='=HYPERLINK("x")', justification="=cmd|' /C calc'!A0"),
        headers=auth(subs["owner"]),
    )
    statement = client.get(base(org, pack) + "/applicability", headers=auth(subs["ana"])).json()
    assert [r["code"] for r in statement["rows"]] == ["m.cat", "m.dim", "m.none"]
    assert "Not a certification" in statement["statement"]
    assert set(statement["signer"].values()) == {None}
    assert [r["decided_by_person"] for r in statement["rows"]] == [False, True, False]

    response = client.get(base(org, pack) + "/applicability.csv", headers=auth(subs["ana"]))
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.text)))
    header = next(i for i, row in enumerate(rows) if row and row[0] == "Code")
    data = rows[header + 1 :]
    assert len(data) == 3
    assert all(not cell.startswith(("=", "+", "-", "@")) for row in data for cell in row)
    assert events(superuser, org, "framework.applicability_exported") == 2


def test_recording_assessments_never_changes_a_score(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    client.post(base(org, pack) + "/register/m.cat", json=assessment(), headers=auth(subs["owner"]))
    with superuser.connect() as conn:
        snapshots = conn.execute(
            text("SELECT count(*) FROM score_snapshots WHERE organization_id = :o"), {"o": org}
        ).scalar_one()
        jobs = conn.execute(
            text(
                "SELECT count(*) FROM procrastinate_jobs WHERE args->>'organization_id' = :o"
                " AND queue_name <> 'notifications'"  # the org's daily notice chain
            ),
            {"o": org},
        ).scalar_one()
    assert (snapshots, jobs) == (0, 0)


@pytest.mark.parametrize("table", ["framework_scopes", "requirement_assessments"])
def test_register_rows_are_append_only(
    client: TestClient, superuser: Engine, app_engine: Engine, pack: str, table: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    client.post(base(org, pack) + "/register/m.cat", json=assessment(), headers=auth(subs["owner"]))
    with app_engine.connect() as conn:
        tx = conn.begin()
        conn.execute(text("SELECT set_config('app.organization_id', :o, true)"), {"o": org})
        with pytest.raises(DBAPIError):
            conn.execute(text(f"UPDATE {table} SET framework_key = 'x'"))  # noqa: S608 - fixed names  # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text - fixed table names, no user input
        tx.rollback()


# --- insights: owners, history, trend, activity (insights spec) ------------------------------


def _uid(client: TestClient, sub: str) -> str:
    return str(client.get("/api/v1/me", headers=auth(sub)).json()["id"])


def test_an_admin_assigns_an_owner_and_a_due_date_and_can_clear_them(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    ana = _uid(client, subs["ana"])
    url = base(org, pack) + "/register/m.cat/assignment"
    body = {"owner_user_id": ana, "due_on": "2026-12-31"}
    assert client.post(url, json=body, headers=auth(subs["ana"])).status_code == 403
    assert client.post(url, json=body, headers=auth(subs["owner"])).status_code == 201
    items = client.get(base(org, pack) + "/register", headers=auth(subs["ana"])).json()["items"]
    item = next(i for i in items if i["code"] == "m.cat")
    assert (item["assignment"]["owner_user_id"], item["assignment"]["due_on"]) == (
        ana,
        "2026-12-31",
    )
    cleared = {"owner_user_id": None, "due_on": None}
    assert client.post(url, json=cleared, headers=auth(subs["owner"])).status_code == 201
    items = client.get(base(org, pack) + "/register", headers=auth(subs["ana"])).json()["items"]
    assert next(i for i in items if i["code"] == "m.cat")["assignment"] is None
    with superuser.connect() as conn:
        details = (
            conn.execute(
                text(
                    "SELECT metadata::text FROM audit_events WHERE organization_id = :o"
                    " AND action = 'requirement.assigned'"
                ),
                {"o": org},
            )
            .scalars()
            .all()
        )
    assert len(details) == 2 and all("@" not in d for d in details)


def test_only_a_member_of_the_organization_can_own_a_requirement(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    _, outsider_subs = org_with(client, superuser)
    outsider = _uid(client, outsider_subs["owner"])
    response = client.post(
        base(org, pack) + "/register/m.cat/assignment",
        json={"owner_user_id": outsider},
        headers=auth(subs["owner"]),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "compliance.owner_not_member"


def test_an_admin_assigns_many_requirements_in_one_step(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    ana = _uid(client, subs["ana"])
    url = base(org, pack) + "/assignments"
    codes = ["m.cat", "m.dim", "m.cat"]  # a repeated code counts once
    body = {"requirement_codes": codes, "owner_user_id": ana, "due_on": "2026-12-31"}
    assert client.post(url, json=body, headers=auth(subs["ana"])).status_code == 403
    response = client.post(url, json=body, headers=auth(subs["owner"]))
    assert (response.status_code, response.json()) == (201, {"assigned": 2})
    items = client.get(base(org, pack) + "/register", headers=auth(subs["ana"])).json()["items"]
    owned = {i["code"]: i["assignment"]["due_on"] for i in items if i["assignment"]}
    assert owned == {"m.cat": "2026-12-31", "m.dim": "2026-12-31"}
    with superuser.connect() as conn:
        targets = conn.execute(
            text(
                "SELECT target_id FROM audit_events WHERE organization_id = :o"
                " AND action = 'requirement.assigned'"
            ),
            {"o": org},
        ).scalars()
        assert sorted(targets) == [f"{pack}:m.cat", f"{pack}:m.dim"]


def test_assigning_many_changes_nothing_when_one_part_is_wrong(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    _, other_subs = org_with(client, superuser)
    url = base(org, pack) + "/assignments"
    owner = _uid(client, subs["owner"])
    outsider = _uid(client, other_subs["owner"])

    def post(codes: list[str], user: str) -> int:
        body = {"requirement_codes": codes, "owner_user_id": user}
        return int(client.post(url, json=body, headers=auth(subs["owner"])).status_code)

    assert post(["m.cat", "m.unknown"], owner) == 404
    assert post(["m.cat", "m.dim"], outsider) == 422
    assert post([], owner) == 422
    body = {"requirement_codes": ["m.cat"], "owner_user_id": outsider}
    assert client.post(url, json=body, headers=auth(other_subs["owner"])).status_code in (403, 404)
    items = client.get(base(org, pack) + "/register", headers=auth(subs["owner"])).json()["items"]
    assert all(i["assignment"] is None for i in items)


def test_history_replays_assessments_day_by_day(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    owner = _uid(client, subs["owner"])
    with superuser.begin() as conn:
        for code, days_ago, implementation in (
            ("m.cat", 3, "not_implemented"),
            ("m.cat", 1, "implemented"),
            ("m.dim", 2, "partially_implemented"),
        ):
            conn.execute(
                text(
                    "INSERT INTO requirement_assessments (id, organization_id, framework_key,"
                    " requirement_code, applicability, implementation, regularly_reviewed,"
                    " recorded_by, recorded_at) VALUES (gen_random_uuid(), :o, :f, :c, 'applies',"
                    " :i, false, :u, now() - make_interval(days => :d))"
                ),
                {"o": org, "f": pack, "c": code, "i": implementation, "u": owner, "d": days_ago},
            )
    points = client.get(base(org, pack) + "/register/history", headers=auth(subs["ana"])).json()
    assert len(points) == 4
    assert [p["assessed"] for p in points] == [1, 2, 2, 2]
    assert [p["implemented"] for p in points] == [0, 0, 1, 1]


def test_trend_is_empty_without_recorded_snapshots(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    assert client.get(base(org, pack) + "/trend", headers=auth(subs["ana"])).json() == []


def test_activity_is_for_admins_and_carries_no_metadata(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _scoped(client, superuser, pack)
    client.post(
        base(org, pack) + "/register/m.cat",
        json=assessment(notes="Texto privado del cliente"),
        headers=auth(subs["owner"]),
    )
    url = f"/api/v1/orgs/{org}/activity"
    assert client.get(url, headers=auth(subs["ana"])).status_code == 403
    activity = client.get(url, headers=auth(subs["owner"])).json()
    assert activity["days"] == 30 and len(activity["daily"]) in (30, 31, 32)  # clock changes
    assert sum(d["count"] for d in activity["daily"]) >= 3  # org created, scope, assessment
    actions = {e["action"] for e in activity["events"]}
    assert {"org.created", "framework.scope_recorded", "requirement.assessed"} <= actions
    assert all(
        set(e) == {"occurred_at", "actor_email", "actor_kind", "action", "target_type", "target_id"}
        for e in activity["events"]
    )
    assert any(e["actor_email"] for e in activity["events"])
    assert "Texto privado" not in str(activity)
    ninety = client.get(url + "?days=90", headers=auth(subs["owner"]))
    assert ninety.status_code == 200, ninety.text  # a real query string
    now = datetime.now(UTC)  # 91 days, or one fewer for an hour a day after a clock change
    expected = chart_days(now - timedelta(days=90), now)
    assert [d["day"] for d in ninety.json()["daily"]] == [day.isoformat() for day in expected]
    assert client.get(url + "?days=30", headers=auth(subs["owner"])).status_code == 200
    assert client.get(url + "?days=7", headers=auth(subs["owner"])).status_code == 422


# --- scope profiles (issue 227) -------------------------------------------------------------

PROFILE = {
    "key": "small_it",
    "title_es": "Perfil sintético",
    "title_en": "Synthetic profile",
    "summary_es": "Resumen propio.",
    "summary_en": "Own summary.",
    "refs": [{"guide": "Guía sintética", "edition": "2026-11", "section": "4", "page": 8}],
    "levels": {"m.cat": "BÁSICA", "m.dim": "n.a.", "m.none": "BAJO"},
    "criteria": {"m.dim": {"section": "5.8", "page": 13}},
    "reviewed_by": None,
    "reviewed_on": None,
}


@pytest.fixture
def profiled(superuser: Engine, pack: str) -> str:
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
            {"k": pack, "a": json.dumps({"scope_profiles": [PROFILE]})},
        )
    return pack


def test_a_profile_in_the_scope_proposes_every_requirement_with_its_reference(
    client: TestClient, superuser: Engine, profiled: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    scope = {**SCOPE, "profile": "small_it"}
    recorded = client.post(
        base(org, profiled) + "/scope", json={"axis_values": scope}, headers=auth(subs["owner"])
    )
    assert recorded.status_code == 201, recorded.text
    register = client.get(base(org, profiled) + "/register", headers=auth(subs["ana"])).json()
    assert [p["key"] for p in register["profiles"]] == ["small_it"]
    assert register["profiles"][0]["refs"][0]["page"] == 8
    proposals = {item["code"]: item["proposal"] for item in register["items"]}
    source = {"guide": "Guía sintética", "edition": "2026-11", "section": "4", "page": 8}
    assert proposals["m.cat"] == {
        "decision": "applies",
        "rule": "BÁSICA",
        "level": "small_it",
        "source": source,
        "criterion": None,
    }
    assert proposals["m.dim"]["decision"] == "not_applicable"  # the rules would say applies
    assert proposals["m.dim"]["criterion"] == {**source, "section": "5.8", "page": 13}
    assert proposals["m.none"]["decision"] == "applies"  # no selection rule, but the profile
    statement = client.get(base(org, profiled) + "/applicability", headers=auth(subs["ana"]))
    assert statement.json()["scope"]["profile"] == "small_it"


def test_an_unknown_profile_is_refused(
    client: TestClient, superuser: Engine, profiled: str
) -> None:
    org, subs = org_with(client, superuser)
    for bad in ({"profile": "other"}, {"profile": {"small_it": "x"}}):
        response = client.post(
            base(org, profiled) + "/scope", json={"axis_values": bad}, headers=auth(subs["owner"])
        )
        assert (response.status_code, response.json()["detail"]["code"]) == (
            422,
            "compliance.scope_invalid",
        )


def test_a_decision_against_the_profile_needs_a_justification(
    client: TestClient, superuser: Engine, profiled: str
) -> None:
    org, subs = org_with(client, superuser)
    client.post(
        base(org, profiled) + "/scope",
        json={"axis_values": {"profile": "small_it"}},
        headers=auth(subs["owner"]),
    )
    url = base(org, profiled) + "/register/m.dim"  # the profile says n.a.
    refused = client.post(url, json=assessment(), headers=auth(subs["owner"]))
    assert refused.json()["detail"]["code"] == "compliance.justification_required"
    justified = assessment(justification="Prestamos un servicio del anexo I de NIS2.")
    assert client.post(url, json=justified, headers=auth(subs["owner"])).status_code == 201


def test_the_register_returns_the_packs_scope_guide(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    guide = {
        "axis": "nivel",
        "category_axis": "categoría",
        "category_by_level": {"BAJO": "BÁSICA"},
        "steps": [{"asset": "information", "key": "C", "es": "¿Qué daño?", "en": "What harm?",
                   "ref": PROFILE["refs"][0]}],
        "notes": [],
        "reviewed_by": None,
        "reviewed_on": None,
    }  # fmt: skip
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
            {"k": pack, "a": json.dumps({"scope_guide": guide})},
        )
    org, subs = org_with(client, superuser)
    register = client.get(base(org, pack) + "/register", headers=auth(subs["owner"])).json()
    assert register["scope_guide"]["steps"][0]["key"] == "C"
    assert register["scope_guide"]["category_by_level"] == {"BAJO": "BÁSICA"}
    assert register["profiles"] == []


BASIC = {"categoría": "BÁSICA", "nivel": {"C": "BAJO", "T": "BAJO"}}  # m.cat is "n.a." here


def _basic(client: TestClient, superuser: Engine, pack: str) -> tuple[str, dict[str, str]]:
    org, subs = org_with(client, superuser, ana="member")
    response = client.post(
        base(org, pack) + "/scope", json={"axis_values": BASIC}, headers=auth(subs["owner"])
    )
    assert response.status_code == 201, response.text
    return org, subs


def _decisions(client: TestClient, org: str, sub: str, pack: str) -> dict[str, Any]:
    rows = client.get(base(org, pack) + "/applicability", headers=auth(sub)).json()["rows"]
    return {r["code"]: (r["decision"], r["decided_by_person"]) for r in rows}


def test_an_admin_confirms_the_excluded_measures_in_one_step(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _basic(client, superuser, pack)
    url = base(org, pack) + "/exclusions"
    body = {"requirement_codes": ["m.cat", "m.cat"], "justification": " Categoría BÁSICA. "}
    assert client.post(url, json=body, headers=auth(subs["ana"])).status_code == 403
    assert _decisions(client, org, subs["owner"], pack)["m.cat"] == ("not_applicable", False)
    response = client.post(url, json=body, headers=auth(subs["owner"]))
    assert (response.status_code, response.json()) == (201, {"confirmed": 1})
    assert _decisions(client, org, subs["owner"], pack)["m.cat"] == ("not_applicable", True)
    register = client.get(base(org, pack) + "/register", headers=auth(subs["ana"])).json()
    item = next(i for i in register["items"] if i["code"] == "m.cat")
    assert item["assessment"]["justification"] == "Categoría BÁSICA."
    assert item["assessment"]["recorded_by"] == _uid(client, subs["owner"])
    assert events(superuser, org, "requirement.assessed") == 1


def test_only_what_the_rules_exclude_can_be_confirmed_and_all_or_nothing(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _basic(client, superuser, pack)

    def post(codes: list[str], justification: str = "Categoría BÁSICA.") -> tuple[int, str]:
        response = client.post(
            base(org, pack) + "/exclusions",
            json={"requirement_codes": codes, "justification": justification},
            headers=auth(subs["owner"]),
        )
        detail = response.json().get("detail")
        return response.status_code, detail["code"] if isinstance(detail, dict) else ""

    assert post(["m.cat", "m.dim"]) == (409, "compliance.exclusion_changed")  # m.dim applies
    assert post(["m.cat", "m.none"]) == (409, "compliance.exclusion_changed")  # undecided
    assert post(["m.cat", "m.zzz"]) == (404, "compliance.requirement_not_found")
    assert post(["m.cat"], "  ")[0] == 422
    assert events(superuser, org, "requirement.assessed") == 0
    assert post(["m.cat"])[0] == 201
    assert post(["m.cat"]) == (409, "compliance.exclusion_changed")  # already decided


def test_the_statement_and_register_follow_the_official_order(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO requirements (framework_key, code, title_es, source, attributes)"
                " VALUES (:k, 'z.10', 'Diez', 'synthetic', '{}'),"
                " (:k, 'z.2', 'Dos', 'synthetic', '{}')"
            ),
            {"k": pack},
        )
        groups = json.dumps({"groups_es": [{"prefix": "z", "title": "Primero"}]})
        before = conn.execute(
            text("SELECT attributes FROM frameworks WHERE key = :k"), {"k": pack}
        ).scalar_one()
        conn.execute(
            text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
            {"a": groups, "k": pack},
        )
    try:
        expected = ["z.2", "z.10", "m.cat", "m.dim", "m.none"]
        owner = auth(subs["owner"])
        for path, field in (
            ("/applicability", "rows"),
            ("/register", "items"),
            ("/dossier", "requirements"),
            ("", "requirements"),
        ):
            read = client.get(base(org, pack) + path, headers=owner)
            assert read.status_code == 200, read.text
            assert [r["code"] for r in read.json()[field]] == expected, path
    finally:
        with superuser.begin() as conn:
            conn.execute(
                text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
                {"a": json.dumps(before), "k": pack},
            )


def test_a_measure_with_its_own_criteria_is_never_set_aside_in_one_step(
    client: TestClient, superuser: Engine, profiled: str
) -> None:
    """The profile reads n.a. for m.dim, but its guide says when it does apply: a person judges."""
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    scope = {"axis_values": {**SCOPE, "profile": "small_it"}}
    client.post(base(org, profiled) + "/scope", json=scope, headers=owner)
    counts = client.get(f"/api/v1/orgs/{org}/readiness", headers=owner).json()
    assert next(c for c in counts if c["key"] == profiled)["to_confirm"] == 0
    response = client.post(
        base(org, profiled) + "/exclusions",
        json={"requirement_codes": ["m.dim"], "justification": "Perfil adoptado."},
        headers=owner,
    )
    assert response.status_code == 409


def test_confirming_waits_for_an_assessment_being_saved_and_never_covers_it(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = _basic(client, superuser, pack)
    owner = _uid(client, subs["owner"])
    body = {"requirement_codes": ["m.cat"], "justification": "Categoría BÁSICA."}
    with ThreadPoolExecutor(1) as pool, superuser.connect() as other:
        other.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"register:{org}:{pack}"},
        )
        other.execute(
            text(
                "INSERT INTO requirement_assessments (id, organization_id, framework_key,"
                " requirement_code, applicability, implementation, regularly_reviewed,"
                " justification, recorded_by) VALUES (gen_random_uuid(), :o, :k, 'm.cat',"
                " 'applies', 'implemented', false, '', :u)"
            ),
            {"o": org, "k": pack, "u": owner},
        )
        url = base(org, pack) + "/exclusions"
        waiting = pool.submit(client.post, url, json=body, headers=auth(subs["owner"]))
        with pytest.raises(TimeoutError):
            waiting.result(timeout=1)
        other.commit()
        assert waiting.result(timeout=10).status_code == 409
    assert _decisions(client, org, subs["owner"], pack)["m.cat"] == ("applies", True)
