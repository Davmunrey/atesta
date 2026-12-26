"""Read routes for API keys (api-keys-v2 spec, #341), on real PostgreSQL with RLS.

The tenancy sweep calls every GET token route with a key of one organization while another
organization holds data marked SECRET, and checks that nothing of it comes back.
"""

import hashlib
import json
import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_api_keys_v2 import READ, WRITE, bearer, make_key
from .test_members import org_with
from .test_overview import overview_catalog as overview_catalog
from .test_route_sweep import TOKEN_ROUTES
from .test_status_report import SCALE

SECRET = "ORG-B-SECRET"
MONTH = datetime.now(UTC).strftime("%Y-%m")
OFFICIAL = "Texto oficial sintético de la medida."
SCOPE_OF = {
    "/api/v1/frameworks": "compliance:read",
    "/api/v1/frameworks/{framework_key}/measures": "compliance:read",
    "/api/v1/frameworks/{framework_key}/measures/{code}": "compliance:read",
    "/api/v1/gaps": "compliance:read",
    "/api/v1/due": "compliance:read",
    "/api/v1/incidents": "incidents:read",
    "/api/v1/incidents/situations": "incidents:read",
    "/api/v1/incidents/{incident_id}": "incidents:read",
    "/api/v1/controls/{control_key}/evidence/pages/{page}": "evidence:read",
    "/api/v1/access-reviews": "routines:read",
    "/api/v1/access-reviews/{review_id}": "routines:read",
    "/api/v1/policies": "routines:read",
    "/api/v1/training-campaigns": "routines:read",
    "/api/v1/reports/monthly/{month}": "reports:read",
    "/api/v1/frameworks/{framework_key}/applicability": "reports:read",
    "/api/v1/frameworks/{framework_key}/maturity": "reports:read",
    "/api/v1/frameworks/{framework_key}/history": "reports:read",
    "/api/v1/scans": "scans:read",
    "/api/v1/scans/{scan_id}": "scans:read",
    "/api/v1/scans/{scan_id}/findings/pages/{page}": "scans:read",
    "/api/v1/activity": "activity:read",
    "/api/v1/activity/after/{event_id}": "activity:read",
    "/api/v1/activity/before/{event_id}": "activity:read",
}


@pytest.fixture
def agent_pack(superuser: Engine, overview_catalog: dict[str, str]) -> Iterator[str]:
    """One measure with its official text, guide-referenced evidence and a mapped control."""
    key = overview_catalog["active"]
    control = f"ctl.agent_{uuid.uuid4().hex[:10]}"
    attributes = {
        "official_text_es": OFFICIAL,
        "section": "3.1",
        "source_sha256": hashlib.sha256(OFFICIAL.encode()).hexdigest(),
        "expected_evidence": {
            "reviewed_by": None,
            "items": [
                {
                    "es": "Política aprobada.",
                    "en": "Approved policy.",
                    "ref": {
                        "guide": "CCN-STIC 808",
                        "edition": "2026-04",
                        "section": "6",
                        "page": 18,
                    },
                }
            ],
        },
    }
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
            {"k": key, "a": json.dumps({"maturity_scale": SCALE})},
        )
        conn.execute(
            text(
                "INSERT INTO requirements (framework_key, code, title_es, title_en, source,"
                " attributes) VALUES (:k, 'm.one', 'Medida uno', NULL,"
                " 'https://www.boe.es/example#m1', CAST(:a AS jsonb)),"
                " (:k, 'm.two', 'Medida dos', NULL, 'https://www.boe.es/example#m2', '{}')"
            ),
            {"k": key, "a": json.dumps(attributes)},
        )
        conn.execute(
            text(
                "INSERT INTO controls (key, title_es, title_en, description_es, description_en,"
                " manual) VALUES (:c, 'C', 'C', 'D', 'D', true)"
            ),
            {"c": control},
        )
        conn.execute(
            text(
                "INSERT INTO mappings (framework_key, requirement_code, control_key, rationale,"
                " source) VALUES (:k, 'm.one', :c, 'r', 's')"
            ),
            {"k": key, "c": control},
        )
    yield key
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM evidence_controls WHERE control_key = :c"), {"c": control})
        conn.execute(text("DELETE FROM mappings WHERE framework_key = :k"), {"k": key})
        conn.execute(text("DELETE FROM controls WHERE key = :c"), {"c": control})
        conn.execute(text("DELETE FROM requirements WHERE framework_key = :k"), {"k": key})


def _assess(client: TestClient, org: str, sub: str, pack: str, code: str, notes: str) -> None:
    body = {
        "applicability": "applies",
        "implementation": "partially_implemented",
        "regularly_reviewed": False,
        "notes": notes,
    }
    url = f"/api/v1/orgs/{org}/frameworks/{pack}/register/{code}"
    assert client.post(url, json=body, headers=auth(sub)).status_code == 201


def _incident(client: TestClient, org: str, sub: str, title: str) -> str:
    aware = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    body = {"title": title, "aware_at": aware, "significant": True, "personal_data": False}
    response = client.post(f"/api/v1/orgs/{org}/incidents", json=body, headers=auth(sub))
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed_secret_org(client: TestClient, superuser: Engine, pack: str) -> tuple[str, str]:
    org, subs = org_with(client, superuser)
    _assess(client, org, subs["owner"], pack, "m.one", SECRET)
    incident = _incident(client, org, subs["owner"], SECRET)
    policy = {"title": SECRET, "location_url": "https://example.test/p", "review_months": 1}
    client.post(f"/api/v1/orgs/{org}/policies", json=policy, headers=auth(subs["owner"]))
    return org, incident


def _seed(client: TestClient, superuser: Engine, org: str, sub: str, title: str) -> dict[str, str]:
    """One of everything a read route takes in its path, titled `title`."""
    base, headers = f"/api/v1/orgs/{org}", auth(sub)
    ids = {"incident_id": _incident(client, org, sub, title), "page": "1", "month": MONTH}
    with superuser.connect() as conn:
        ids["control_key"] = str(
            conn.execute(text("SELECT key FROM controls WHERE key LIKE 'ctl.agent_%'")).scalar_one()
        )
    statement = {"submission_id": str(uuid.uuid4()), "title": title, "statement": title}
    review = {"title": title, "system": "Entra ID", "accounts": [{"account": title}]}
    policy = {"title": title, "location_url": "https://example.test/p", "review_months": 12}
    training = {
        "title": title,
        "material_url": "https://example.test/m",
        "closes_on": (local_today() + timedelta(days=30)).isoformat(),
    }
    made = {
        path: client.post(f"{base}/{path}", json=body, headers=headers)
        for path, body in {
            f"controls/{ids['control_key']}/evidence": statement,
            "access-reviews": review,
            "policies": policy,
            "training-campaigns": training,
        }.items()
    }
    assert {r.status_code for r in made.values()} == {201}, [r.text for r in made.values()]
    ids["review_id"] = made["access-reviews"].json()["id"]
    ids["scan_id"] = str(uuid.uuid4())
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO scans (id, organization_id, connection_id, provider, trigger, status,"
                " engine, engine_version, error_code) VALUES (:id, :o, gen_random_uuid(), 'm365',"
                " 'user', 'failed', 'prowler', '5.52.0', :e)"
            ),
            {"id": ids["scan_id"], "o": org, "e": title},
        )
        conn.execute(  # past the seconds that /activity/after holds back
            text(
                "UPDATE audit_events SET occurred_at = occurred_at - interval '1 minute'"
                " WHERE organization_id = :o"
            ),
            {"o": org},
        )
        ids["event_id"] = str(
            conn.execute(
                text("SELECT id FROM audit_events WHERE organization_id = :o LIMIT 1"), {"o": org}
            ).scalar_one()
        )
    return ids


def _fill(path: str, pack: str, ids: dict[str, str]) -> str:
    values = {"framework_key": pack, "code": "m.one", **ids}
    return re.sub(r"\{([a-z_]+)\}", lambda m: values[m.group(1)], path)


def test_every_read_route_is_listed_with_its_scope() -> None:
    gets = {path for method, path in TOKEN_ROUTES if method == "GET"} - {"/api/v1/key"}
    assert gets == set(SCOPE_OF)


@pytest.mark.parametrize("path", sorted(SCOPE_OF))
def test_every_read_route_needs_its_scope(
    client: TestClient, superuser: Engine, agent_pack: str, path: str
) -> None:
    org, subs = org_with(client, superuser)
    ids = _seed(client, superuser, org, subs["owner"], "Caída del correo")
    others = [s for s in READ + WRITE if s != SCOPE_OF[path]]
    key = make_key(client, org, subs["owner"], others)
    refused = client.get(_fill(path, agent_pack, ids), headers=bearer(key["token"]))
    assert refused.status_code == 403
    assert refused.json()["detail"]["scope"] == SCOPE_OF[path]
    allowed = make_key(client, org, subs["owner"], [SCOPE_OF[path]])
    response = client.get(_fill(path, agent_pack, ids), headers=bearer(allowed["token"]))
    assert response.status_code == 200, response.text


def test_no_read_route_reaches_another_organization(
    client: TestClient, superuser: Engine, agent_pack: str
) -> None:
    other, other_subs = org_with(client, superuser)
    _assess(client, other, other_subs["owner"], agent_pack, "m.one", SECRET)
    theirs = _seed(client, superuser, other, other_subs["owner"], SECRET)
    org, subs = org_with(client, superuser)
    _assess(client, org, subs["owner"], agent_pack, "m.one", "Nuestra nota")
    ours = _seed(client, superuser, org, subs["owner"], "Nuestro registro")
    key = make_key(client, org, subs["owner"], READ, limit=600)
    seen: dict[str, str] = {}
    for path in sorted(SCOPE_OF):
        response = client.get(_fill(path, agent_pack, ours), headers=bearer(key["token"]))
        assert response.status_code == 200, (path, response.text)
        seen[path] = response.text
    assert all(SECRET not in body and other not in body for body in seen.values())
    own_ids = {"incident_id", "review_id", "scan_id", "event_id"}
    assert all(theirs[name] not in body for name in own_ids for body in seen.values())
    named = ("incidents", "access-reviews", "policies", "training-campaigns", "scans")
    assert all("Nuestro registro" in seen[f"/api/v1/{path}"] for path in named)
    assert "Nuestro registro" in seen["/api/v1/controls/{control_key}/evidence/pages/{page}"]
    assert "Nuestra nota" in seen["/api/v1/frameworks/{framework_key}/measures"]
    for path in sorted(SCOPE_OF):  # another organization's id is as unknown as an invented one
        if own_ids & set(re.findall(r"\{([a-z_]+)\}", path)):
            url = _fill(path, agent_pack, theirs)
            assert client.get(url, headers=bearer(key["token"])).status_code == 404, path


def test_a_measure_carries_its_official_text_and_citation(
    client: TestClient, superuser: Engine, agent_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    key = make_key(client, org, subs["owner"], ["compliance:read"])
    url = f"/api/v1/frameworks/{agent_pack}/measures/m.one"
    measure = client.get(url, headers=bearer(key["token"])).json()
    assert measure["official_text_es"] == OFFICIAL
    assert measure["citation"] == {
        "source": "https://www.boe.es/example#m1",
        "section": "3.1",
        "source_sha256": hashlib.sha256(OFFICIAL.encode()).hexdigest(),
        "license_notes": "test",
        "catalog_version": "v2",
        "framework_version": "current",
        "framework_status": "released",
    }
    assert measure["expected_evidence"][0]["ref"]["guide"] == "CCN-STIC 808"
    assert len(measure["controls"]) == 1 and measure["controls"][0].startswith("ctl.agent_")
    missing = client.get(url.replace("m.one", "m.nope"), headers=bearer(key["token"]))
    assert missing.status_code == 404


def test_a_licensed_standard_returns_the_guide_and_no_official_text(
    client: TestClient, superuser: Engine, agent_pack: str
) -> None:
    guide = {"guidance_es": "Guía propia.", "guidance_en": "Own guide.", "section": "A.5.1"}
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE requirements SET attributes = CAST(:a AS jsonb)"
                " WHERE framework_key = :k AND code = 'm.two'"
            ),
            {"k": agent_pack, "a": json.dumps(guide)},
        )
    org, subs = org_with(client, superuser)
    key = make_key(client, org, subs["owner"], ["compliance:read"])
    url = f"/api/v1/frameworks/{agent_pack}/measures/m.two"
    measure = client.get(url, headers=bearer(key["token"])).json()
    assert (measure["guidance_es"], measure["guidance_en"]) == ("Guía propia.", "Own guide.")
    assert measure["official_text_es"] is None and measure["official_text_en"] is None
    assert measure["citation"]["source_sha256"] is None


def test_gaps_list_what_is_not_done(client: TestClient, superuser: Engine, agent_pack: str) -> None:
    org, subs = org_with(client, superuser)
    _assess(client, org, subs["owner"], agent_pack, "m.one", "")
    key = make_key(client, org, subs["owner"], ["compliance:read"])
    gaps = client.get("/api/v1/gaps", headers=bearer(key["token"])).json()
    mine = {(g["framework_key"], g["code"]): g["state"] for g in gaps}
    assert mine[(agent_pack, "m.one")] == "partially_implemented"
    assert mine[(agent_pack, "m.two")] == "not_assessed"


@pytest.mark.usefixtures("small_plan_limited")
def test_the_plan_still_decides(client: TestClient, superuser: Engine, agent_pack: str) -> None:
    org, subs = org_with(client, superuser)
    with superuser.begin() as conn:
        conn.execute(
            text("INSERT INTO subscriptions (organization_id, plan) VALUES (:o, 'under_20')"),
            {"o": org},
        )
    key = make_key(client, org, subs["owner"], ["compliance:read"])
    listed = client.get("/api/v1/frameworks", headers=bearer(key["token"])).json()
    assert agent_pack not in {f["key"] for f in listed}
    measures = client.get(f"/api/v1/frameworks/{agent_pack}/measures", headers=bearer(key["token"]))
    assert (measures.status_code, measures.json()["detail"]["code"]) == (403, "billing.plan_limit")
    unknown = client.get("/api/v1/frameworks/nope/measures", headers=bearer(key["token"]))
    assert unknown.status_code == 404


def test_an_existing_scope_opens_none_of_the_new_routes(
    client: TestClient, superuser: Engine, agent_pack: str
) -> None:
    """A key's rights never grow: what a scope opened before is all it opens now."""
    assert {p for p, scope in SCOPE_OF.items() if scope == "compliance:read"} == {
        "/api/v1/frameworks",
        "/api/v1/frameworks/{framework_key}/measures",
        "/api/v1/frameworks/{framework_key}/measures/{code}",
        "/api/v1/gaps",
        "/api/v1/due",
    }
    assert {p for p, scope in SCOPE_OF.items() if scope == "incidents:read"} == {
        "/api/v1/incidents",
        "/api/v1/incidents/situations",
        "/api/v1/incidents/{incident_id}",
    }


def test_training_shows_counts_and_never_who_confirmed(
    client: TestClient, superuser: Engine, agent_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    _seed(client, superuser, org, subs["owner"], "Curso")
    key = make_key(client, org, subs["owner"], ["routines:read"])
    [campaign] = client.get("/api/v1/training-campaigns", headers=bearer(key["token"])).json()
    assert campaign["acknowledged"] == 0 and "acknowledgements" not in campaign


def test_reading_a_report_is_audited_with_the_key(
    client: TestClient, superuser: Engine, agent_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    key = make_key(client, org, subs["owner"], ["reports:read"])
    for path in (f"reports/monthly/{MONTH}", f"frameworks/{agent_pack}/applicability"):
        assert client.get(f"/api/v1/{path}", headers=bearer(key["token"])).status_code == 200
    for bad in ("2026-13", "2999-01", "x"):
        refused = client.get(f"/api/v1/reports/monthly/{bad}", headers=bearer(key["token"]))
        assert refused.json()["detail"]["code"] == "compliance.report_month_invalid"
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT action, metadata->>'token_id' FROM audit_events WHERE organization_id = :o"
                " AND metadata->>'via' = 'api_token' ORDER BY action"
            ),
            {"o": org},
        ).all()
    assert [tuple(r) for r in rows] == [
        ("framework.applicability_exported", key["id"]),
        ("organization.report_viewed", key["id"]),
    ]


def test_the_activity_log_can_be_followed_without_gaps_or_repeats(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    key = make_key(client, org, subs["owner"], ["activity:read"], limit=600)
    with superuser.begin() as conn:  # 250 old events, in groups that share one instant
        conn.execute(text("DELETE FROM audit_events WHERE organization_id = :o"), {"o": org})
        conn.execute(
            text(
                "INSERT INTO audit_events (id, organization_id, action, target_type, target_id,"
                " occurred_at) SELECT gen_random_uuid(), :o, 'org.created', 'x', n::text,"
                " now() - interval '1 day' + (n / 7) * interval '1 second'"
                " FROM generate_series(1, 250) n"
            ),
            {"o": org},
        )
        ordered = [
            str(row.id)
            for row in conn.execute(
                text(
                    "SELECT id FROM audit_events WHERE organization_id = :o"
                    " ORDER BY occurred_at, id"
                ),
                {"o": org},
            )
        ]
    first, last = ordered[0], ordered[-1]

    def walk(start: str, way: str) -> list[str]:
        seen = [start]
        while page := client.get(
            f"/api/v1/activity/{way}/{seen[-1]}", headers=bearer(key["token"])
        ).json():
            assert len(page) <= 100
            seen += [e["id"] for e in page]
        return seen

    forward, back = walk(first, "after"), walk(last, "before")
    assert len(ordered) == 250 and forward == ordered == back[::-1]
    # An event of the last seconds waits: a slower transaction may still land before it.
    assert client.get(f"/api/v1/orgs/{org}/report", headers=auth(subs["owner"])).status_code == 200
    assert client.get(f"/api/v1/activity/after/{last}", headers=bearer(key["token"])).json() == []
    [newest, *_] = client.get("/api/v1/activity", headers=bearer(key["token"])).json()
    assert newest["action"] == "organization.report_viewed" and "metadata" not in newest


def test_evidence_and_findings_come_in_pages(
    client: TestClient, superuser: Engine, agent_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    ids = _seed(client, superuser, org, subs["owner"], "Copia")
    key = make_key(client, org, subs["owner"], ["evidence:read", "scans:read"], limit=600)
    url = f"/api/v1/controls/{ids['control_key']}/evidence/pages/"
    first = client.get(url + "1", headers=bearer(key["token"])).json()
    assert (first["total"], first["page"], len(first["items"])) == (1, 1, 1)
    assert client.get(url + "2", headers=bearer(key["token"])).json()["items"] == []
    for bad in ("0", "-1", "10001", "x"):
        assert client.get(url + bad, headers=bearer(key["token"])).status_code == 422
    unknown = client.get("/api/v1/controls/ctl.nope/evidence/pages/1", headers=bearer(key["token"]))
    assert unknown.status_code == 404
    findings = client.get(
        f"/api/v1/scans/{ids['scan_id']}/findings/pages/1", headers=bearer(key["token"])
    ).json()
    assert (findings["items"], findings["total"], findings["limit"]) == ([], 0, 100)
