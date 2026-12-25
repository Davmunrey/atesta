"""Auditor dossier (auditor-dossier spec), on real PostgreSQL with RLS."""

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.register import NOT_A_CERTIFICATION
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_evidence_files import upload
from .test_evidence_malware import ScanningStore, key_of, scan_result
from .test_evidence_malware import scanning as scanning
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import assessment, base
from .test_requirement_register import pack as pack


@pytest.fixture
def mapped(superuser: Engine, pack: str) -> Iterator[tuple[str, str]]:
    control = f"ctl.dossier_{uuid.uuid4().hex[:10]}"
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO controls (key, title_es, title_en, description_es, description_en,"
                " manual) VALUES (:k, 'Política', 'Policy', 'Guía', 'Guide', true)"
            ),
            {"k": control},
        )
        conn.execute(
            text(
                "INSERT INTO mappings (framework_key, requirement_code, control_key, rationale,"
                " source) VALUES (:f, 'm.cat', :k, 'candidate', 'synthetic')"
            ),
            {"f": pack, "k": control},
        )
    yield pack, control
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM mappings WHERE control_key = :k"), {"k": control})
        conn.execute(text("DELETE FROM evidence_controls WHERE control_key = :k"), {"k": control})
        conn.execute(text("DELETE FROM controls WHERE key = :k"), {"k": control})


def _statement(client: TestClient, org: str, control: str, sub: str, title: str) -> None:
    response = client.post(
        f"/api/v1/orgs/{org}/controls/{control}/evidence",
        json={
            "submission_id": str(uuid.uuid4()),
            "title": title,
            "statement": f"{title}: approved by the security committee.",
            "reference_url": "https://example.test/policy",
        },
        headers=auth(sub),
    )
    assert response.status_code == 201, response.text


def test_the_dossier_gathers_the_pieces_for_the_auditor(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    recorded = client.post(
        base(org, framework) + "/register/m.cat", json=assessment(), headers=auth(subs["owner"])
    )
    assert recorded.status_code == 201, recorded.text
    _statement(client, org, control, subs["owner"], "Security policy")
    _statement(client, other, control, other_subs["owner"], "Someone else's policy")
    policy = client.post(
        f"/api/v1/orgs/{org}/policies",
        json={
            "title": "Política de seguridad",
            "location_url": "https://example.test/p",
            "review_months": 12,
        },
        headers=auth(subs["owner"]),
    ).json()
    client.post(
        f"/api/v1/orgs/{org}/policies/{policy['id']}/approvals",
        json={
            "version": "1.0",
            "approver_name": "Comité",
            "approved_on": local_today().isoformat(),
        },
        headers=auth(subs["owner"]),
    )
    auditor = _add(superuser, client, org, "auditor", _future())
    response = client.get(base(org, framework) + "/dossier", headers=auth(auditor))
    assert response.status_code == 200, response.text
    dossier = response.json()
    assert dossier["statement"] == NOT_A_CERTIFICATION
    counts = dossier["summary"]["counts"]
    assert (counts["total"], counts["assessed"], counts["implemented"]) == (3, 1, 1)
    assert len(dossier["applicability"]) == 3
    assert dossier["groups_es"] == []  # this pack declares no headings
    by_code = {r["code"]: r for r in dossier["requirements"]}
    mapped_controls = by_code["m.cat"]["controls"]
    assert [c["key"] for c in mapped_controls] == [control]
    assert [e["title"] for e in mapped_controls[0]["evidence"]] == ["Security policy"]
    assert by_code["m.cat"]["implementation"] == "implemented"
    assert [c for c, r in by_code.items() if r["has_evidence"]] == ["m.cat"]
    assert [p["title"] for p in dossier["routines"]["policies"]] == ["Política de seguridad"]
    assert dossier["summary"]["routines"]["policies_unapproved"] == 0
    assert events(superuser, org, "framework.dossier_viewed") == 1


def _control(client: TestClient, org: str, framework: str, sub: str) -> dict[str, Any]:
    """The control behind m.cat, with the measure's own mark beside it."""
    body = client.get(base(org, framework) + "/dossier", headers=auth(sub)).json()
    measure = next(r for r in body["requirements"] if r["code"] == "m.cat")
    return {**measure["controls"][0], "has_evidence": measure["has_evidence"]}


def test_an_uploaded_document_is_in_the_dossier_and_a_blocked_one_is_no_proof(
    client: TestClient,
    superuser: Engine,
    app_engine: Engine,
    mapped: tuple[str, str],
    scanning: ScanningStore,
) -> None:
    """Issue #668: the auditor sees each file with its hash; a blocked file proves nothing."""
    framework, control = mapped
    org, subs = org_with(client, superuser)
    item = upload(client, org, control, subs["owner"]).json()
    seen = _control(client, org, framework, subs["owner"])
    (piece,) = seen["evidence"]
    assert piece["file_name"] == item["file"]["name"]
    assert piece["sha256"] == item["file"]["sha256"]
    assert (piece["statement"], piece["scan_status"]) == (None, "pending")
    assert (seen["evidence_total"], seen["has_evidence"]) == (1, True)
    key = key_of(superuser, item["id"])
    scan_result(app_engine, org, item["id"], key, "threats_found")
    seen = _control(client, org, framework, subs["owner"])
    assert seen["evidence"][0]["scan_status"] == "threats_found"
    assert seen["has_evidence"] is False


def test_a_control_with_more_evidence_than_the_dossier_lists_says_how_much(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    for n in range(21):
        _statement(client, org, control, subs["owner"], f"Copy {n}")
    seen = _control(client, org, framework, subs["owner"])
    assert (len(seen["evidence"]), seen["evidence_total"]) == (20, 21)


def test_an_unknown_framework_has_no_dossier(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    response = client.get(base(org, "no_such_pack") + "/dossier", headers=auth(subs["owner"]))
    assert response.status_code == 404


EXPECTED = {
    "reviewed_by": None,
    "items": [
        {
            "es": "Registro de altas y bajas de cuentas.",
            "en": "Record of accounts created and removed.",
            "ref": {"guide": "Synthetic guide", "edition": "2026-04", "section": "6.2", "page": 32},
        }
    ],
}
SERVED = {**EXPECTED, "reviewed_on": None}  # unsigned: no reviewer, no date


def test_expected_evidence_reaches_the_register_and_the_dossier(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    """requirement-register and auditor-dossier specs (#226): the pack's candidate checklist
    shows under its requirement, even before the requirement has controls."""
    attributes = {
        "official_text_es": "Texto sintético.",
        "section": "1",
        "source_sha256": "c" * 64,
        "expected_evidence": EXPECTED,
    }
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO requirements (framework_key, code, title_es, title_en, source,"
                " attributes) VALUES (:k, 'm.evid', 'Medida con evidencias', NULL, 'synthetic',"
                " CAST(:a AS jsonb))"
            ),
            {"k": pack, "a": json.dumps(attributes)},
        )
    org, subs = org_with(client, superuser)
    detail = client.get(f"/api/v1/orgs/{org}/frameworks/{pack}", headers=auth(subs["owner"]))
    assert detail.status_code == 200, detail.text
    guidance = {r["code"]: r["guidance"] for r in detail.json()["requirements"]}
    assert guidance["m.evid"]["expected_evidence"] == SERVED
    assert guidance["m.cat"] is None  # synthetic rows without official text expose nothing
    dossier = client.get(base(org, pack) + "/dossier", headers=auth(subs["owner"])).json()
    by_code = {r["code"]: r for r in dossier["requirements"]}
    assert by_code["m.evid"]["controls"] == []
    assert by_code["m.evid"]["expected_evidence"] == SERVED
    assert by_code["m.cat"]["expected_evidence"] is None


def _reviewed(client: TestClient, org: str, control: str, sub: str) -> None:
    """A review that passes the control on its newest evidence."""
    url = f"/api/v1/orgs/{org}/controls/{control}"
    evidence = client.get(url + "/evidence", headers=auth(sub)).json()
    response = client.post(
        url + "/reviews",
        json={
            "status": "pass",
            "rationale": "Read.",
            "valid_until": (local_today() + timedelta(days=30)).isoformat(),
            "evidence_ids": [evidence["items"][0]["id"]],
        },
        headers=auth(sub),
    )
    assert response.status_code == 201, response.text


def test_the_dossier_names_who_recorded_each_thing_and_a_tool_names_nobody(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    """Issue #812: an auditor reads who assessed, reviewed and proved."""
    framework, control = mapped
    org, subs = org_with(client, superuser)
    admin = _add(superuser, client, org, "admin", None)
    client.patch("/api/v1/me", json={"display_name": "Ana Pérez"}, headers=auth(subs["owner"]))
    client.post(
        base(org, framework) + "/register/m.cat", json=assessment(), headers=auth(subs["owner"])
    )
    _statement(client, org, control, admin, "Security policy")
    _reviewed(client, org, control, admin)
    with superuser.begin() as conn:
        conn.execute(
            text(
                "DELETE FROM memberships WHERE organization_id = :o AND user_id ="
                " (SELECT id FROM users WHERE cognito_sub = :s)"
            ),
            {"o": org, "s": admin},
        )
    auditor = _add(superuser, client, org, "auditor", _future())
    body = client.get(base(org, framework) + "/dossier", headers=auth(auditor)).json()
    measure = next(r for r in body["requirements"] if r["code"] == "m.cat")
    assert measure["assessed_by"] == {"name": "Ana Pérez", "role": "owner"}
    assert measure["assessed_at"]
    (seen,) = measure["controls"]
    gone = {"name": None, "role": None}
    assert (seen["reviewed_by"], seen["evidence"][0]["recorded_by"]) == (gone, gone)
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE evidence SET source_type = 'api', source_id = gen_random_uuid()"
                " WHERE organization_id = :o"
            ),
            {"o": org},
        )
    assert _control(client, org, framework, subs["owner"])["evidence"][0]["recorded_by"] is None


def test_the_dossier_says_when_one_person_did_it_all(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    """Issue #813: a fact for the auditor, and it goes away once somebody else reviews."""
    framework, control = mapped
    org, subs = org_with(client, superuser)
    owner, admin = subs["owner"], _add(superuser, client, org, "admin", None)

    def seen() -> tuple[list[str], Any]:
        body = client.get(base(org, framework) + "/dossier", headers=auth(owner)).json()
        codes = [r["code"] for r in body["requirements"] if r["one_person"]]
        return codes, body["summary"]["review_overlap"]

    client.post(base(org, framework) + "/register/m.cat", json=assessment(), headers=auth(owner))
    _statement(client, org, control, owner, "Security policy")
    assert seen() == ([], None)
    _reviewed(client, org, control, owner)
    review = client.post(
        base(org, framework) + "/assessment-reviews",
        json={
            "reviewer_name": "Ana Pérez",
            "reviewer_role": "Security lead",
            "reviewed_on": local_today().isoformat(),
            "conclusions": "Good.",
        },
        headers=auth(owner),
    )
    assert review.status_code == 201, review.text
    assert seen() == (["m.cat"], {"assessed": 1, "by_reviewer": 1})
    by_tool = "UPDATE evidence SET source_type = :t, source_id = :i WHERE organization_id = :o"
    with superuser.begin() as conn:
        before = conn.execute(
            text("SELECT source_type, source_id FROM evidence WHERE organization_id = :o"),
            {"o": org},
        ).one()
        conn.execute(text(by_tool), {"t": "api", "i": uuid.uuid4(), "o": org})
    assert seen()[0] == []  # what a tool sent is not the person's own evidence
    with superuser.begin() as conn:
        conn.execute(text(by_tool), {"t": before[0], "i": before[1], "o": org})
        conn.execute(
            text(
                "UPDATE requirements SET retired_at = now() WHERE code = 'm.cat'"
                " AND framework_key = :k"
            ),
            {"k": framework},
        )
    assert seen()[1] == {"assessed": 0, "by_reviewer": 0}  # a retired measure is not counted
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE requirements SET retired_at = NULL WHERE code = 'm.cat'"
                " AND framework_key = :k"
            ),
            {"k": framework},
        )
    _reviewed(client, org, control, admin)
    assert seen() == ([], {"assessed": 1, "by_reviewer": 1})


def test_an_implemented_measure_is_marked_when_its_newest_evidence_is_over_a_year_old(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    """Issue #814: over a year, not a year; and new evidence clears it."""
    framework, control = mapped
    org, subs = org_with(client, superuser)
    owner = subs["owner"]

    def old() -> bool:
        body = client.get(base(org, framework) + "/dossier", headers=auth(owner)).json()
        marked = {r["code"] for r in body["requirements"] if r["old_evidence"]}
        assert marked <= {"m.cat"}
        return bool(marked)

    def aged(years: int, days: int) -> None:
        with superuser.begin() as conn:
            conn.execute(
                text(
                    "UPDATE evidence SET collected_at = now() - make_interval(years => :y,"
                    " days => :d) WHERE organization_id = :o"
                ),
                {"o": org, "y": years, "d": days},
            )

    client.post(base(org, framework) + "/register/m.cat", json=assessment(), headers=auth(owner))
    assert not old()  # nothing to be old
    _statement(client, org, control, owner, "Security policy")
    aged(0, 360)
    assert not old()
    aged(1, 2)
    assert old()
    _statement(client, org, control, owner, "Security policy, renewed")
    assert not old()
