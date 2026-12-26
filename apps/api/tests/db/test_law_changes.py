"""Amendments behind an organization's frameworks (law-watch spec), on real Postgres with RLS."""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.billing import api as billing
from atesta_api.modules.compliance import law_catalog
from atesta_api.modules.compliance.api import law_notices
from atesta_api.modules.compliance.law_catalog import LawWatch
from atesta_api.modules.notifications.api import MemoryMailer, send_law_notices
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_billing import _plan
from .test_members import events, org_with
from .test_notify_daily import in_org
from .test_notify_daily import mailer as mailer
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import assessment, base
from .test_requirement_register import pack as pack

TOMORROW = date.today() + timedelta(days=1)  # never before the organization, in any time zone


def _change(framework: str, number: int, **over: object) -> dict[str, object]:
    return {
        "act": "BOE-A-2020-1",
        "amended_by": f"BOE-A-2020-{number}",
        "title": f"Ley que modifica {number}",
        "published_on": f"2020-02-{number}",
        "in_force_on": f"2020-03-{number}",
        "provisions": [
            {"name": "Artículo 2", "change": "amended", "block": "a2"},
            {"name": "Artículo 3", "change": "repealed"},
        ],
        "requirements": {framework: ["m.cat", "m.dim"]},
        "recorded_on": TOMORROW,
        **over,
    }


@pytest.fixture
def watched(monkeypatch: pytest.MonkeyPatch, pack: str) -> Iterator[str]:
    """One new change, one from before any organization, and one from the watch's start."""
    act = {
        "id": "BOE-A-2020-1",
        "title": "Ley sintética",
        "url": "https://www.boe.es/buscar/act.php?id=BOE-A-2020-1",
        "frameworks": [pack],
        "checked_through": "2020-03-01",
    }
    changes = [
        _change(pack, 12),
        _change(pack, 11, recorded_on="2020-02-20"),
        _change(pack, 10, history=True, requirements={}),
    ]
    watch = LawWatch.model_validate({"acts": [act], "changes": changes})
    monkeypatch.setattr(law_catalog, "law_watch", lambda: watch)
    monkeypatch.setattr("atesta_api.modules.compliance.due.law_watch", lambda: watch)
    yield pack


def url(org: str) -> str:
    return f"/api/v1/orgs/{org}/law-changes"


def read(client: TestClient, org: str, sub: str) -> dict[str, Any]:
    response = client.get(url(org), headers=auth(sub))
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_a_change_shows_its_provisions_and_only_this_organizations_record(
    client: TestClient, superuser: Engine, watched: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    other, other_subs = org_with(client, superuser)
    recorded = client.post(
        base(org, watched) + "/register/m.cat", json=assessment(), headers=auth(subs["owner"])
    )
    assert recorded.status_code == 201, recorded.text
    found = read(client, org, subs["ana"])
    assert [a["checked_through"] for a in found["acts"]] == ["2020-03-01"]
    assert found["unwatched"]  # the synthetic catalog has more frameworks than the act covers
    assert [(c["title"], c["pending"]) for c in found["changes"]] == [
        ("Ley que modifica 12", True),
        ("Ley que modifica 11", False),
        ("Ley que modifica 10", False),
    ]
    new = found["changes"][0]
    assert new["url"].endswith("id=BOE-A-2020-12")
    assert [(p["name"], p["change"], p["url"][-3:]) for p in new["provisions"]] == [
        ("Artículo 2", "amended", "#a2"),
        ("Artículo 3", "repealed", "0-1"),
    ]
    (framework,) = new["frameworks"]
    assert [(r["code"], r["state"]) for r in framework["requirements"]] == [
        ("m.cat", "implemented"),
        ("m.dim", None),
    ]
    (theirs,) = read(client, other, other_subs["owner"])["changes"][0]["frameworks"]
    assert {r["state"] for r in theirs["requirements"]} == {None}


def test_an_eu_act_links_to_eur_lex_and_names_its_language(
    client: TestClient, superuser: Engine, watched: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    page = "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32020R0001"
    act = {
        "id": "32020R0001",
        "title": "Synthetic Regulation",
        "url": page,
        "frameworks": [watched],
        "checked_through": "2020-03-01",
    }
    corrects = _change(
        watched,
        12,
        act="32020R0001",
        amended_by="32020R0001R(02)",
        title="Corrección de errores",
        title_language="es",
        provisions=[{"name": "Article 5(1)", "change": "corrected", "block": "art_5"}],
    )
    watch = LawWatch.model_validate({"acts": [act], "changes": [corrects]})
    monkeypatch.setattr(law_catalog, "law_watch", lambda: watch)
    found = read(client, org, subs["owner"])
    assert found["acts"][0]["title_language"] == "en"
    (change,) = found["changes"]
    assert (change["act_language"], change["title_language"]) == ("en", "es")
    assert change["url"].endswith("uri=CELEX:32020R0001R%2802%29")
    (provision,) = change["provisions"]
    assert (provision["change"], provision["url"]) == ("corrected", f"{page}#art_5")


def test_who_joins_between_the_record_and_its_release_is_told(
    client: TestClient, superuser: Engine, watched: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    today = date.today()
    changes = [
        _change(watched, 12, recorded_on=today - timedelta(days=9)),
        _change(watched, 11, recorded_on=today - timedelta(days=40)),
    ]
    acts = law_catalog.law_watch().acts
    watch = LawWatch.model_validate({"acts": [a.model_dump() for a in acts], "changes": changes})
    monkeypatch.setattr(law_catalog, "law_watch", lambda: watch)
    found = read(client, org, subs["owner"])["changes"]
    assert [c["pending"] for c in found] == [True, False]


def test_an_admin_reviews_and_nobody_else(
    client: TestClient, superuser: Engine, watched: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    other, other_subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    change = read(client, org, auditor)["changes"][0]["id"]
    target = f"{url(org)}/{change}/reviews"
    body = {"outcome": "action_needed", "note": " Revisar   el procedimiento "}
    for sub in (subs["ana"], auditor):
        assert client.post(target, json=body, headers=auth(sub)).status_code == 403
    assert client.post(target, json=body, headers=auth(other_subs["owner"])).status_code == 404
    owner = auth(subs["owner"])
    for note in ("  ", "Revisar\x07", "Revisar\x00"):
        bad = {"outcome": "action_needed", "note": note}
        assert client.post(target, json=bad, headers=owner).status_code == 422
    done = client.post(target, json=body, headers=owner)
    assert done.status_code == 201, done.text
    late = client.post(target, json=body, headers=owner)  # a second admin, with the page open
    assert late.status_code == 409
    assert late.json()["detail"]["code"] == "compliance.law_change_reviewed"
    again = {"outcome": "no_action", "reviews_seen": 1}
    assert client.post(target, json=again, headers=owner).status_code == 201
    first = read(client, org, subs["ana"])["changes"][0]
    assert first["pending"] is False
    assert [(r["outcome"], r["note"]) for r in first["reviews"]] == [
        ("no_action", ""),
        ("action_needed", "Revisar el procedimiento"),
    ]
    assert [r["action"] and r["action"]["framework_key"] for r in first["reviews"]] == [
        None,
        first["frameworks"][0]["framework_key"],
    ]
    with superuser.connect() as conn:
        actions = conn.execute(
            text(
                "SELECT title, detail, requirement_code FROM corrective_actions"
                " WHERE organization_id = :o"
            ),
            {"o": org},
        ).all()
    ((title, detail, code),) = actions  # only the review that asks for one opens it
    assert title.startswith("Regulatory change: ") and len(title) <= 200
    assert (detail, code) == ("Revisar el procedimiento", None)
    assert read(client, other, other_subs["owner"])["changes"][0]["reviews"] == []
    assert events(superuser, org, "law_change.reviewed") == 2
    with superuser.connect() as conn:
        details = conn.execute(
            text(
                "SELECT string_agg(e::text, ' ') FROM audit_events e"
                " WHERE organization_id = :o AND action = 'law_change.reviewed'"
            ),
            {"o": org},
        ).scalar_one()
    assert "procedimiento" not in details
    unknown = f"{url(org)}/{org}/reviews"
    missing = client.post(unknown, json={"outcome": "no_action"}, headers=owner)
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "compliance.law_change_not_found"


def test_none_affected_is_said_only_when_someone_checked_it(
    client: TestClient, superuser: Engine, watched: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    assert [c["affected"] for c in read(client, org, subs["owner"])["changes"]] == [
        "listed",
        "listed",
        "none",
    ]
    watch = law_catalog.law_watch()
    act = watch.acts[0].model_copy(update={"frameworks": [watched, "closed"]})
    unknown = watch.changes[0].model_copy(update={"requirements": None})
    closed = watch.changes[1].model_copy(update={"requirements": {"closed": ["x"]}})
    changed = watch.model_copy(update={"acts": [act], "changes": [unknown, closed]})
    monkeypatch.setattr(law_catalog, "law_watch", lambda: changed)
    assert [c["affected"] for c in read(client, org, subs["owner"])["changes"]] == [
        "unknown",
        "elsewhere",
    ]


def test_only_a_pending_change_is_work_to_do(
    client: TestClient, superuser: Engine, watched: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])

    def due() -> list[tuple[str, str]]:
        items = client.get(f"/api/v1/orgs/{org}/routines/due", headers=owner).json()
        return [(i["title"], i["id"]) for i in items if i["kind"] == "law_change"]

    ((title, change),) = due()
    assert title == "Ley que modifica 12"
    client.post(f"{url(org)}/{change}/reviews", json={"outcome": "no_action"}, headers=owner)
    assert due() == []


def test_a_framework_outside_the_plan_brings_no_change(
    client: TestClient, superuser: Engine, watched: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    _plan(superuser, org, "under_20")
    monkeypatch.setattr(billing, "_grants", lambda: ({billing.Plan.UNDER_20: {}}, {}))
    assert read(client, org, subs["owner"]) == {"acts": [], "unwatched": [], "changes": []}


def test_a_framework_the_organization_stopped_following_brings_no_change(
    client: TestClient, superuser: Engine, watched: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    assert read(client, org, subs["owner"])["acts"]
    goal = f"/api/v1/orgs/{org}/frameworks/{watched}/goal"
    off = {"followed": False, "audit_on": None}
    assert client.post(goal, json=off, headers=owner).status_code == 201
    found = read(client, org, subs["owner"])
    assert (found["acts"], found["changes"]) == ([], [])


def test_owners_and_admins_get_each_change_once_unless_they_turned_it_off(
    client: TestClient,
    superuser: Engine,
    watched: str,
    db_commit: sessionmaker[Session],
    mailer: MemoryMailer,
) -> None:
    org, subs = org_with(client, superuser, adm="admin", quiet="admin", ana="member")
    off = client.put(
        f"/api/v1/orgs/{org}/notifications/preferences",
        json={"kind": "law_change", "enabled": False},
        headers=auth(subs["quiet"]),
    )
    assert off.status_code < 300, off.text
    for _ in range(2):
        with in_org(db_commit, org) as session:
            send_law_notices(
                session,
                uuid.UUID(org),
                law_notices(session, uuid.UUID(org)),
                now=datetime.now(UTC),
            )
            session.commit()
    assert len(mailer.sent) == 2
    body = mailer.sent[0].body
    assert "Ley que modifica 12" in body and "Ley que modifica 11" not in body
