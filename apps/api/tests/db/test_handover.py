"""A person leaves and their work does not (customer-experience spec, #715), on real PostgreSQL."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from .conftest import auth, new_sub
from .test_audit_rehearsals import SUPPLIER
from .test_framework_goals import _entry
from .test_governance import OBJECTIVE, Api, day
from .test_members import events, org_with, uid
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import pack as pack

NONE = dict.fromkeys(("measures", "tasks", "records", "risks", "objectives", "followups"), 0)


def _with_work(
    client: TestClient, superuser: Engine, pack: str
) -> tuple[Api, dict[str, str], dict[str, str]]:
    """An organization where Ana has one piece of every kind, and Leo has none."""
    org, subs = org_with(client, superuser, ana="member", leo="member", adm="admin")
    api = Api(client, org, subs["owner"])
    ids = {name: uid(client, sub) for name, sub in subs.items()}
    hers: dict[str, Any] = {"owner_user_id": ids["ana"], "due_on": day(20)}
    api.ok("POST", f"/frameworks/{pack}/register/m.none/assignment", hers)
    api.ok("POST", "/tasks", {"title": "Renovar el certificado", "starts_on": day(1), **hers})
    supplier = api.ok("POST", "/suppliers", SUPPLIER)["id"]
    charge = {"kind": "supplier", "record_id": supplier, "owner_user_id": ids["ana"]}
    api.ok("POST", "/record-owners", charge)
    api.ok("POST", f"/suppliers/{supplier}/followups", {"title": "Pedir el certificado", **hers})
    risk = {"title": "Impago", "category": "financial", "owner_user_id": ids["ana"]}
    ids["risk"] = api.ok("POST", "/risks", risk)["id"]
    objective = api.ok("POST", "/objectives", {**OBJECTIVE, "owner_user_id": ids["ana"]})
    ids |= {"supplier": supplier, "objective": objective["id"]}
    return api, subs, ids


def _owners(api: Api, pack: str, ids: dict[str, str]) -> dict[str, str | None]:
    items = api.ok("GET", "/plan")["items"]
    [task] = [i for i in items if i["title_es"] == "Renovar el certificado"]
    measures = api.ok("GET", f"/frameworks/{pack}/register")["items"]
    [measure] = [m for m in measures if m["code"] == "m.none"]
    [followup] = api.ok("GET", f"/suppliers/{ids['supplier']}/followups")
    assert (measure["assignment"]["due_on"], followup["due_on"]) == (day(20), day(20))
    return {
        "measures": measure["assignment"]["owner_user_id"],
        "tasks": task["owner_user_id"],
        "risks": api.ok("GET", f"/risks/{ids['risk']}")["owner_user_id"],
        "objectives": api.ok("GET", f"/objectives/{ids['objective']}")["owner_user_id"],
        "followups": followup["owner_user_id"],
    }


def test_an_admin_sees_the_work_and_hands_each_kind_to_whom_they_choose(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    api, subs, ids = _with_work(client, superuser, pack)
    work = f"/members/{ids['ana']}/work"
    assert api.ok("GET", work) == dict.fromkeys(NONE, 1)
    assert api.ok("GET", f"/members/{ids['leo']}/work") == NONE
    assert Api(client, api.root.rsplit("/", 1)[1], subs["leo"]).send("GET", work)[0] == 403

    to = {k: ids["leo"] for k in NONE if k != "risks"}  # the risks: to nobody
    url = f"{api.root}/members/{ids['ana']}/departure"
    adm = auth(subs["adm"])
    assert client.post(url, json={"hand_to": to}, headers=adm).status_code == 204
    leo = ids["leo"]
    assert _owners(api, pack, ids) == {
        "measures": leo,
        "tasks": leo,
        "risks": None,
        "objectives": leo,
        "followups": leo,
    }
    assert api.ok("GET", f"/members/{leo}/work") == {**NONE, **dict.fromkeys(to, 1)}
    assert client.get(f"{api.root}/members", headers=auth(subs["ana"])).status_code == 404
    assert api.send("GET", work)[0] == 404
    org = api.root.rsplit("/", 1)[1]
    assert events(superuser, org, "membership.removed") == 1


def test_a_departure_that_is_refused_changes_nothing(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    api, subs, ids = _with_work(client, superuser, pack)
    url = f"/members/{ids['ana']}/departure"
    for heir in (str(uuid.uuid4()), ids["ana"], uid(client, new_sub())):  # nobody of the house
        body = {"hand_to": {"measures": heir}}
        assert api.refused("POST", url, body) == (422, "compliance.owner_not_member")
    org = api.root.rsplit("/", 1)[1]
    owner = ids["owner"]
    last = Api(client, org, subs["adm"]).refused("POST", f"/members/{owner}/departure", {})
    assert last == (403, "identity.forbidden")
    assert api.refused("POST", f"/members/{owner}/departure", {}) == (409, "identity.last_owner")
    assert api.ok("GET", f"/members/{ids['ana']}/work") == dict.fromkeys(NONE, 1)


def test_anyone_leaves_and_their_work_is_left_without_an_owner(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    api, subs, ids = _with_work(client, superuser, pack)
    org = api.root.rsplit("/", 1)[1]
    before = _entry(client, org, subs["owner"], pack)
    ana, leo = (Api(client, org, subs[n]) for n in ("ana", "leo"))
    assert leo.refused("DELETE", f"/members/{ids['ana']}") == (403, "identity.forbidden")
    url = f"{api.root}/members/{ids['ana']}"
    assert client.delete(url, headers=auth(ana.sub)).status_code == 204
    after = _entry(client, org, subs["owner"], pack)
    assert after["unowned_open"] == before["unowned_open"] + 1  # the plan already said so
    assert ids["ana"] not in after["open_by_owner"]
    assert events(superuser, org, "membership.left") == 1
    assert api.refused("DELETE", f"/members/{ids['owner']}") == (409, "identity.last_owner")


def test_an_auditor_leaves_and_removes_nobody(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, ana="member")
    sub = _add(superuser, client, org, "auditor", _future())
    base = f"/api/v1/orgs/{org}/members"
    other = client.delete(f"{base}/{uid(client, subs['ana'])}", headers=auth(sub))
    assert other.status_code == 403
    assert client.delete(f"{base}/{uid(client, sub)}", headers=auth(sub)).status_code == 204
