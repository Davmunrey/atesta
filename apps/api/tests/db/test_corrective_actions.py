"""Corrective actions as tasks (requirement-register spec, "Corrective actions"), on real
PostgreSQL with RLS: who may write what, the kept history, Mi trabajo, the due notices and the
dossier."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.billing import api as billing
from atesta_api.modules.compliance.api import due_items
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with
from .test_notify_events import in_org
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base
from .test_requirement_register import pack as pack

DUE = (local_today() + timedelta(days=7)).isoformat()


def uid(client: TestClient, sub: str) -> str:
    return str(client.get("/api/v1/me", headers=auth(sub)).json()["id"])


class Actions:
    """The endpoints of one organization and framework."""

    def __init__(self, client: TestClient, org: str, pack: str) -> None:
        self.client, self.url = client, base(org, pack) + "/corrective-actions"

    def post(self, sub: str, body: dict[str, Any], path: str = "", expect: int = 201) -> Any:
        response = self.client.post(self.url + path, json=body, headers=auth(sub))
        assert response.status_code == expect, response.text
        return response.json() if expect == 201 else response.json()["detail"]

    def list(self, sub: str) -> Any:
        response = self.client.get(self.url, headers=auth(sub))
        assert response.status_code == 200, response.text
        return response.json()


def test_an_action_goes_from_open_to_done_and_keeps_its_history(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    auditor = _add(superuser, client, org, "auditor", _future())
    api, ana = Actions(client, org, pack), uid(client, subs["ana"])
    made = api.post(
        subs["owner"], {"title": " Activar MFA ", "detail": "Todos", "requirement_code": "m.cat"}
    )
    assert (made["title"], made["status"], made["owner_user_id"]) == ("Activar MFA", "open", None)
    one = f"/{made['id']}"
    planned = api.post(subs["owner"], {"owner_user_id": ana, "due_on": DUE}, one + "/plan")
    assert (planned["owner_user_id"], planned["due_on"]) == (ana, DUE)
    done = api.post(subs["ana"], {"outcome": "done", "note": "Activado el lunes"}, one + "/close")
    assert (done["status"], done["due_on"]) == ("done", DUE)
    again = api.post(subs["owner"], {"note": "Falta una cuenta"}, one + "/reopen")
    assert [h["status"] for h in again["history"]] == ["open", "done", "open", "open"]
    assert again["history"][0]["note"] == "Falta una cuenta"
    assert again["history"][1]["recorded_by"] == ana
    # An auditor reads them and writes nothing.
    assert [a["id"] for a in api.list(auditor)] == [made["id"]]
    api.post(auditor, {"title": "x"}, expect=403)
    for verb in ("created", "planned", "closed", "reopened"):
        assert events(superuser, org, f"corrective_action.{verb}") == 1
    with superuser.connect() as conn:
        details = conn.execute(
            text(
                "SELECT string_agg(metadata::text, ' ') FROM audit_events"
                " WHERE organization_id = :o AND action LIKE 'corrective_action.%'"
            ),
            {"o": org},
        ).scalar_one()
    assert "MFA" not in details and "cuenta" not in details  # no free text (rule 2)


def test_a_contributor_closes_only_their_own_action_and_only_as_done(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member", leo="member")
    api, ana = Actions(client, org, pack), uid(client, subs["ana"])
    api.post(subs["ana"], {"title": "x"}, expect=403)
    action = api.post(subs["owner"], {"title": "Cifrar portátiles", "owner_user_id": ana})
    one = f"/{action['id']}"
    done = {"outcome": "done", "note": "Hecho"}
    assert api.post(subs["leo"], done, one + "/close", 403)["code"] == (
        "compliance.action_not_yours"
    )
    dropped = {"outcome": "dropped", "note": "No hace falta"}
    api.post(subs["ana"], dropped, one + "/close", 403)
    api.post(subs["ana"], {"owner_user_id": None}, one + "/plan", 403)
    assert api.post(subs["owner"], dropped, one + "/close")["status"] == "dropped"
    api.post(subs["ana"], {"note": "Sí hace falta"}, one + "/reopen", 403)


def test_what_is_refused(client: TestClient, superuser: Engine, pack: str) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    api = Actions(client, org, pack)
    stranger = {"title": "x", "owner_user_id": str(uuid.uuid4())}
    assert api.post(owner, stranger, expect=422)["code"] == "compliance.owner_not_member"
    unknown = {"title": "x", "requirement_code": "nope"}
    assert api.post(owner, unknown, expect=404)["code"] == "compliance.requirement_not_found"
    api.post(owner, {"title": "  "}, expect=422)
    one = f"/{api.post(owner, {'title': 'Copias'})['id']}"
    api.post(owner, {"outcome": "done", "note": " "}, one + "/close", 422)  # says what was done
    assert api.post(owner, {"note": "x"}, one + "/reopen", 409)["code"] == "compliance.action_open"
    api.post(owner, {"outcome": "done", "note": "ok"}, one + "/close")
    for path, body in (("/plan", {}), ("/close", {"outcome": "done", "note": "ok"})):
        assert api.post(owner, body, one + path, 409)["code"] == "compliance.action_closed"
    missing = api.post(owner, {}, f"/{uuid.uuid4()}/plan", 404)
    assert missing["code"] == "compliance.action_not_found"


def test_another_organization_never_sees_or_changes_it(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    other, theirs = org_with(client, superuser)
    action = Actions(client, org, pack).post(subs["owner"], {"title": "Copias"})
    api = Actions(client, other, pack)
    assert api.list(theirs["owner"]) == []
    api.post(theirs["owner"], {"outcome": "done", "note": "x"}, f"/{action['id']}/close", 404)


def test_open_ones_come_first_by_date_and_reach_my_work_the_notices_and_the_dossier(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    api, ana = Actions(client, org, pack), uid(client, subs["ana"])
    api.post(subs["owner"], {"title": "Sin fecha", "owner_user_id": ana})
    closed = api.post(subs["owner"], {"title": "Cerrada", "owner_user_id": ana, "due_on": DUE})
    api.post(subs["owner"], {"outcome": "done", "note": "ok"}, f"/{closed['id']}/close")
    api.post(subs["owner"], {"title": "Pronto", "owner_user_id": ana, "due_on": DUE})
    assert [a["title"] for a in api.list(subs["ana"])] == ["Pronto", "Sin fecha", "Cerrada"]

    mine = f"/api/v1/orgs/{org}/my-work/corrective-actions"
    work = client.get(mine, headers=auth(subs["ana"])).json()
    assert [(w["title"], w["due_on"]) for w in work] == [("Pronto", DUE), ("Sin fecha", None)]
    assert client.get(mine, headers=auth(subs["owner"])).json() == []

    week = frozenset({local_today() + timedelta(days=7)})
    with in_org(db_commit, org) as session:
        items = due_items(session, uuid.UUID(org), week)
    assert [(i.kind, i.title_es, str(i.owner_user_id)) for i in items] == [
        ("corrective_action", "Pronto", ana)
    ]
    dossier = client.get(base(org, pack) + "/dossier", headers=auth(subs["owner"]))
    assert dossier.status_code == 200, dossier.text
    listed = dossier.json()["summary"]["corrective_actions"]
    assert [(a["title"], a["status"]) for a in listed][-1] == ("Cerrada", "done")


@pytest.mark.parametrize("table", ["corrective_actions", "corrective_action_updates"])
@pytest.mark.parametrize(
    "verb", ["UPDATE {} SET organization_id = organization_id", "DELETE FROM {}"]
)
def test_nothing_is_edited_or_deleted(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], table: str, verb: str
) -> None:
    org, _ = org_with(client, superuser)
    with in_org(db_commit, org) as session, pytest.raises(DBAPIError, match="permission denied"):
        session.execute(text(verb.format(table)))


def test_an_auditor_cannot_be_the_owner(client: TestClient, superuser: Engine, pack: str) -> None:
    org, subs = org_with(client, superuser)
    auditor = uid(client, _add(superuser, client, org, "auditor", _future()))
    refused = Actions(client, org, pack).post(
        subs["owner"], {"title": "x", "owner_user_id": auditor}, expect=422
    )
    assert refused["code"] == "compliance.owner_not_member"


def test_two_people_closing_at_once_leave_one_outcome(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    api = Actions(client, org, pack)
    url = f"{api.url}/{api.post(subs['owner'], {'title': 'Copias'})['id']}/close"

    def close(outcome: str) -> int:
        body = {"outcome": outcome, "note": "x"}
        return client.post(url, json=body, headers=auth(subs["owner"])).status_code

    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(close, ["done", "dropped"] * 3))
    assert sorted(codes) == [201, 409, 409, 409, 409, 409]
    [action] = api.list(subs["owner"])
    assert len(action["history"]) == 2


def test_nobody_is_reminded_of_an_action_in_a_framework_the_plan_no_longer_grants(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    pack: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, subs = org_with(client, superuser)
    owner = uid(client, subs["owner"])
    Actions(client, org, pack).post(
        subs["owner"], {"title": "Copias", "owner_user_id": owner, "due_on": DUE}
    )
    mine = f"/api/v1/orgs/{org}/my-work/corrective-actions"
    due = frozenset({datetime.fromisoformat(DUE).date()})

    def seen() -> tuple[int, int]:
        with in_org(db_commit, org) as session:
            items = due_items(session, uuid.UUID(org), due)
        return len(client.get(mine, headers=auth(subs["owner"])).json()), len(items)

    assert seen() == (1, 1)
    grants = billing.parse_grants(
        {"plans": {"under_20": {}, "from_20_to_49": {}, "from_50": {}}}, frozenset({pack})
    )
    monkeypatch.setattr(billing, "_grants", lambda: grants)
    assert seen() == (0, 0)
