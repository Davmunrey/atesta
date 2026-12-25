"""Recorded routines, part B (recorded-routines spec): training links and incident clocks, on
real PostgreSQL with RLS."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from atesta_api.modules.compliance import training
from atesta_api.modules.identity.api import enter_training_link_context, token_hash
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import events, org_with
from .test_rbac import _add, _future
from .test_routines import _statements

CLOCKS = [
    {"key": "early", "title_es": "Alerta temprana", "title_en": "Early warning", "hours": 24,
     "needs": "significant", "requirement": "r1"},
    {"key": "notice", "title_es": "Notificación", "title_en": "Notification", "hours": 72,
     "needs": "significant", "requirement": "r2"},
    {"key": "final", "title_es": "Informe final", "title_en": "Final report", "months": 1,
     "after": "notice", "needs": "significant", "requirement": "r3"},
    {"key": "breach", "title_es": "Violación de datos", "title_en": "Breach", "hours": 72,
     "needs": "personal_data", "requirement": "r4"},
    {"key": "initial", "title_es": "Notificación inicial", "title_en": "Initial notification",
     "hours": 4, "starts": "classified", "outer_limit_hours": 24, "needs": "significant",
     "requirement": "r5"},
]  # fmt: skip


@pytest.fixture
def clock_pack(superuser: Engine) -> Iterator[str]:
    key = f"clocks_{uuid.uuid4().hex}"
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes,"
                " status, attributes, catalog_version) VALUES (:k, 'Synthetic', '1', 'EU',"
                " 'synthetic', 'test', 'released', CAST(:a AS jsonb), 'v1')"
            ),
            {"k": key, "a": json.dumps({"reporting_clocks": CLOCKS})},
        )
    yield key
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM frameworks WHERE key = :k"), {"k": key})


# --- training ------------------------------------------------------------------------------


def _campaign(client: TestClient, org: str, sub: str) -> tuple[dict, str]:  # type: ignore[type-arg]  # JSON body
    body = {
        "title": "Phishing 2026",
        "material_url": "https://example.com/phishing.pdf",
        "closes_on": (local_today() + timedelta(days=14)).isoformat(),
    }
    response = client.post(f"/api/v1/orgs/{org}/training-campaigns", json=body, headers=auth(sub))
    assert response.status_code == 201, response.text
    created = response.json()
    prefix = "https://app.example.com/training#token="
    assert created["link"].startswith(prefix)
    return created, created["link"].removeprefix(prefix)


def _ack(client: TestClient, token: str, email: str, name: str = "Ana Pérez") -> object:
    return client.post(
        "/api/v1/training/acknowledge",
        json={"token": token, "full_name": name, "email": email},
    )


def test_people_confirm_through_the_link_and_closing_leaves_evidence(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    campaign, token = _campaign(client, org, subs["owner"])
    link = client.post("/api/v1/training/link", json={"token": token})
    assert link.status_code == 200, link.text
    assert link.json()["title"] == "Phishing 2026"
    first = _ack(client, token, "ana@example.com")
    assert (first.status_code, first.json()) == (200, {"recorded": True})  # type: ignore[attr-defined]
    again = _ack(client, token, "ANA@example.com", "Someone else")
    assert again.json() == {"recorded": False}  # type: ignore[attr-defined]
    url = f"/api/v1/orgs/{org}/training-campaigns/{campaign['id']}"
    detail = client.get(url, headers=auth(subs["ana"])).json()
    assert detail["acknowledged"] == 1
    assert [(a["full_name"], a["email"]) for a in detail["acknowledgements"]] == [
        ("Ana Pérez", "ana@example.com")
    ]
    assert client.post(url + "/close", headers=auth(subs["ana"])).status_code == 403
    closed = client.post(url + "/close", headers=auth(subs["owner"]))
    assert closed.status_code == 200, closed.text
    assert closed.json()["closed_at"]
    assert client.post(url + "/close", headers=auth(subs["owner"])).status_code == 409
    late = _ack(client, token, "luis@example.com")
    assert late.status_code == 410  # type: ignore[attr-defined]
    assert late.json()["detail"]["code"] == "compliance.training_closed"  # type: ignore[attr-defined]
    statements = _statements(superuser, org, "ctl.people_awareness")
    assert len(statements) == 1
    assert "Training course “Phishing 2026”. Read confirmations: 1." in statements[0]
    assert events(superuser, org, "training.acknowledged") == 1
    assert events(superuser, org, "training.closed") == 1


def test_the_public_link_refuses_what_it_should(
    client: TestClient, superuser: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    campaign, token = _campaign(client, org, subs["owner"])
    unknown = client.post("/api/v1/training/link", json={"token": "x" * 43})
    assert (unknown.status_code, unknown.json()["detail"]["code"]) == (
        404,
        "compliance.training_link_invalid",
    )
    in_query = client.post(f"/api/v1/training/link?token={token}", json={"token": token})
    assert in_query.status_code == 400
    bad_email = _ack(client, token, "not-an-email")
    assert bad_email.status_code == 422  # type: ignore[attr-defined]
    monkeypatch.setattr(training, "MAX_ACKNOWLEDGEMENTS", 2)
    assert _ack(client, token, "a@example.com").status_code == 200  # type: ignore[attr-defined]
    assert _ack(client, token, "b@example.com").status_code == 200  # type: ignore[attr-defined]
    full = _ack(client, token, "c@example.com")
    assert (full.status_code, full.json()["detail"]["code"]) == (409, "compliance.training_full")  # type: ignore[attr-defined]
    assert _ack(client, token, "a@example.com").json() == {"recorded": False}  # type: ignore[attr-defined]
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE training_campaigns SET closes_on = :d WHERE id = :i"),
            {"d": local_today() - timedelta(days=1), "i": campaign["id"]},
        )
    assert client.post("/api/v1/training/link", json={"token": token}).status_code == 410
    due = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(subs["owner"])).json()
    assert [(d["kind"], d["id"]) for d in due] == [("training_unclosed", campaign["id"])]


def test_campaign_input_and_roles(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, ana="member")
    url = f"/api/v1/orgs/{org}/training-campaigns"
    body = {
        "title": "T",
        "material_url": "https://example.com/t",
        "closes_on": local_today().isoformat(),
    }
    assert client.post(url, json=body, headers=auth(subs["ana"])).status_code == 403
    for wrong in (
        {"material_url": "http://example.com/t"},
        # Copied into append-only evidence when the campaign closes (rule 2, #256).
        {"material_url": "https://example.com/t?X-Amz-Signature=abc"},
        {"closes_on": (local_today() - timedelta(days=1)).isoformat()},
    ):
        assert (
            client.post(url, json={**body, **wrong}, headers=auth(subs["owner"])).status_code == 422
        )
    assert client.post(url, json=body, headers=auth(subs["owner"])).status_code == 201
    assert len(client.get(url, headers=auth(subs["ana"])).json()) == 1


def test_a_link_reaches_only_its_own_campaign(
    client: TestClient, superuser: Engine, app_engine: Engine
) -> None:
    org_a, subs_a = org_with(client, superuser)
    org_b, subs_b = org_with(client, superuser)
    _, token_a = _campaign(client, org_a, subs_a["owner"])
    campaign_b, _ = _campaign(client, org_b, subs_b["owner"])
    assert _ack(client, token_a, "ana@example.com").status_code == 200  # type: ignore[attr-defined]
    detail_b = client.get(
        f"/api/v1/orgs/{org_b}/training-campaigns/{campaign_b['id']}",
        headers=auth(subs_b["owner"]),
    ).json()
    assert detail_b["acknowledged"] == 0
    with app_engine.connect() as conn, conn.begin():
        from sqlalchemy.orm import Session

        session = Session(bind=conn)
        enter_training_link_context(session, token_hash(token_a))
        seen = session.execute(text("SELECT organization_id FROM training_campaigns")).scalars()
        assert [str(o) for o in seen] == [org_a]
        changed = session.execute(text("UPDATE training_campaigns SET title = 'x'"))
        assert changed.rowcount == 0  # type: ignore[attr-defined]  # the link policy reads only
        assert session.execute(text("SELECT count(*) FROM training_acknowledgements")).scalar() == 0
        conn.rollback()


# --- incidents ----------------------------------------------------------------------------


def _incident(client: TestClient, org: str, sub: str, hours_ago: float, **flags: bool) -> dict:  # type: ignore[type-arg]  # JSON body
    body = {
        "title": "Ransomware en el servidor de ficheros",
        "aware_at": (datetime.now(UTC) - timedelta(hours=hours_ago)).isoformat(),
        "significant": flags.get("significant", False),
        "personal_data": flags.get("personal_data", False),
    }
    response = client.post(f"/api/v1/orgs/{org}/incidents", json=body, headers=auth(sub))
    assert response.status_code == 201, response.text
    return response.json()


def test_incident_clocks_run_from_pack_content_and_closing_leaves_evidence(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    incident = _incident(client, org, subs["ana"], 30, significant=True, personal_data=True)
    mine = {
        c["ref"].split(":")[1]: c for c in incident["clocks"] if c["ref"].startswith(clock_pack)
    }
    assert {k: c["state"] for k, c in mine.items()} == {
        "early": "overdue",
        "notice": "running",
        "final": "waiting",
        "breach": "running",
        "initial": "overdue",  # no classification time: the 24-hour outer limit runs
    }
    assert incident["overdue"] >= 1
    due = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(subs["ana"])).json()
    first = due[0]
    assert (first["kind"], first["overdue"], first["clock"]["es"]) == (
        "incident_clock",
        True,
        "Alerta temprana",
    )
    url = f"/api/v1/orgs/{org}/incidents/{incident['id']}/updates"
    waiting = client.post(
        url, json={"kind": "clock", "clock": f"{clock_pack}:final"}, headers=auth(subs["ana"])
    )
    assert waiting.json()["detail"]["code"] == "compliance.clock_waiting"
    met = client.post(
        url, json={"kind": "clock", "clock": f"{clock_pack}:notice"}, headers=auth(subs["ana"])
    )
    assert met.status_code == 201, met.text
    clocks = {
        c["ref"].split(":")[1]: c for c in met.json()["clocks"] if c["ref"].startswith(clock_pack)
    }
    assert (clocks["notice"]["state"], clocks["notice"]["late"]) == ("met", False)
    assert clocks["final"]["state"] == "running"
    twice = client.post(
        url, json={"kind": "clock", "clock": f"{clock_pack}:notice"}, headers=auth(subs["ana"])
    )
    assert twice.json()["detail"]["code"] == "compliance.clock_met"
    unknown = client.post(url, json={"kind": "clock", "clock": "nope:x"}, headers=auth(subs["ana"]))
    assert unknown.status_code == 422
    note = client.post(url, json={"kind": "note", "note": "Aislado"}, headers=auth(subs["ana"]))
    assert note.status_code == 201
    closed = client.post(url, json={"kind": "closed"}, headers=auth(subs["ana"]))
    assert closed.status_code == 201, closed.text
    assert closed.json()["closed_at"] and closed.json()["next_due_at"] is None
    after = client.post(url, json={"kind": "note", "note": "x"}, headers=auth(subs["ana"]))
    assert after.json()["detail"]["code"] == "compliance.incident_closed"
    statements = _statements(superuser, org, "ctl.incident_response")
    assert len(statements) == 1
    assert "Incident “Ransomware en el servidor de ficheros”." in statements[0]
    assert "Notification (Synthetic): recorded on " in statements[0]
    assert "on time." in statements[0]
    assert "Early warning (Synthetic): not recorded." in statements[0]
    due = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(subs["ana"])).json()
    assert [d for d in due if d["kind"] == "incident_clock"] == []
    assert events(superuser, org, "incident.clock_met") == 1
    assert events(superuser, org, "incident.closed") == 1


def _clock(incident: dict, pack: str, key: str) -> dict:  # type: ignore[type-arg]  # JSON body
    return next(c for c in incident["clocks"] if c["ref"] == f"{pack}:{key}")


def test_a_clock_runs_from_the_classification_given_on_creation(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    aware = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=3)
    classified = aware + timedelta(hours=2)
    body = {
        "title": "Caída del core bancario",
        "aware_at": aware.isoformat(),
        "classified_at": classified.isoformat(),
        "significant": True,
        "personal_data": False,
    }
    response = client.post(f"/api/v1/orgs/{org}/incidents", json=body, headers=auth(subs["owner"]))
    assert response.status_code == 201, response.text
    incident = response.json()
    assert datetime.fromisoformat(incident["classified_at"]) == classified
    initial = _clock(incident, clock_pack, "initial")
    assert initial["state"] == "running"
    assert datetime.fromisoformat(initial["due_at"]) == classified + timedelta(hours=4)
    with superuser.connect() as conn:
        metadata = conn.execute(
            text(
                "SELECT metadata FROM audit_events WHERE organization_id = :o"
                " AND action = 'incident.created'"
            ),
            {"o": org},
        ).scalar_one()
    assert metadata["classified"] is True


def test_a_late_classification_makes_the_incident_significant_once(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    incident = _incident(client, org, subs["ana"], 30)
    assert incident["classified_at"] is None
    assert [c for c in incident["clocks"] if c["ref"].startswith(clock_pack)] == []
    url = f"/api/v1/orgs/{org}/incidents/{incident['id']}/updates"
    at = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=30)
    classified = client.post(
        url, json={"kind": "classified", "classified_at": at.isoformat()}, headers=auth(subs["ana"])
    )
    assert classified.status_code == 201, classified.text
    after = classified.json()
    assert after["significant"] is True
    initial = _clock(after, clock_pack, "initial")
    # Classified 29.5 h after awareness: the 24-hour limit has lapsed, 4 h from classification.
    assert datetime.fromisoformat(initial["due_at"]) == at + timedelta(hours=4)
    assert initial["state"] == "running"
    assert _clock(after, clock_pack, "early")["state"] == "overdue"
    again = client.post(
        url, json={"kind": "classified", "classified_at": at.isoformat()}, headers=auth(subs["ana"])
    )
    assert (again.status_code, again.json()["detail"]["code"]) == (
        409,
        "compliance.incident_classified",
    )
    assert events(superuser, org, "incident.classified") == 1


def test_a_classification_time_is_after_awareness_and_not_in_the_future(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    aware = datetime.now(UTC) - timedelta(hours=2)
    base = {"title": "X", "aware_at": aware.isoformat(), "personal_data": False}
    url = f"/api/v1/orgs/{org}/incidents"
    for wrong in (
        {"significant": True, "classified_at": (aware - timedelta(hours=1)).isoformat()},
        {
            "significant": True,
            "classified_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        },
        {"significant": False, "classified_at": aware.isoformat()},
    ):
        response = client.post(url, json={**base, **wrong}, headers=auth(subs["owner"]))
        assert response.status_code == 422, wrong
    created = client.post(url, json={**base, "significant": False}, headers=auth(subs["owner"]))
    updates = f"{url}/{created.json()['id']}/updates"
    for wrong in (
        {"kind": "classified"},
        {"kind": "classified", "classified_at": (aware - timedelta(hours=1)).isoformat()},
        {"kind": "note", "note": "x", "classified_at": aware.isoformat()},
    ):
        response = client.post(updates, json=wrong, headers=auth(subs["owner"]))
        assert response.status_code == 422, wrong


def test_clocks_follow_the_flags(client: TestClient, superuser: Engine, clock_pack: str) -> None:
    org, subs = org_with(client, superuser)
    plain = _incident(client, org, subs["owner"], 1)
    assert [c for c in plain["clocks"] if c["ref"].startswith(clock_pack)] == []
    data = _incident(client, org, subs["owner"], 1, personal_data=True)
    assert [c["ref"] for c in data["clocks"] if c["ref"].startswith(clock_pack)] == [
        f"{clock_pack}:breach"
    ]
    listed = client.get(f"/api/v1/orgs/{org}/incidents", headers=auth(subs["owner"])).json()
    assert len(listed) == 2 and "clocks" not in listed[0]


def test_incident_input_and_roles(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    url = f"/api/v1/orgs/{org}/incidents"
    body = {
        "title": "X",
        "aware_at": datetime.now(UTC).isoformat(),
        "significant": False,
        "personal_data": False,
    }
    auditor = _add(superuser, client, org, "auditor", _future())
    assert client.post(url, json=body, headers=auth(auditor)).status_code == 403
    future = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    naive = datetime.now().replace(tzinfo=None).isoformat()
    for wrong in ({"aware_at": future}, {"aware_at": naive}, {"title": " "}):
        assert (
            client.post(url, json={**body, **wrong}, headers=auth(subs["owner"])).status_code == 422
        )
    created = client.post(url, json=body, headers=auth(subs["owner"])).json()
    updates = f"{url}/{created['id']}/updates"
    assert (
        client.post(updates, json={"kind": "note"}, headers=auth(subs["owner"])).status_code == 422
    )
    assert client.get(f"{url}/{created['id']}", headers=auth(auditor)).status_code == 200
    other, other_subs = org_with(client, superuser)
    assert (
        client.get(
            f"/api/v1/orgs/{other}/incidents/{created['id']}", headers=auth(other_subs["owner"])
        ).status_code
        == 404
    )


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ("training_campaigns", {"SELECT", "INSERT", "UPDATE"}),
        ("training_acknowledgements", {"SELECT", "INSERT"}),
        ("incidents", {"SELECT", "INSERT"}),
        ("incident_updates", {"SELECT", "INSERT"}),
    ],
)
def test_part_b_grants(superuser: Engine, table: str, expected: set[str]) -> None:
    with superuser.begin() as conn:
        grants = set(
            conn.scalars(
                text(
                    "SELECT privilege_type FROM information_schema.role_table_grants"
                    " WHERE grantee = 'atesta_app' AND table_name = :t"
                ),
                {"t": table},
            )
        )
    assert grants == expected


def test_the_incident_form_reads_the_official_criteria_of_active_packs(
    client: TestClient, superuser: Engine
) -> None:
    key = f"criteria_{uuid.uuid4().hex}"
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes,"
                " status, attributes, catalog_version) VALUES (:k, 'Synthetic', '1', 'EU',"
                " 'synthetic', 'test', 'released', CAST(:a AS jsonb), 'v1')"
            ),
            {
                "k": key,
                "a": json.dumps(
                    {"incident_criteria": [{"needs": "significant", "requirement": "r1"}]}
                ),
            },
        )
        conn.execute(
            text(
                "INSERT INTO requirements"
                " (framework_key, code, title_es, title_en, source, attributes)"
                " VALUES (:k, 'r1', 'Apartado 3', 'Paragraph 3', 'https://example.test/r1',"
                " CAST(:a AS jsonb))"
            ),
            {
                "k": key,
                "a": json.dumps(
                    {
                        "official_text_es": "Significativo si…",
                        "official_text_en": "Significant if…",
                    }
                ),
            },
        )
    try:
        org, subs = org_with(client, superuser)
        found = client.get(f"/api/v1/orgs/{org}/incidents/criteria", headers=auth(subs["owner"]))
        assert found.status_code == 200, found.text
        mine = [c for c in found.json() if c["framework_key"] == key]
        assert mine == [
            {
                "needs": "significant",
                "framework_key": key,
                "framework_name": "Synthetic",
                "requirement": "r1",
                "title_es": "Apartado 3",
                "title_en": "Paragraph 3",
                "text_es": "Significativo si…",
                "text_en": "Significant if…",
                "source": "https://example.test/r1",
            }
        ]
    finally:
        with superuser.begin() as conn:
            conn.execute(text("DELETE FROM requirements WHERE framework_key = :k"), {"k": key})
            conn.execute(text("DELETE FROM frameworks WHERE key = :k"), {"k": key})


def test_inline_official_criteria_are_served_as_written(
    client: TestClient, superuser: Engine
) -> None:
    key = f"inline_{uuid.uuid4().hex}"
    text_block = {
        "section": "Artículo 3",
        "title_es": "Incidentes significativos",
        "title_en": "Significant incidents",
        "official_text_es": "1. Texto oficial.",
        "official_text_en": "1. Official text.",
        "source": "https://example.test/act#art_3",
        "source_sha256": "b" * 64,
    }
    criteria = [{"needs": "significant", "text": text_block}]
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes,"
                " status, attributes, catalog_version) VALUES (:k, 'Synthetic', '1', 'EU',"
                " 'synthetic', 'test', 'released', CAST(:a AS jsonb), 'v1')"
            ),
            {"k": key, "a": json.dumps({"incident_criteria": criteria})},
        )
    try:
        org, subs = org_with(client, superuser)
        found = client.get(f"/api/v1/orgs/{org}/incidents/criteria", headers=auth(subs["owner"]))
        mine = [c for c in found.json() if c["framework_key"] == key]
        assert [(c["requirement"], c["text_en"], c["source"]) for c in mine] == [
            ("Artículo 3", "1. Official text.", "https://example.test/act#art_3")
        ]
    finally:
        with superuser.begin() as conn:
            conn.execute(text("DELETE FROM frameworks WHERE key = :k"), {"k": key})


def _follow(client: TestClient, org: str, sub: str, pack: str, followed: bool) -> None:
    url = f"/api/v1/orgs/{org}/frameworks/{pack}/goal"
    response = client.post(url, json={"followed": followed}, headers=auth(sub))
    assert response.status_code == 201, response.text


def _of(incident: dict, pack: str) -> list[str]:  # type: ignore[type-arg]  # JSON body
    return [c["ref"].split(":")[1] for c in incident["clocks"] if c["ref"].startswith(pack)]


def test_a_significant_incident_starts_only_the_clocks_of_followed_frameworks(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    base = f"/api/v1/orgs/{org}"
    _follow(client, org, owner, clock_pack, False)
    incident = _incident(client, org, owner, 1, significant=True, personal_data=True)
    assert _of(incident, clock_pack) == ["breach"]  # that duty depends on no choice
    named = {"key": clock_pack, "name": "Synthetic"}
    assert named in incident["unfollowed"]
    due = client.get(f"{base}/routines/due", headers=auth(owner)).json()
    ours = [d["clock"]["es"] for d in due if d["kind"] == "incident_clock"]
    assert "Alerta temprana" not in ours and "Violación de datos" in ours
    url = f"{base}/incidents/{incident['id']}"
    hidden = {"kind": "clock", "clock": f"{clock_pack}:early"}
    refused = client.post(f"{url}/updates", json=hidden, headers=auth(owner))
    assert refused.json()["detail"]["code"] == "compliance.clock_unknown"

    _follow(client, org, owner, clock_pack, True)
    back = client.get(url, headers=auth(owner)).json()
    assert _of(back, clock_pack) == ["early", "notice", "final", "breach", "initial"]
    assert named not in back["unfollowed"]


def test_a_notice_already_sent_stays_when_the_framework_is_dropped(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    incident = _incident(client, org, owner, 1, significant=True)
    url = f"/api/v1/orgs/{org}/incidents/{incident['id']}"
    sent = {"kind": "clock", "clock": f"{clock_pack}:early"}
    assert client.post(f"{url}/updates", json=sent, headers=auth(owner)).status_code == 201
    _follow(client, org, owner, clock_pack, False)
    assert _of(client.get(url, headers=auth(owner)).json(), clock_pack) == ["early"]


def test_a_plain_incident_names_no_framework(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    _follow(client, org, subs["owner"], clock_pack, False)
    assert _incident(client, org, subs["owner"], 1)["unfollowed"] == []


def test_what_is_closed_or_exported_names_the_frameworks_left_out(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    incident = _incident(client, org, owner, 100, significant=True)
    dossier = f"/api/v1/orgs/{org}/frameworks/{clock_pack}/dossier"

    def overdue() -> int:
        read = client.get(dossier, headers=auth(owner))
        assert read.status_code == 200, read.text
        count: int = read.json()["summary"]["routines"]["incident_clocks_overdue"]
        return count

    before = overdue()
    assert before > 0
    _follow(client, org, owner, clock_pack, False)
    assert overdue() == before  # the dossier of a framework speaks of that framework
    url = f"/api/v1/orgs/{org}/incidents/{incident['id']}"
    closed = client.post(f"{url}/updates", json={"kind": "closed"}, headers=auth(owner))
    assert closed.status_code == 201, closed.text
    named = {"key": clock_pack, "name": "Synthetic"}
    assert named in client.get(url, headers=auth(owner)).json()["unfollowed"]
    (statement,) = _statements(superuser, org, "ctl.incident_response")
    left_out = statement.split("the organization does not follow: ")[1]
    assert "Synthetic" in left_out
    _follow(client, org, owner, clock_pack, True)  # later choices do not rewrite what was closed
    after = client.get(url, headers=auth(owner)).json()
    assert named in after["unfollowed"] and _of(after, clock_pack) == []
    (listed,) = client.get(f"/api/v1/orgs/{org}/incidents", headers=auth(owner)).json()
    assert named in listed["unfollowed"]
