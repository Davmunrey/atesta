"""A person deletes their account (account-deletion spec, #778). Real Postgres; the sign-in service
is a fake, and `test_sign_in_accounts.py` checks the call to Cognito."""

import uuid
from types import SimpleNamespace
from typing import cast

import pytest
from atesta_api.modules.identity import accounts
from atesta_api.modules.identity.deps import Caller
from fastapi.testclient import TestClient
from sqlalchemy import URL, Engine, text
from sqlalchemy.orm import Session

from .conftest import auth, new_sub
from .test_erasure_runner import _closed_org, _events, _request, _run, files
from .test_members import org_with, uid

__all__ = ["files"]  # the fixture

URL_ME = "/api/v1/me"


class FakeAccounts:
    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.deleted: list[str] = []

    def delete(self, subject: str) -> None:
        if subject == self.fail:
            raise RuntimeError(f"synthetic {subject}")
        self.deleted.append(subject)


def _email(client: TestClient, sub: str) -> str:
    return str(client.get(URL_ME, headers=auth(sub)).json()["email"])


def _ask(client: TestClient, sub: str, email: str) -> tuple[int, str | None]:
    answer = client.post(f"{URL_ME}/deletion", json={"confirm_email": email}, headers=auth(sub))
    return answer.status_code, answer.json()["detail"]["code"] if answer.content else None


def _user(superuser: Engine, user_id: str) -> tuple[object, ...] | None:
    with superuser.connect() as conn:
        row = conn.execute(
            text(
                "SELECT cognito_sub, email, display_name, deletion_requested_at IS NOT NULL"
                " FROM users WHERE id = :u"
            ),
            {"u": user_id},
        ).one_or_none()
    return None if row is None else tuple(row)


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> FakeAccounts:
    fake = FakeAccounts()
    monkeypatch.setattr("atesta_api.ops.erase.sign_in_accounts_from_env", lambda: fake)
    return fake


def test_a_person_with_no_organization_deletes_their_account(
    client: TestClient,
    superuser: Engine,
    database: URL,
    service: FakeAccounts,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sub = new_sub()
    person, email = uid(client, sub), _email(client, sub)
    assert _ask(client, sub, "someone@else.test") == (422, "identity.account_email_mismatch")
    assert _user(superuser, person) == (sub, email, None, False)
    assert _ask(client, sub, f" {email.upper()} ") == (204, None)

    for method, path, body in (
        ("GET", URL_ME, None),
        ("POST", "/api/v1/orgs", {"name": "Late"}),
        ("POST", f"{URL_ME}/deletion", {"confirm_email": email}),
    ):
        refused = client.request(method, path, json=body, headers=auth(sub))
        assert refused.status_code == 403, path
        assert refused.json()["detail"]["code"] == "identity.account_deleted"

    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    output = capsys.readouterr()
    assert sub in service.deleted
    assert _user(superuser, person) is None
    [event] = [e for e in _events(output.out) if e["event"] == "erasure.accounts"]
    assert person in event["accounts"]  # to repeat it after a restore
    assert event["failed"] == 0 and email not in output.out + output.err

    assert uid(client, sub) != person  # signing up again is a new, empty account


def test_a_member_leaves_their_organizations_first(client: TestClient, superuser: Engine) -> None:
    _, subs = org_with(client, superuser, ana="member")
    for sub in subs.values():
        assert _ask(client, sub, _email(client, sub)) == (409, "identity.account_in_use")


@pytest.mark.parametrize(
    "state",
    [
        "UPDATE memberships SET role = 'auditor', access_expires_at = now() - interval '1 day'"
        " WHERE organization_id = :o AND user_id = :u",
        "UPDATE organizations SET suspended_at = now(), suspension_reason = 'other'"
        " WHERE id = :o AND CAST(:u AS uuid) IS NOT NULL",
        "UPDATE organizations SET paused_at = now() WHERE id = :o AND CAST(:u AS uuid) IS NOT NULL",
    ],
    ids=["access expired", "suspended", "paused"],
)
def test_nothing_keeps_a_person_in_an_organization(
    client: TestClient, superuser: Engine, state: str
) -> None:
    org, subs = org_with(client, superuser, ana="member", ben="member")
    ana, ben = uid(client, subs["ana"]), uid(client, subs["ben"])
    email = _email(client, subs["ana"])
    with superuser.begin() as conn:
        conn.execute(text(state), {"o": org, "u": ana})
    members = f"/api/v1/orgs/{org}/members"
    assert client.delete(f"{members}/{ben}", headers=auth(subs["ana"])).status_code == 403
    left = client.delete(f"{members}/{ana}", headers=auth(subs["ana"]))
    assert left.status_code == 204, left.text
    assert client.delete(f"{members}/{ana}", headers=auth(subs["ana"])).status_code == 404
    assert _ask(client, subs["ana"], email) == (204, None)


def test_the_chat_account_of_a_deleted_person_is_forgotten(
    client: TestClient,
    superuser: Engine,
    database: URL,
    service: FakeAccounts,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, subs = org_with(client, superuser, ana="member", ben="member")
    people = {name: uid(client, subs[name]) for name in ("ana", "ben")}
    email = _email(client, subs["ana"])
    with superuser.begin() as conn:
        for name, person in people.items():
            conn.execute(
                text(
                    "INSERT INTO chat_destinations (id, organization_id, platform, scope, user_id,"
                    " workspace_id, workspace_name, conversation_id, external_user_id,"
                    " external_address, label, kinds, created_by) VALUES (gen_random_uuid(), :o,"
                    " 'teams', 'person', :u, 'tenant', 'Acme', 'conv', :x, :x, :x, '{}', :u)"
                ),
                {"o": org, "u": person, "x": f"chat-{name}"},
            )
    ana = people["ana"]
    left = client.delete(f"/api/v1/orgs/{org}/members/{ana}", headers=auth(subs["ana"]))
    assert left.status_code == 204, left.text
    assert _ask(client, subs["ana"], email) == (204, None)
    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT user_id::text, external_user_id, external_address, conversation_id, label,"
                " removed_at IS NOT NULL FROM chat_destinations WHERE organization_id = :o"
            ),
            {"o": org},
        ).all()
    assert {row[0]: tuple(row[1:]) for row in rows} == {
        ana: ("", None, None, "", True),
        people["ben"]: ("chat-ben", "chat-ben", "conv", "chat-ben", False),
    }


def test_a_person_whom_records_still_name_stays_without_personal_data(
    client: TestClient,
    superuser: Engine,
    database: URL,
    service: FakeAccounts,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    org, subs = org_with(client, superuser, ana="admin")
    ana, email = uid(client, subs["ana"]), _email(client, subs["ana"])
    invited = client.post(
        f"/api/v1/orgs/{org}/invitations",
        json={"email": "new@atesta.test", "role": "member"},
        headers=auth(subs["ana"]),
    )
    assert invited.status_code == 201, invited.text
    left = client.delete(f"/api/v1/orgs/{org}/members/{ana}", headers=auth(subs["ana"]))
    assert left.status_code == 204, left.text
    assert _ask(client, subs["ana"], email) == (204, None)

    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    [event] = [e for e in _events(capsys.readouterr().out) if e["event"] == "erasure.accounts"]
    assert ana in event["accounts"]  # a restore brings their email back too
    emptied = (f"deleted:{ana}", "", None, True)
    assert _user(superuser, ana) == emptied
    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    assert _user(superuser, ana) == emptied and service.deleted.count(subs["ana"]) == 1

    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM invitations WHERE organization_id = :o"), {"o": org})
    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    assert _user(superuser, ana) is None


def test_whoever_joined_an_organization_meanwhile_keeps_the_account(
    client: TestClient,
    superuser: Engine,
    database: URL,
    service: FakeAccounts,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, _ = org_with(client, superuser)
    sub = new_sub()
    person, email = uid(client, sub), _email(client, sub)
    assert _ask(client, sub, email) == (204, None)
    with superuser.begin() as conn:
        conn.execute(
            text("INSERT INTO memberships VALUES (:o, :u, 'member')"), {"o": org, "u": person}
        )
    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    assert _user(superuser, person) == (sub, email, None, False)
    assert sub not in service.deleted and uid(client, sub) == person


def test_a_failure_waits_for_the_next_run_and_holds_back_nobody(
    client: TestClient,
    superuser: Engine,
    database: URL,
    service: FakeAccounts,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stuck, fine = new_sub(), new_sub()
    people = {sub: uid(client, sub) for sub in (stuck, fine)}
    for sub in people:
        assert _ask(client, sub, _email(client, sub)) == (204, None)
    service.fail = stuck
    assert _run(monkeypatch, database, "--pending", "--execute") == 1
    output = capsys.readouterr()
    assert _user(superuser, people[stuck]) is not None and _user(superuser, people[fine]) is None
    assert stuck not in output.out + output.err
    assert _events(output.out)[-1] == {"event": "erasure.run", "status": "failed"}
    service.fail = None
    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    assert _user(superuser, people[stuck]) is None


def test_the_erasure_of_an_organization_deletes_the_accounts_it_leaves_with_none(
    client: TestClient,
    superuser: Engine,
    database: URL,
    service: FakeAccounts,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org = _closed_org(client, superuser, days_ago=31)
    with superuser.connect() as conn:
        row = conn.execute(
            text(
                "SELECT u.id, u.cognito_sub FROM users u JOIN memberships m ON m.user_id = u.id"
                " WHERE m.organization_id = :o"
            ),
            {"o": org},
        ).one()
    _request(superuser, org)
    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    assert row.cognito_sub in service.deleted
    assert _user(superuser, str(row.id)) is None


def test_asking_while_the_erasure_commits_keeps_the_time_the_erasure_set(
    client: TestClient, superuser: Engine
) -> None:
    """The request passed its checks, then waited for the row that the erasure had locked. The
    certificate finds the account by that time (#880)."""
    sub = new_sub()
    person, email = uid(client, sub), _email(client, sub)
    with Session(superuser) as session, session.begin():
        marked = session.scalar(
            text("UPDATE users SET deletion_requested_at = now() WHERE id = :u RETURNING now()"),
            {"u": person},
        )
    with Session(superuser) as session, session.begin():
        caller = cast(Caller, SimpleNamespace(user_id=uuid.UUID(person)))
        accounts.delete_account(accounts.DeletionIn(confirm_email=email), caller, session)
    with superuser.connect() as conn:
        kept = text("SELECT deletion_requested_at FROM users WHERE id = :u")
        assert conn.scalar(kept, {"u": person}) == marked


@pytest.mark.parametrize("prefix", ["microsoft:tid:", "google:"])
def test_a_company_account_has_nothing_in_our_sign_in_service(
    superuser: Engine, prefix: str
) -> None:
    person, fake = uuid.uuid4(), FakeAccounts()
    with superuser.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, cognito_sub, email, email_verified, deletion_requested_at)"
                " VALUES (:i, :s, 'a@b.test', true, now())"
            ),
            {"i": person, "s": f"{prefix}{person}"},
        )
        assert person in accounts.accounts_to_delete(conn)
        end = accounts.finish_account_deletion(conn, person, fake)
        assert end == accounts.AccountEnd.DELETED and fake.deleted == []
        conn.rollback()
