"""Customers' messages to the team (operator-portal spec, "Messages"; ADR-017 amendment 1), on real
Postgres as atesta_operator, and the notice to whoever asked, sent by the worker."""

import uuid

import pytest
from atesta_api.modules.notifications.api import MemoryMailer
from atesta_api.platform import db
from atesta_worker.jobs import send_service_notices
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError

from . import seed
from .conftest import OPERATOR_PASSWORD, Issuer, MakeStaff, bearer
from .test_billing import customer_events
from .test_notices import mailer as mailer
from .test_notices import team

ASKED = "¿Cómo exporto el dossier?"


def conversation(superuser: Engine, org: seed.Org, author: uuid.UUID) -> uuid.UUID:
    thread = uuid.uuid4()
    seed.run(
        superuser,
        "INSERT INTO support_threads (id, organization_id, page, opened_by)"
        " VALUES (:t, :o, '/app/dossier', :u)",
        t=thread,
        o=org.id,
        u=author,
    )
    seed.run(
        superuser,
        "INSERT INTO support_messages (id, organization_id, thread_id, turn, body, written_by)"
        " VALUES (:i, :o, :t, 'question', :b, :u)",
        i=uuid.uuid4(),
        o=org.id,
        t=thread,
        b=ASKED,
        u=author,
    )
    return thread


@pytest.fixture
def support(staff_pool: Issuer, make_staff: MakeStaff) -> dict[str, str]:
    return bearer(staff_pool.token(make_staff("support")))


def test_the_team_reads_and_answers_and_whoever_asked_is_told(
    client: TestClient, superuser: Engine, support: dict[str, str], mailer: MemoryMailer
) -> None:
    org, emails = team(superuser, "Support", suspended_at=seed.NOW, suspension_reason="other")
    member = seed.run(
        superuser, "SELECT id FROM users WHERE email = :e", e=emails["member"]
    ).scalar_one()
    thread = conversation(superuser, org, member)

    (row,) = [
        r
        for r in client.get("/api/v1/support", headers=support).json()
        if r["organization_id"] == str(org.id)
    ]
    assert (row["organization_name"], row["status"]) == (org.name, "waiting")
    assert row["answer_by"] and "messages" not in row
    detail = client.get(f"/api/v1/support/{thread}", headers=support)
    assert detail.json()["messages"][0]["body"] == ASKED
    assert str(member) not in detail.text and emails["member"] not in detail.text

    answered = client.post(
        f"/api/v1/support/{thread}/answers", json={"body": " Desde su página. "}, headers=support
    )
    assert answered.status_code == 201, answered.text
    assert answered.json()["status"] == "answered"
    assert answered.json()["messages"][-1]["body"] == "Desde su página."
    assert "operator.support_answered" in [e.action for e in customer_events(superuser, org.id)]

    send_service_notices(0)
    send_service_notices(0)
    (sent,) = [m for m in mailer.sent if org.name in m.body]
    assert sent.to == emails["member"]
    assert "Desde su página" not in sent.body and "help=team" in sent.body


def test_an_empty_answer_and_an_unknown_conversation(
    client: TestClient, support: dict[str, str]
) -> None:
    url = f"/api/v1/support/{uuid.uuid4()}"
    assert client.get(url, headers=support).status_code == 404
    assert client.post(f"{url}/answers", json={"body": "x"}, headers=support).status_code == 404
    assert client.post(f"{url}/answers", json={"body": "  "}, headers=support).status_code == 422


def test_the_role_only_adds_answers(superuser: Engine, database: URL) -> None:
    engine = db.make_engine(
        database.set(username="atesta_operator", password=OPERATOR_PASSWORD), sslmode="disable"
    )
    org = seed.org(superuser, "Support role")
    thread = conversation(superuser, org, org.owner)
    params = {"i": uuid.uuid4(), "o": org.id, "t": thread}
    for statement in (
        "INSERT INTO support_messages (id, organization_id, thread_id, turn, body)"
        " VALUES (:i, :o, :t, 'question', 'x')",
        "SELECT written_by FROM support_messages",
        "SELECT opened_by FROM support_threads",
        "UPDATE support_messages SET body = 'x'",
        "DELETE FROM support_messages",
    ):
        with pytest.raises(DBAPIError):
            seed.run(engine, statement, **(params if ":i" in statement else {}))
