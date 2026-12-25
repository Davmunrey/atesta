"""Frameworks followed and audit dates (home-goals spec), on real PostgreSQL."""

import json
from datetime import timedelta
from typing import Any

from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import org_with, uid
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import SCOPE, assessment, base
from .test_requirement_register import pack as pack


def _entry(client: TestClient, org: str, sub: str, key: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/orgs/{org}/readiness", headers=auth(sub))
    assert response.status_code == 200, response.text
    return next(e for e in response.json() if e["key"] == key)


def test_an_admin_sets_the_audit_date_and_stops_following_a_framework(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    owner, ana = auth(subs["owner"]), auth(subs["ana"])
    url = f"/api/v1/orgs/{org}/frameworks/{pack}/goal"
    entry = _entry(client, org, subs["ana"], pack)
    assert (entry["followed"], entry["audit_on"]) == (True, None)  # by default, as before

    body = {"followed": True, "audit_on": "2027-03-01"}
    assert client.post(url, json=body, headers=ana).status_code == 403
    assert client.post(url, json=body, headers=owner).status_code == 201
    assert _entry(client, org, subs["ana"], pack)["audit_on"] == "2027-03-01"

    tomorrow = (local_today() + timedelta(days=1)).isoformat()
    client.post(
        base(org, pack) + "/register/m.none/assignment",
        json={"owner_user_id": uid(client, subs["ana"]), "due_on": tomorrow},
        headers=owner,
    )
    work = f"/api/v1/orgs/{org}/my-work"
    assert [i["code"] for i in client.get(work, headers=ana).json()] == ["m.none"]
    off = {"followed": False, "audit_on": "2027-03-01"}
    assert client.post(url, json=off, headers=owner).status_code == 201
    assert _entry(client, org, subs["ana"], pack)["followed"] is False
    assert client.get(work, headers=ana).json() == []
    # Nothing recorded is lost: following it again brings the work back.
    client.post(url, json=body, headers=owner)
    assert [i["code"] for i in client.get(work, headers=ana).json()] == ["m.none"]

    unknown = f"/api/v1/orgs/{org}/frameworks/nope/goal"
    assert client.post(unknown, json=body, headers=owner).status_code == 404
    with superuser.connect() as conn:
        events = conn.execute(
            text(
                "SELECT metadata FROM audit_events WHERE organization_id = :o"
                " AND action = 'framework.goal_set' ORDER BY occurred_at"
            ),
            {"o": org},
        ).scalars()
        assert [e["followed"] for e in events] == [True, False, True]


def test_a_goal_belongs_to_one_organization(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    url = f"/api/v1/orgs/{org}/frameworks/{pack}/goal"
    body = {"followed": False, "audit_on": None}
    assert client.post(url, json=body, headers=auth(other_subs["owner"])).status_code in (403, 404)
    assert client.post(url, json=body, headers=auth(subs["owner"])).status_code == 201
    assert _entry(client, other, other_subs["owner"], pack)["followed"] is True


def test_readiness_counts_each_of_the_packs_groups(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    groups = json.dumps({"groups_es": [{"prefix": "m", "title": "Medidas sintéticas"}]})
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET attributes = attributes || CAST(:g AS jsonb) WHERE key=:k"),
            {"g": groups, "k": pack},
        )
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    client.post(base(org, pack) + "/scope", json={"axis_values": SCOPE}, headers=owner)
    before = _entry(client, org, subs["owner"], pack)["groups"]
    client.post(base(org, pack) + "/register/m.cat", json=assessment(), headers=owner)
    client.post(
        base(org, pack) + "/register/m.dim",
        json=assessment(implementation="partially_implemented"),
        headers=owner,
    )
    [group] = _entry(client, org, subs["owner"], pack)["groups"]
    assert before == [{**group, "assessed": 0, "open": 3}]
    assert (group["prefix"], group["total"], group["assessed"], group["open"]) == ("m", 3, 2, 2)
