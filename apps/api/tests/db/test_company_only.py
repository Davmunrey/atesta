"""An organization that lets in only who signs in with Microsoft or Google (company-sign-in spec,
issue 846). Real Postgres with RLS; the stand-in signs in only where the way in matters."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from atesta_api.modules.notifications.api import MemoryMailer, handle_event
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from .conftest import FakeProvider, auth, new_sub
from .test_api_keys_v2 import READ, bearer, make_key
from .test_company_session import WRITE, address, idp, sign_in
from .test_leaving import _address, _close, _events_to_email, _tell
from .test_members import events, held, org_with, uid
from .test_notify_events import event, in_org, mailer
from .test_rbac import _add
from .test_route_sweep import ORG_ROUTES, _call, _url

__all__ = ["idp", "mailer"]  # the fixtures

SHUT_OUT = (403, "identity.company_sign_in_required")


def _company_owner(client: TestClient, superuser: Engine, org: str) -> str:
    sub = f"microsoft:{uuid.uuid4()}:{uuid.uuid4()}"
    with superuser.begin() as conn:
        conn.execute(
            text("INSERT INTO memberships VALUES (:o, :u, 'owner')"),
            {"o": org, "u": uid(client, sub)},
        )
    return sub


def _set(client: TestClient, org: str, sub: str, only: bool) -> tuple[int, str | None]:
    answer = client.put(
        f"/api/v1/orgs/{org}/company-sign-in",
        json={"company_sign_in_only": only},
        headers=auth(sub),
    )
    detail = answer.json().get("detail")
    return answer.status_code, detail["code"] if detail else None


def _members(client: TestClient, org: str, sub: str) -> int:
    return client.get(f"/api/v1/orgs/{org}/members", headers=auth(sub)).status_code


def test_only_an_owner_who_uses_a_company_account_can_require_it(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, adm="admin")
    boss = _company_owner(client, superuser, org)
    assert _set(client, org, subs["adm"], True) == (403, "identity.forbidden")
    assert _set(client, org, subs["owner"], True) == (409, "identity.company_sign_in_first")
    assert _members(client, org, subs["owner"]) == 200
    assert _set(client, org, boss, True) == (200, None)
    assert _set(client, org, boss, True) == (200, None)  # twice changes nothing
    assert _members(client, org, boss) == 200
    assert _set(client, org, boss, False) == (200, None)
    assert _members(client, org, subs["owner"]) == 200
    for action in ("required", "optional"):
        assert events(superuser, org, f"organization.company_sign_in_{action}") == 1


def test_no_route_lets_in_an_account_with_email_and_password(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, adm="admin", mem="member")
    auditor = _add(superuser, client, org, "auditor", datetime.now(UTC) + timedelta(days=30))
    assert _set(client, org, _company_owner(client, superuser, org), True) == (200, None)
    wrong = {
        (method, path): answer
        for method, path in ORG_ROUTES
        if (answer := _call(client, method, _url(path, org), auth(subs["owner"]))) != SHUT_OUT
    }
    assert wrong == {}
    for sub in (subs["adm"], subs["mem"], auditor):
        assert _members(client, org, sub) == 403
    outsider = f"/api/v1/orgs/{org}/members"  # who does not belong learns nothing
    assert _call(client, "GET", outsider, auth(new_sub())) == (404, "identity.not_found")


@pytest.mark.parametrize(
    "state",
    [
        "UPDATE organizations SET paused_at = now() WHERE id = :o",
        "UPDATE organizations SET created_at = now() - interval '20 days',"
        " trial_ends_at = now() - interval '6 days' WHERE id = :o",
    ],
    ids=["paused", "trial ended"],
)
def test_an_owner_decides_it_while_the_organization_is_read_only(
    client: TestClient, superuser: Engine, state: str
) -> None:
    org, _ = org_with(client, superuser)
    boss = _company_owner(client, superuser, org)
    with superuser.begin() as conn:
        conn.execute(text(state), {"o": org})
    assert _set(client, org, boss, True) == (200, None)
    assert _set(client, org, boss, False) == (200, None)


def test_it_does_not_wait_for_who_is_writing_an_audit_event(
    client: TestClient, superuser: Engine, database: URL
) -> None:
    """A departure writes events first and locks the owners after: waiting here would deadlock."""
    org, subs = org_with(client, superuser)
    boss = _company_owner(client, superuser, org)
    locks = "SELECT 1 FROM organizations WHERE id = :u FOR KEY SHARE"
    engine, tx = held(database, org, locks, org)
    try:
        assert _set(client, org, boss, True) == (200, None)
    finally:
        tx.rollback()
        tx.close()
        engine.dispose()


def test_me_says_it_and_other_organizations_stay_open(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    own = client.post("/api/v1/orgs", json={"name": "Mine"}, headers=auth(subs["owner"]))
    assert _set(client, org, _company_owner(client, superuser, org), True) == (200, None)
    me = client.get("/api/v1/me", headers=auth(subs["owner"])).json()
    said = {m["organization_id"]: m["company_sign_in_only"] for m in me["memberships"]}
    assert said == {org: True, own.json()["id"]: False}
    assert _members(client, own.json()["id"], subs["owner"]) == 200


def test_who_is_left_out_can_still_leave_and_nobody_else(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member", ben="member")
    assert _set(client, org, _company_owner(client, superuser, org), True) == (200, None)
    ana, ben = uid(client, subs["ana"]), uid(client, subs["ben"])
    members = f"/api/v1/orgs/{org}/members"
    assert _call(client, "DELETE", f"{members}/{ben}", auth(subs["ana"])) == SHUT_OUT
    assert client.delete(f"{members}/{ana}", headers=auth(subs["ana"])).status_code == 204


def test_an_owner_who_cannot_enter_does_not_count_as_the_last_one(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    boss = _company_owner(client, superuser, org)
    members = f"/api/v1/orgs/{org}/members"
    assert _set(client, org, boss, True) == (200, None)
    me = f"{members}/{uid(client, boss)}"
    demoted = client.patch(me, json={"role": "member"}, headers=auth(boss))
    assert (demoted.status_code, demoted.json()["detail"]["code"]) == (409, "identity.last_owner")
    left = client.delete(me, headers=auth(boss))
    assert (left.status_code, left.json()["detail"]["code"]) == (409, "identity.last_owner")
    other = f"{members}/{uid(client, subs['owner'])}"
    assert client.delete(other, headers=auth(boss)).status_code == 204


def test_the_keys_of_who_is_left_out_stop_and_come_back(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    boss = _company_owner(client, superuser, org)
    keys = {who: make_key(client, org, who, READ)["token"] for who in (subs["owner"], boss)}

    def works(sub: str) -> int:
        return client.get("/api/v1/key", headers=bearer(keys[sub])).status_code

    assert [works(s) for s in keys] == [200, 200]
    assert _set(client, org, boss, True) == (200, None)
    assert [works(s) for s in keys] == [401, 200]
    listed = client.get(f"/api/v1/orgs/{org}/api-tokens", headers=auth(boss)).json()
    assert sorted(t["stopped"] for t in listed) == [False, True]
    assert _set(client, org, boss, False) == (200, None)
    assert [works(s) for s in keys] == [200, 200]


@pytest.mark.parametrize("via", ["microsoft", "google"])
def test_an_invitation_is_for_a_company_account_only(
    client: TestClient, superuser: Engine, idp: TestClient, provider: FakeProvider, via: str
) -> None:
    org, _ = org_with(client, superuser)
    boss, invited = _company_owner(client, superuser, org), address()
    made = client.post(
        f"/api/v1/orgs/{org}/invitations",
        json={"email": invited, "role": "member"},
        headers=auth(boss),
    ).json()
    token = made["accept_link"].split("#")[-1].removeprefix("token=")
    by_email = new_sub()
    provider.emails[by_email] = invited
    mine = "/api/v1/me/invitations"
    link = client.post("/api/v1/invitations/link", json={"token": token}).json()
    assert link["company_sign_in_only"] is False
    assert len(client.get(mine, headers=auth(by_email)).json()) == 1
    assert _set(client, org, boss, True) == (200, None)
    link = client.post("/api/v1/invitations/link", json={"token": token}).json()
    assert link["company_sign_in_only"] is True
    assert client.get(mine, headers=auth(by_email)).json() == []
    for step in ("preview", "accept"):
        answer = client.post(
            f"/api/v1/invitations/{step}", json={"token": token}, headers=auth(by_email)
        )
        assert (answer.status_code, answer.json()["detail"]["code"]) == SHUT_OUT, step
    sign_in(client, idp, via, invited)
    done = client.post("/api/v1/invitations/accept", json={"token": token}, headers=WRITE)
    assert done.status_code == 200, done.text
    assert client.get(f"/api/v1/orgs/{org}/members").status_code == 200


def test_who_is_left_out_gets_no_notice_but_the_services_own(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser, adm="admin")
    boss = _company_owner(client, superuser, org)
    assert _set(client, org, boss, True) == (200, None)
    with in_org(db_commit, org) as session:  # critical: nobody can turn it off
        revoked = event(session, org, "connection.revoked")
        handle_event(session, uuid.UUID(org), revoked, now=datetime.now(UTC))
        session.commit()
    company = _address(superuser, client, boss)
    assert [m.to for m in mailer.sent] == [company]
    mailer.sent.clear()
    _close(client, org, boss)
    [started] = _events_to_email(superuser, org)
    assert _tell(db_commit, org, started)
    assert {m.to for m in mailer.sent} == {company, _address(superuser, client, subs["owner"])}
