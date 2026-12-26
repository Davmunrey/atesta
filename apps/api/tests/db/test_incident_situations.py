"""Incident situations of framework packs (incident-situations spec), on real PostgreSQL."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import events, org_with
from .test_routines import _statements
from .test_routines_b import _follow


def _case(key: str, title: str, after: str | None = None) -> dict[str, object]:
    source = {
        "section": "Artículo 3",
        "title_es": "Artículo 3",
        "title_en": "Article 3",
        "official_text_es": f"Texto oficial: {key}",
        "official_text_en": f"Official text: {key}",
        "source": "https://example.test/act",
        "source_sha256": "a" * 64,
    }
    names = {"title_es": f"{title} (es)", "title_en": title}
    return {"key": key, **names, "text": source, "after": after}


def _clock(key: str, needs: str, hours: int, **extra: object) -> dict[str, object]:
    names = {"title_es": f"{key} (es)", "title_en": key}
    return {"key": key, **names, "needs": needs, "hours": hours, "requirement": "r1", **extra}


CONTENT = {
    "incident_situations": [
        _case("fault", "Fault in a product"),
        _case("fixed", "Fix available", after="fault"),
        _case("grave", "Grave case", after="fault"),
    ],
    "reporting_clocks": [
        _clock("warning", "fault", 24),
        _clock("closing", "fault", 336, starts="fixed"),
        _clock("report", "fault", 360, unless=["grave"]),
        _clock("shorter", "grave", 240, starts="fault"),
    ],
}


@pytest.fixture
def pack(superuser: Engine) -> Iterator[str]:
    key = f"cases_{uuid.uuid4().hex}"
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes,"
                " status, attributes, catalog_version) VALUES (:k, 'Synthetic', '1', 'EU',"
                " 'synthetic', 'test', 'released', CAST(:a AS jsonb), 'v1')"
            ),
            {"k": key, "a": json.dumps(CONTENT)},
        )
    yield key
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM frameworks WHERE key = :k"), {"k": key})


AWARE = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=30)


def _create(client: TestClient, org: str, sub: str, *situations: str) -> object:
    body = {
        "title": "Fallo en el producto",
        "aware_at": AWARE.isoformat(),
        "significant": False,
        "personal_data": False,
        "situations": list(situations),
    }
    return client.post(f"/api/v1/orgs/{org}/incidents", json=body, headers=auth(sub))


def _states(incident: dict, pack: str) -> dict[str, tuple[str, str | None]]:  # type: ignore[type-arg]  # JSON body
    return {
        c["ref"].split(":")[1]: (c["state"], c["waits_for"])
        for c in incident["clocks"]
        if c["ref"].startswith(pack)
    }


def _due(incident: dict, ref: str) -> datetime:  # type: ignore[type-arg]  # JSON body
    return datetime.fromisoformat(next(c["due_at"] for c in incident["clocks"] if c["ref"] == ref))


def test_a_case_starts_its_deadlines_and_reaches_the_evidence(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = subs["ana"]
    plain = _create(client, org, ana).json()  # type: ignore[attr-defined]
    assert _states(plain, pack) == {}
    created = _create(client, org, ana, f"{pack}:fault")
    assert created.status_code == 201, created.text  # type: ignore[attr-defined]
    incident = created.json()  # type: ignore[attr-defined]
    assert _states(incident, pack) == {
        "warning": ("overdue", None),
        "closing": ("waiting", f"{pack}:fixed"),
        "report": ("running", None),
    }
    assert _due(incident, f"{pack}:warning") == AWARE + timedelta(hours=24)
    due = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(ana)).json()
    assert "warning" in [d["clock"]["en"] for d in due if d["kind"] == "incident_clock"]

    url = f"/api/v1/orgs/{org}/incidents/{incident['id']}/updates"
    fixed = AWARE + timedelta(hours=10)
    later = {"kind": "situation", "situation": f"{pack}:fixed", "known_at": fixed.isoformat()}
    after = client.post(url, json=later, headers=auth(ana))
    assert after.status_code == 201, after.text
    assert _due(after.json(), f"{pack}:closing") == fixed + timedelta(days=14)
    twice = client.post(url, json=later, headers=auth(ana))
    assert (twice.status_code, twice.json()["detail"]["code"]) == (
        409,
        "compliance.situation_recorded",
    )
    grave = {**later, "situation": f"{pack}:grave"}
    strict = client.post(url, json=grave, headers=auth(ana)).json()
    assert list(_states(strict, pack)) == ["warning", "closing", "shorter"]
    assert _due(strict, f"{pack}:shorter") == AWARE + timedelta(days=10)
    assert events(superuser, org, "incident.situation") == 2

    assert client.post(url, json={"kind": "closed"}, headers=auth(ana)).status_code == 201
    (statement,) = _statements(superuser, org, "ctl.incident_response")
    assert f"Fault in a product (Synthetic): recorded as of {AWARE:%Y-%m-%dT%H:%M}" in statement
    assert "Fix available (Synthetic): recorded as of " in statement


def test_what_a_case_refuses(client: TestClient, superuser: Engine, pack: str) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]

    def code(response: object) -> tuple[int, str]:
        return response.status_code, response.json()["detail"]["code"]  # type: ignore[attr-defined]

    assert code(_create(client, org, owner, "nope:x")) == (422, "compliance.situation_unknown")
    assert code(_create(client, org, owner, f"{pack}:fixed")) == (
        422,
        "compliance.situation_too_early",
    )
    # Given in any order, both are recorded.
    both = _create(client, org, owner, f"{pack}:fixed", f"{pack}:fault")
    assert both.status_code == 201  # type: ignore[attr-defined]
    twice = _create(client, org, owner, f"{pack}:fault", f"{pack}:fault")
    assert twice.status_code == 422  # type: ignore[attr-defined]

    incident = _create(client, org, owner).json()  # type: ignore[attr-defined]
    url = f"/api/v1/orgs/{org}/incidents/{incident['id']}/updates"
    known = AWARE + timedelta(hours=1)
    body = {"kind": "situation", "situation": f"{pack}:fault", "known_at": known.isoformat()}
    early = {**body, "known_at": (AWARE - timedelta(hours=1)).isoformat()}
    assert code(client.post(url, json=early, headers=auth(owner))) == (
        422,
        "compliance.situation_before_aware",
    )
    follows = {**body, "situation": f"{pack}:fixed"}
    assert code(client.post(url, json=follows, headers=auth(owner))) == (
        422,
        "compliance.situation_too_early",
    )
    for wrong in (
        {**body, "known_at": None},
        {**body, "situation": None},
        {**body, "known_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()},
        {"kind": "note", "note": "x", "situation": f"{pack}:fault"},
    ):
        assert client.post(url, json=wrong, headers=auth(owner)).status_code == 422, wrong


def test_only_a_followed_framework_offers_its_cases(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    base = f"/api/v1/orgs/{org}/incidents"

    def offered() -> dict[str, bool]:
        found = client.get(f"{base}/situations", headers=auth(owner))
        assert found.status_code == 200, found.text
        return {s["ref"]: s["followed"] for s in found.json() if s["framework_key"] == pack}

    assert offered() == {f"{pack}:{k}": True for k in ("fault", "fixed", "grave")}
    incident = _create(client, org, owner, f"{pack}:fault").json()  # type: ignore[attr-defined]
    _follow(client, org, owner, pack, False)
    assert set(offered().values()) == {False}
    read = client.get(f"{base}/{incident['id']}", headers=auth(owner)).json()
    assert _states(read, pack) == {}
    assert {"key": pack, "name": "Synthetic"} in read["unfollowed"]
    refused = _create(client, org, owner, f"{pack}:fault")
    assert refused.json()["detail"]["code"] == "compliance.situation_unknown"  # type: ignore[attr-defined]
