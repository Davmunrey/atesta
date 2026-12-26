"""Audit rehearsals (audit-rehearsal spec), on real PostgreSQL with RLS."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from atesta_api.modules.compliance.training_catalog import training_guides
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_account_reading import LUIS, Systems
from .test_account_reading import systems as systems
from .test_corrective_actions import uid
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_removal_checks import Review
from .test_requirement_register import assessment
from .test_routines_b import CLOCKS
from .test_routines_b import clock_pack as clock_pack

TODAY = datetime.now(ZoneInfo("Europe/Madrid")).date()
REF = {"guide": "Synthetic guide", "edition": "2026-04", "section": "6.2", "page": 32}
ITEMS = [{"es": f"Prueba {n}", "en": f"Proof {n}", "ref": REF} for n in range(5)]
# The common controls the registers write to, each behind one measure of the synthetic pack.
REGISTERS = {
    "reg.access": "ctl.access_review",
    "reg.training": "ctl.people_awareness",
    "reg.policies": "ctl.security_governance",
    "reg.suppliers": "ctl.supplier_cloud_review",
    "reg.continuity": "ctl.continuity_restore",
    "reg.risk": "ctl.risk_analysis",
    "reg.incidents": "ctl.incident_response",
    "reg.audits": "ctl.internal_audit_review",
}


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


@pytest.fixture
def pack(superuser: Engine, overview_catalog: dict[str, str]) -> Iterator[str]:
    """Eight measures in `doc`, each with its own control and the guide's list, and one measure
    per register in `reg`."""
    key, suffix = overview_catalog["active"], uuid.uuid4().hex[:8]
    controls = {f"doc.{n}": f"ctl.rehearsal_{suffix}_{n}" for n in range(1, 9)} | REGISTERS
    attributes = {
        "official_text_es": "Texto sintético.",
        "section": "1",
        "source_sha256": "c" * 64,
        "expected_evidence": {"reviewed_by": None, "items": ITEMS},
    }
    with superuser.begin() as conn:
        for code, control in controls.items():
            conn.execute(
                text(
                    "INSERT INTO requirements (framework_key, code, title_es, title_en, source,"
                    " attributes) VALUES (:f, :c, 'Medida sintética', NULL, 'synthetic',"
                    " CAST(:a AS jsonb))"
                ),
                {"f": key, "c": code, "a": json.dumps(attributes)},
            )
            conn.execute(
                text(
                    "INSERT INTO controls (key, title_es, title_en, description_es, description_en,"
                    " manual) VALUES (:k, 'c', 'c', 'c', 'c', true) ON CONFLICT DO NOTHING"
                ),
                {"k": control},
            )
            conn.execute(
                text(
                    "INSERT INTO mappings (framework_key, requirement_code, control_key, rationale,"
                    " source) VALUES (:f, :c, :k, 'candidate', 'synthetic')"
                ),
                {"f": key, "c": code, "k": control},
            )
    yield key
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM mappings WHERE framework_key = :k"), {"k": key})
        conn.execute(text("DELETE FROM requirements WHERE framework_key = :k"), {"k": key})


class Org:
    """One organization's endpoints, as its owner unless told otherwise."""

    def __init__(self, client: TestClient, org: str, me: str, pack: str) -> None:
        self.client, self.me, self.pack = client, me, pack
        self.id, self.url = org, f"/api/v1/orgs/{org}"

    def send(self, path: str, body: Any = None, method: str = "POST", sub: str = "") -> Any:
        return self.client.request(method, self.url + path, json=body, headers=auth(sub or self.me))

    def ok(self, path: str, body: Any = None, method: str = "POST", sub: str = "") -> Any:
        response = self.send(path, body, method, sub)
        assert response.status_code in (200, 201), response.text
        return response.json()

    def refused(self, path: str, body: Any = None, sub: str = "") -> tuple[int, str]:
        response = self.send(path, body, sub=sub)
        return response.status_code, response.json()["detail"]["code"]

    def declare(self, code: str, **changes: Any) -> None:
        self.ok(
            f"/frameworks/{self.pack}/register/{code}",
            assessment(**{"justification": "Decidido", **changes}),
        )

    def evidence(self, control: str, link: str | None = "https://example.test/a") -> str:
        body = {
            "submission_id": str(uuid.uuid4()),
            "title": "Procedimiento",
            "statement": "Aprobado por el comité.",
            "reference_url": link,
        }
        return str(self.ok(f"/controls/{control}/evidence", body)["id"])

    def rehearse(self, size: int = 100, **body: Any) -> Any:
        return self.ok("/audit-rehearsals", body or {"framework_key": self.pack, "size": size})


def kinds(rehearsal: Any, code: str | None) -> set[str]:
    """What the records raise about a measure."""
    return {
        q["kind"]
        for q in rehearsal["questions"]
        if q["requirement_code"] == code and q["kind"] != "expected"
    }


@pytest.fixture
def org(client: TestClient, superuser: Engine, pack: str) -> Org:
    made, subs = org_with(client, superuser)
    return Org(client, made, subs["owner"], pack)


def control_of(superuser: Engine, pack: str, code: str) -> str:
    with superuser.connect() as conn:
        return str(
            conn.execute(
                text(
                    "SELECT control_key FROM mappings"
                    " WHERE framework_key = :f AND requirement_code = :c"
                ),
                {"f": pack, "c": code},
            ).scalar_one()
        )


def test_atesta_picks_the_sample_and_repeating_covers_the_rest(org: Org) -> None:
    first, second = org.rehearse(8), org.rehearse(8)
    one, two = ({m["code"] for m in r["sample"]} for r in (first, second))
    assert (len(one), len(two), one & two) == (8, 8, set())
    assert {m["reason"] for m in first["sample"]} == {"group", "random"}
    assert [m["code"] for m in first["sample"]] == sorted(one)  # the official order
    listed = org.ok("/audit-rehearsals", method="GET")
    assert [r["id"] for r in listed["rehearsals"]] == [second["id"], first["id"]]
    mine = next(f for f in listed["frameworks"] if f["key"] == org.pack)
    assert (mine["measures"], mine["rehearsed"]) == (16, 16)
    org.declare("doc.1")
    listed = org.ok("/audit-rehearsals", method="GET")
    assert listed["frameworks"][0]["key"] == org.pack  # where the work is


def test_a_measure_left_out_is_never_picked(org: Org) -> None:
    org.declare("doc.1", applicability="not_applicable")
    assert "doc.1" not in {m["code"] for m in org.rehearse()["sample"]}


def test_what_the_records_would_not_stand_up_to(org: Org, superuser: Engine) -> None:
    def control(n: int) -> str:
        return control_of(superuser, org.pack, f"doc.{n}")

    # 1: nobody has said anything. 2: no evidence. 3: only words. 4: over a year old. 5: good.
    # 6: a gap with no plan. 7: a gap with a plan. 8: its own review says no.
    for n in (2, 3, 4, 5, 8):
        org.declare(f"doc.{n}")
    for n in (6, 7):
        org.declare(f"doc.{n}", implementation="partially_implemented")
    org.evidence(control(3), link=None)
    for n in (4, 5, 8):
        org.evidence(control(n))
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE evidence SET collected_at = now() - interval '400 days' WHERE id IN"
                " (SELECT evidence_id FROM evidence_controls WHERE organization_id = :o"
                " AND control_key = :c)"
            ),
            {"o": org.id, "c": control(4)},
        )
    org.ok(
        f"/frameworks/{org.pack}/corrective-actions",
        {"title": "Cerrar el hueco", "requirement_code": "doc.7"},
    )
    org.ok(
        f"/controls/{control(8)}/reviews",
        {"status": "fail", "rationale": "No se hace", "valid_until": day(90)},
    )
    found = org.rehearse()
    assert {n: kinds(found, f"doc.{n}") for n in range(1, 9)} == {
        1: {"unanswered"},
        2: {"no_evidence"},
        3: {"only_words"},
        4: {"old_evidence"},
        5: set(),
        6: {"gap_without_plan"},
        7: set(),
        8: {"review_says_no"},
    }


def test_evidence_the_assessment_cites_counts(org: Org) -> None:
    cited = org.evidence("ctl.risk_analysis")
    org.declare("doc.1", evidence_statement_ids=[cited])
    assert kinds(org.rehearse(), "doc.1") == set()


def test_a_file_with_malware_is_not_evidence(org: Org, superuser: Engine) -> None:
    org.declare("doc.1")
    held = org.evidence(control_of(superuser, org.pack, "doc.1"))
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO evidence_file_scans (organization_id, evidence_id, status)"
                " VALUES (:o, :e, 'threats_found')"
            ),
            {"o": org.id, "e": held},
        )
    assert kinds(org.rehearse(), "doc.1") == {"no_evidence"}


@pytest.mark.parametrize(
    ("status", "raised"),
    [(None, {"only_words"}), ("unsupported", {"only_words"}), ("no_threats_found", set())],
)
def test_a_file_nobody_can_download_is_nothing_to_show(
    org: Org, superuser: Engine, status: str | None, raised: set[str]
) -> None:
    org.declare("doc.1")
    held = org.evidence(control_of(superuser, org.pack, "doc.1"), link=None)
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE evidence SET source_type = 'upload', sha256 = repeat('a', 64),"
                " storage_key = organization_id || '/a.zip', size_bytes = 1,"
                " media_type = 'application/zip' WHERE id = :e"
            ),
            {"e": held},
        )
        if status:
            conn.execute(
                text(
                    "INSERT INTO evidence_file_scans (organization_id, evidence_id, status)"
                    " VALUES (:o, :e, :s)"
                ),
                {"o": org.id, "e": held, "s": status},
            )
    assert kinds(org.rehearse(), "doc.1") == raised


def test_the_guide_asks_for_three_things_of_what_is_declared_done(org: Org) -> None:
    org.declare("doc.1")
    org.declare("doc.2", implementation="partially_implemented")
    org.declare("doc.3", implementation="not_implemented")
    asked = [q for q in org.rehearse()["questions"] if q["kind"] == "expected"]
    assert sorted(q["requirement_code"] for q in asked) == ["doc.1"] * 3 + ["doc.2"] * 3
    items = [q["detail"]["item"]["es"] for q in asked if q["requirement_code"] == "doc.1"]
    assert items == sorted(set(items))
    assert asked[0]["detail"]["item"]["ref"] == REF


def test_a_training_with_a_list_is_asked_about_who_did_not_complete_it(org: Org) -> None:
    people = [{"full_name": n, "email": f"{n}@example.com"} for n in ("ana", "luis", "eva")]
    org.ok("/training-people", {"people": people})
    course = {"title": "Phishing", "guides": ["phishing"], "closes_on": day(30)}
    listed = org.ok("/training-campaigns", {**course, "audience": "everyone"})
    token = listed["link"].partition("token=")[2]
    answers = {"phishing": list(training_guides()["phishing"].answers)}
    done = org.client.post(
        "/api/v1/training/acknowledge", json={"token": token, "answers": answers, **people[0]}
    )
    assert done.json()["recorded"] is True, done.text

    def asked() -> list[tuple[str, int]]:
        found = org.rehearse()["questions"]
        return [(q["kind"], q["detail"]["count"]) for q in found if "training" in q["kind"]]

    org.declare("reg.training")
    org.ok(f"/training-campaigns/{listed['id']}/close")
    assert asked() == [("training_missing", 2)]


def _access_review(org: Org) -> str:
    review = org.ok(
        "/access-reviews",
        {
            "title": "Revisión de marzo",
            "system": "Directorio",
            "accounts": [{"account": "ana"}, {"account": "leo"}],
        },
    )
    entries = org.ok(f"/access-reviews/{review['id']}", method="GET")["entries"]
    for entry, decision in zip(entries, ("keep", "revoke"), strict=True):
        org.ok(
            f"/access-reviews/{review['id']}/decisions",
            {"entry_id": entry["id"], "decision": decision},
        )
    org.ok(f"/access-reviews/{review['id']}/close")
    return str(review["id"])


SUPPLIER = {
    "name": "Hosting Ejemplo",
    "service": "Alojamiento",
    "criticality": "important",
    "cloud": True,
    "personal_data": False,
    "review_months": 12,
}
SERVICE = {
    "name": "Sede electrónica",
    "purpose": "Atender solicitudes",
    "impact_4h": "low",
    "impact_1d": "moderate",
    "impact_3d": "severe",
    "impact_1w": "severe",
    "tolerated_minutes": 1440,
    "rto_minutes": 480,
    "rpo_minutes": 60,
    "leader": "Marta Ejemplo",
    "plan": "Restaurar la copia.",
    "review_months": 12,
    "test_months": 12,
}


def test_the_thread_leads_to_the_registers(org: Org) -> None:
    for code in REGISTERS:
        org.declare(code)
    review = _access_review(org)
    policy = org.ok(
        "/policies",
        {"title": "Política", "location_url": "https://example.test/p", "review_months": 12},
    )
    supplier = org.ok("/suppliers", SUPPLIER)
    service = org.ok("/continuity", SERVICE)
    audit = org.ok(
        "/internal-audits",
        {"title": "Accesos", "scope": "Altas", "criteria": "Política", "planned_on": day(0)},
    )
    org.ok(
        f"/internal-audits/{audit['id']}/findings",
        {"kind": "minor", "title": "Bajas", "detail": "Dos cuentas"},
    )
    org.ok(
        f"/internal-audits/{audit['id']}/conclude",
        {"finished_on": day(0), "auditor": "M", "independence": "Sí", "conclusion": "Hecha"},
    )
    found = org.rehearse()
    asked = {
        q["kind"]: (q["requirement_code"], q["detail"].get("record_id"), q["detail"].get("count"))
        for q in found["questions"]
        if q["detail"].get("record_id")
    }
    assert asked == {
        "accounts_to_remove": ("reg.access", review, 1),
        "policy_unapproved": ("reg.policies", policy["id"], None),
        "supplier_unreviewed": ("reg.suppliers", supplier["id"], None),
        "supplier_no_contract": ("reg.suppliers", supplier["id"], None),
        "continuity_unapproved": ("reg.continuity", service["id"], None),
        "continuity_untested": ("reg.continuity", service["id"], None),
        "audit_unanswered": ("reg.audits", audit["id"], 1),
    }


def test_registers_no_declared_measure_leads_to_are_not_asked_about(org: Org) -> None:
    org.ok("/suppliers", SUPPLIER)
    org.declare("reg.suppliers", implementation="not_implemented")
    assert kinds(org.rehearse(), "reg.suppliers") == {"gap_without_plan"}


def test_only_the_audits_of_this_framework_are_asked_about(org: Org, clock_pack: str) -> None:
    org.declare("reg.audits")
    for framework in (clock_pack, org.pack):
        audit = org.ok(
            "/internal-audits",
            {
                "title": framework,
                "scope": "Altas",
                "criteria": "Política",
                "planned_on": day(0),
                "frameworks": [framework],
            },
        )
        url = f"/internal-audits/{audit['id']}"
        org.ok(f"{url}/findings", {"kind": "minor", "title": "Bajas", "detail": "Dos"})
        org.ok(
            f"{url}/conclude",
            {"finished_on": day(0), "auditor": "M", "independence": "Sí", "conclusion": "Hecha"},
        )
    asked = [q for q in org.rehearse()["questions"] if q["kind"] == "audit_unanswered"]
    assert [q["detail"]["title"] for q in asked] == [org.pack]


def test_closing_an_incident_does_not_hide_its_late_notice(org: Org, superuser: Engine) -> None:
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE frameworks SET attributes = attributes || CAST(:a AS jsonb) WHERE key = :k"
            ),
            {"a": json.dumps({"reporting_clocks": CLOCKS[:1]}), "k": org.pack},
        )
    org.declare("reg.incidents")
    aware = (datetime.now(UTC) - timedelta(hours=30)).isoformat()
    known = {"title": "Intrusión", "description": "Una cuenta", "aware_at": aware}
    incident = org.ok("/incidents", {**known, "significant": True, "personal_data": False})
    first = org.rehearse()
    assert kinds(first, "reg.incidents") >= {"incident_notice_late"}
    updates = f"/incidents/{incident['id']}/updates"
    org.ok(updates, {"kind": "clock", "clock": f"{org.pack}:early"})
    org.ok(updates, {"kind": "closed"})
    with superuser.begin() as conn:  # over a year later it is still asked about
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(
            text("UPDATE incidents SET aware_at = aware_at - interval '2 years' WHERE id = :i"),
            {"i": incident["id"]},
        )
    second = org.rehearse(repeats_id=first["id"])
    assert kinds(second, "reg.incidents") >= {"incident_notice_late"}
    assert "incident_notice_late" not in kinds(org.rehearse(), "reg.incidents")


def test_a_repeat_asks_again_about_the_same_records(org: Org) -> None:
    org.declare("reg.suppliers")
    org.ok("/suppliers", SUPPLIER)
    first = org.rehearse()
    for n in range(12):  # enough for the draw to land elsewhere
        org.ok("/suppliers", {**SUPPLIER, "name": f"Otro {n}"})
    second = org.rehearse(repeats_id=first["id"])
    asked = {q["detail"]["title"] for q in second["questions"] if q["detail"]["record_id"]}
    assert SUPPLIER["name"] in asked
    assert second["no_longer_raised"] == []


def test_what_a_repeat_does_not_look_at_is_not_called_solved(org: Org) -> None:
    org.declare("doc.1")
    org.ok("/suppliers", SUPPLIER)
    org.declare("reg.suppliers")
    first = org.rehearse()
    org.declare("doc.1", applicability="not_applicable")
    org.declare("reg.suppliers", implementation="not_implemented")
    second = org.rehearse(repeats_id=first["id"])
    gone = {(q["requirement_code"], q["kind"]) for q in second["no_longer_raised"]}
    assert gone == set()  # saying it is no longer done brings no evidence
    assert second["not_checked_again"] == 4  # both without evidence, the supplier's two


def test_a_newer_review_does_not_hide_the_accounts_of_the_one_asked_about(org: Org) -> None:
    org.declare("reg.access")
    review = _access_review(org)
    first = org.rehearse()
    _access_review(org)
    second = org.rehearse(repeats_id=first["id"])
    asked = {
        q["detail"]["record_id"] for q in second["questions"] if q["kind"] == "accounts_to_remove"
    }
    assert review in asked and len(asked) == 2
    assert second["no_longer_raised"] == []


def test_an_account_said_to_be_removed_and_read_again_is_its_own_question(
    client: TestClient, pack: str, systems: Systems
) -> None:
    org = Org(client, systems.org, systems.subs["owner"], pack)
    org.declare("reg.access")
    review = Review(systems, LUIS)
    review.record(LUIS.email)
    review.read(1, LUIS)
    [asked] = [q for q in org.rehearse()["questions"] if q["detail"].get("record_id")]
    assert (asked["kind"], asked["detail"]["count"]) == ("accounts_still_listed", 1)


def test_one_person_who_declares_reviews_and_writes_everything(org: Org, superuser: Engine) -> None:
    for n in (1, 2, 3):
        control = control_of(superuser, org.pack, f"doc.{n}")
        assert kinds(org.rehearse(), None) == set()
        org.declare(f"doc.{n}")
        held = org.evidence(control)
        org.ok(
            f"/controls/{control}/reviews",
            {
                "status": "pass",
                "rationale": "Correcto",
                "valid_until": day(90),
                "evidence_ids": [held],
            },
        )
    alone = next(q for q in org.rehearse()["questions"] if q["requirement_code"] is None)
    assert (alone["kind"], alone["detail"]["count"]) == ("one_person", 3)


def test_answers_and_one_action_per_question(
    org: Org, client: TestClient, superuser: Engine
) -> None:
    org.declare("doc.1")
    found = org.rehearse()
    one = f"/audit-rehearsals/{found['id']}"
    raised = next(q for q in found["questions"] if q["kind"] == "no_evidence")
    asked = [q for q in found["questions"] if q["kind"] == "expected"]
    org.ok(f"{one}/questions/{asked[0]['id']}/answer", {"answer": "missing"})
    org.ok(f"{one}/questions/{asked[0]['id']}/answer", {"answer": "shown"})
    after = org.ok(f"{one}/questions/{asked[1]['id']}/answer", {"answer": "missing"})
    total = len(found["questions"])
    assert (after["unanswered"], after["missing"]) == (total - 2, 1)
    assert org.send(f"{one}/questions/{asked[0]['id']}/answer", {"answer": "x"}).status_code == 422
    action = {
        "title": "Aportar el procedimiento",
        "requirement_code": "doc.8",  # the question's measure wins
        "owner_user_id": uid(client, org.me),
        "starts_on": day(0),
        "due_on": day(20),
    }
    opened = org.ok(f"{one}/questions/{raised['id']}/action", action)
    mine = next(q for q in opened["questions"] if q["id"] == raised["id"])["action"]
    assert (mine["status"], mine["due_on"], opened["actions_open"]) == ("open", day(20), 1)
    again = (409, "compliance.rehearsal_question_has_action")
    assert org.refused(f"{one}/questions/{raised['id']}/action", action) == again
    assert org.refused(f"{one}/questions/{raised['id']}/answer", {"answer": "shown"}) == again
    planned = next(
        i for i in org.ok("/plan", method="GET")["items"] if i["title_es"] == action["title"]
    )
    assert (planned["due_on"], planned["starts_on"]) == (day(20), day(0))
    listed = org.ok(f"/frameworks/{org.pack}/corrective-actions", method="GET")
    assert [a["requirement_code"] for a in listed] == ["doc.1"]
    org.ok(
        f"/frameworks/{org.pack}/corrective-actions/{mine['id']}/close",
        {"outcome": "done", "note": "Hecho"},
    )
    closed = org.ok(one, method="GET")
    assert (closed["actions_open"], closed["actions_closed"]) == (0, 1)
    for verb, count in (("started", 1), ("answered", 3), ("actioned", 1)):
        assert events(superuser, org.id, f"audit_rehearsal.{verb}") == count


def test_the_same_sample_again_says_what_is_no_longer_raised(org: Org, superuser: Engine) -> None:
    org.declare("doc.1")
    supplier = org.ok("/suppliers", SUPPLIER)
    org.declare("reg.suppliers")
    first = org.rehearse(5)
    # Whatever was picked, answer it: everything that was raised about measures goes away.
    for measure in first["sample"]:
        org.declare(measure["code"])
        org.evidence(control_of(superuser, org.pack, measure["code"]))
    org.ok(
        f"/suppliers/{supplier['id']}/reviews",
        {"reviewed_on": day(0), "outcome": "acceptable", "impact": "Bajo"},
    )
    second = org.rehearse(repeats_id=first["id"])
    assert [m["code"] for m in second["sample"]] == [m["code"] for m in first["sample"]]
    assert second["repeats_id"] == first["id"]

    def requests(rehearsal: Any, code: str) -> list[str]:
        return [
            q["detail"]["item"]["es"]
            for q in rehearsal["questions"]
            if q["kind"] == "expected" and q["requirement_code"] == code
        ]

    for measure in first["sample"]:
        if before := requests(first, measure["code"]):
            assert requests(second, measure["code"]) == before
    gone = {(q["requirement_code"], q["kind"]) for q in second["no_longer_raised"]}
    raised_first = {
        (q["requirement_code"], q["kind"]) for q in first["questions"] if q["kind"] != "expected"
    }
    raised_second = {
        (q["requirement_code"], q["kind"]) for q in second["questions"] if q["kind"] != "expected"
    }
    assert gone == raised_first - raised_second
    assert gone
    third = org.rehearse(repeats_id=second["id"])
    assert requests(third, first["sample"][0]["code"]) == requests(
        second, first["sample"][0]["code"]
    )


def test_the_document_is_the_sample_as_the_dossier_shows_it(org: Org, superuser: Engine) -> None:
    org.declare("doc.1", implementation="implemented")
    org.evidence(control_of(superuser, org.pack, "doc.1"))
    found = org.rehearse(5)
    read = "framework.dossier_viewed"
    before = events(superuser, org.id, read)
    document = org.ok(f"/audit-rehearsals/{found['id']}/document", method="GET")
    assert events(superuser, org.id, read) == before  # rehearsing is not reading the dossier
    dossier = org.ok(f"/frameworks/{org.pack}/dossier", method="GET")
    whole = {r["code"]: r for r in dossier["requirements"]}
    assert document["requirements"] == [whole[m["code"]] for m in found["sample"]]
    # Today's state, not that of the day it started; a measure that left the framework is not there.
    first, gone = found["sample"][0]["code"], found["sample"][1]["code"]
    org.declare(first, implementation="partially_implemented", justification="Falta probarlo")
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE requirements SET retired_at = now() WHERE framework_key = :f AND code = :c"
            ),
            {"f": org.pack, "c": gone},
        )
    after = org.ok(f"/audit-rehearsals/{found['id']}/document", method="GET")["requirements"]
    assert [m["code"] for m in after] == [m["code"] for m in found["sample"] if m["code"] != gone]
    assert (after[0]["implementation"], after[0]["justification"]) == (
        "partially_implemented",
        "Falta probarlo",
    )


def test_who_may_and_whose_it_is(client: TestClient, superuser: Engine, pack: str) -> None:
    made, subs = org_with(client, superuser, ana="member")
    org = Org(client, made, subs["owner"], pack)
    other, other_subs = org_with(client, superuser)
    theirs = Org(client, other, other_subs["owner"], pack)
    auditor = _add(superuser, client, made, "auditor", _future())
    start = {"framework_key": pack, "size": 5}
    found = org.ok("/audit-rehearsals", start, sub=subs["ana"])
    one, question = f"/audit-rehearsals/{found['id']}", found["questions"][0]["id"]
    answer, action = f"{one}/questions/{question}/answer", f"{one}/questions/{question}/action"
    org.ok(answer, {"answer": "missing"}, sub=subs["ana"])
    assert org.send(action, {"title": "t"}, sub=subs["ana"]).status_code == 403
    for path, body, method in (
        ("/audit-rehearsals", None, "GET"),
        (one, None, "GET"),
        (f"{one}/document", None, "GET"),
        ("/audit-rehearsals", start, "POST"),
        (answer, {"answer": "shown"}, "POST"),
    ):
        assert org.send(path, body, method, auditor).status_code == 403, path
    assert theirs.ok("/audit-rehearsals", method="GET")["rehearsals"] == []
    gone = (404, "compliance.rehearsal_not_found")
    assert theirs.send(one, method="GET").status_code == 404
    assert theirs.send(f"{one}/document", method="GET").status_code == 404
    org.ok(f"{one}/document", method="GET", sub=subs["ana"])
    assert theirs.refused(answer, {"answer": "shown"}) == gone
    assert theirs.refused(action, {"title": "t"}) == gone
    assert theirs.refused("/audit-rehearsals", {"repeats_id": found["id"]}) == gone
    missing = f"{one}/questions/{uuid.uuid4()}/answer"
    assert org.refused(missing, {"answer": "shown"}) == (
        404,
        "compliance.rehearsal_question_not_found",
    )


def test_bad_starts_are_refused(org: Org) -> None:
    for body in (
        {},
        {"framework_key": org.pack, "size": 4},
        {"framework_key": org.pack, "repeats_id": str(uuid.uuid4())},
    ):
        assert org.send("/audit-rehearsals", body).status_code == 422, body
    assert org.refused("/audit-rehearsals", {"framework_key": "nope"}) == (
        404,
        "compliance.not_found",
    )


def test_a_framework_not_followed_has_nothing_to_ask(org: Org) -> None:
    org.ok(f"/frameworks/{org.pack}/goal", {"followed": False})
    refused = (409, "compliance.rehearsal_nothing_to_ask")
    assert org.refused("/audit-rehearsals", {"framework_key": org.pack}) == refused
