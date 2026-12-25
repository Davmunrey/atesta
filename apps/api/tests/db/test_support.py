"""Conversations with the Grulla team (customer-experience spec, #718), on real PostgreSQL."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.notifications import support
from atesta_api.modules.notifications.api import (
    SUPPORT_ADDRESS,
    MemoryMailer,
    email_support_team,
)
from atesta_api.modules.notifications.support import SUPPORT_TASK, answer_by
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import org_with
from .test_notify_events import in_org
from .test_notify_events import mailer as mailer
from .test_rbac import _add

SECRET = "No veo el botón de exportar <b>x</b>"


def ask(client: TestClient, org: str, sub: str, body: str = SECRET, **extra: Any) -> Any:
    return client.post(
        f"/api/v1/orgs/{org}/support", json={"body": body, **extra}, headers=auth(sub)
    )


def threads(client: TestClient, org: str, sub: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/orgs/{org}/support", headers=auth(sub))
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["threads"]
    return found


def turn(client: TestClient, org: str, sub: str, thread: str, body: str | None = None) -> Any:
    place = "solution" if body is None else "messages"
    url = f"/api/v1/orgs/{org}/support/{thread}/{place}"
    return client.post(url, json=None if body is None else {"body": body}, headers=auth(sub))


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("2026-12-21T09:00:00+01:00", date(2026, 12, 22)),  # Monday
        ("2026-12-18T23:50:00+01:00", date(2026, 12, 21)),  # Friday night
        ("2026-12-19T10:00:00+01:00", date(2026, 12, 21)),  # Saturday
        ("2026-12-20T23:30:00+00:00", date(2026, 12, 22)),  # already Monday in Spain
    ],
)
def test_the_promise_is_the_next_weekday_in_spain(written: str, expected: date) -> None:
    assert answer_by(datetime.fromisoformat(written)) == expected


def test_who_reads_a_conversation(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, admin="admin", member="member")
    subs["auditor"] = _add(
        superuser, client, org, "auditor", datetime.now(UTC) + timedelta(days=30)
    )
    opened = ask(client, org, subs["member"], page="/app/framework", error_code="network.offline")
    assert opened.status_code == 201, opened.text
    thread = opened.json()
    assert (thread["status"], thread["page"]) == ("waiting", "/app/framework")
    assert thread["answer_by"]
    for reader in ("owner", "admin", "member"):
        assert [t["id"] for t in threads(client, org, subs[reader])] == [thread["id"]]
    assert threads(client, org, subs["auditor"]) == []
    refused = turn(client, org, subs["auditor"], thread["id"], "hola")
    assert refused.json()["detail"]["code"] == "notifications.support_not_found"
    assert ask(client, org, subs["auditor"]).status_code == 201  # an auditor may write too
    other = _add(superuser, client, org, "member", None)
    assert threads(client, org, other) == []


def test_solved_and_open_again(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    thread = ask(client, org, subs["owner"]).json()["id"]
    for _ in range(2):  # a double click solves it once
        solved = turn(client, org, subs["owner"], thread).json()
        assert (solved["status"], solved["answer_by"], len(solved["messages"])) == (
            "solved",
            None,
            2,
        )
    again = turn(client, org, subs["owner"], thread, " Sigue igual ").json()
    assert (again["status"], again["messages"][-1]["body"]) == ("waiting", "Sigue igual")


@pytest.mark.parametrize(
    "bad",
    [
        {"body": "   "},
        {"body": "x" * 4001},
        {"body": "x", "page": "/app/framework?org=1"},
        {"body": "x", "page": "https://example.com"},
        {"body": "x", "error_code": "lo que sea"},
    ],
)
def test_only_the_path_and_a_code_travel(
    client: TestClient, superuser: Engine, bad: dict[str, str]
) -> None:
    org, subs = org_with(client, superuser)
    response = client.post(f"/api/v1/orgs/{org}/support", json=bad, headers=auth(subs["owner"]))
    assert response.status_code == 422


def test_a_daily_limit(
    client: TestClient, superuser: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(support, "DAILY", 1)
    org, subs = org_with(client, superuser)
    assert ask(client, org, subs["owner"]).status_code == 201
    refused = ask(client, org, subs["owner"])
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        429,
        "notifications.support_limit",
    )


def test_it_works_when_the_trial_ended_and_for_a_suspended_owner(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, member="member")
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE organizations SET created_at = now() - interval '30 days',"
                " trial_ends_at = now() - interval '1 day' WHERE id = :o"
            ),
            {"o": org},
        )
    thread = ask(client, org, subs["member"]).json()["id"]
    assert turn(client, org, subs["member"], thread, "¿Y ahora?").status_code == 201
    assert turn(client, org, subs["member"], thread).status_code == 200
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE organizations SET suspended_at = now(), suspension_reason = 'other'"
                " WHERE id = :o"
            ),
            {"o": org},
        )
    assert threads(client, org, subs["owner"])
    assert turn(client, org, subs["owner"], thread, "¿Por qué?").status_code == 201
    refused = ask(client, org, subs["member"])
    assert refused.json()["detail"]["code"] == "identity.organization_suspended"


def test_the_team_hears_without_name_or_text(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser)
    asked = ask(client, org, subs["owner"]).json()
    message = uuid.UUID(asked["messages"][0]["id"])
    with superuser.connect() as conn:
        events = conn.execute(
            text(
                "SELECT action, metadata::text FROM audit_events"
                " WHERE organization_id = :o AND action LIKE 'support.%'"
            ),
            {"o": org},
        ).all()
        jobs = conn.scalar(
            text(
                "SELECT count(*) FROM procrastinate_jobs WHERE task_name = :t"
                " AND args->>'message_id' = :m"
            ),
            {"t": SUPPORT_TASK, "m": str(message)},
        )
    assert ([e.action for e in events], jobs) == (["support.asked"], 1)
    assert SECRET not in events[0].metadata
    with in_org(db_commit, org) as session:
        assert email_support_team(session, uuid.UUID(org), message)
    (sent,) = mailer.sent
    assert sent.to == SUPPORT_ADDRESS
    assert SECRET not in sent.body and org not in sent.body
    turn(client, org, subs["owner"], asked["id"])
    with in_org(db_commit, org) as session:
        assert not email_support_team(session, uuid.UUID(org), message)  # nobody waits any more


def test_the_app_cannot_write_an_answer(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    thread = ask(client, org, subs["owner"]).json()["id"]
    with pytest.raises(DBAPIError, match="row-level security"), in_org(db_commit, org) as session:
        session.execute(
            text(
                "INSERT INTO support_messages (id, organization_id, thread_id, turn, body)"
                " VALUES (gen_random_uuid(), :o, :t, 'answer', 'x')"
            ),
            {"o": org, "t": thread},
        )
