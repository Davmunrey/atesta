"""The auditor's questions about a measure (auditor-questions spec), on real PostgreSQL with RLS:
who may write which turn, who a question waits for, the kept history and the daily email."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.notifications.api import MemoryMailer, handle_event
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with, uid
from .test_notify_events import in_org
from .test_notify_events import mailer as mailer
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base
from .test_requirement_register import pack as pack

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)


class Questions:
    def __init__(self, client: TestClient, org: str, pack: str) -> None:
        self.client, self.pack = client, pack
        self.url = f"/api/v1/orgs/{org}/audit-questions"

    def post(self, sub: str, path: str, body: dict[str, Any] | None, expect: int = 201) -> Any:
        response = self.client.post(self.url + path, json=body, headers=auth(sub))
        assert response.status_code == expect, response.text
        return response.json() if expect == 201 else response.json()["detail"]

    def ask(self, sub: str, body: str = "¿Quién aprobó?", code: str = "m.cat", **kw: Any) -> Any:
        question = {"framework_key": self.pack, "requirement_code": code, "body": body}
        return self.post(sub, "", {**question, **kw.pop("over", {})}, **kw)

    def reply(self, sub: str, question: Any, body: str, **kw: Any) -> Any:
        return self.post(sub, f"/{question['id']}/messages", {"body": body}, **kw)

    def accept(self, sub: str, question: Any, read: int | None = None, **kw: Any) -> Any:
        if read is None:
            read = next(len(q["messages"]) for q in self.list(sub) if q["id"] == question["id"])
        body = {"messages_read": read}
        return self.post(sub, f"/{question['id']}/accept", body, **kw)

    def list(self, sub: str) -> Any:
        response = self.client.get(self.url, headers=auth(sub))
        assert response.status_code == 200, response.text
        return response.json()


def assign(client: TestClient, org: str, pack: str, owner: str, user: str) -> None:
    response = client.post(
        base(org, pack) + "/register/m.cat/assignment",
        json={"owner_user_id": user},
        headers=auth(owner),
    )
    assert response.status_code == 201, response.text


def test_a_question_is_answered_followed_up_and_resolved(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api = Questions(client, org, pack)
    asked = api.ask(auditor, " ¿Quién aprobó la política? ")
    assert (asked["status"], asked["requirement_code"]) == ("waiting_organization", "m.cat")
    assert asked["title_es"]
    answered = api.reply(subs["owner"], asked, "El comité, el 3 de marzo.")
    assert answered["status"] == "waiting_auditor"
    more = api.reply(subs["owner"], asked, "El acta está en la evidencia.")
    assert (
        more["status"] == "waiting_auditor"
    )  # an answer can be completed before the auditor reads
    assert api.reply(auditor, asked, "¿Y el acta?")["status"] == "waiting_organization"
    assert api.accept(auditor, asked)["status"] == "resolved"  # they found it themselves
    assert api.accept(auditor, asked, expect=409)["code"] == "compliance.question_resolved"
    late = api.reply(subs["owner"], asked, "Una cosa más", expect=409)
    assert late["code"] == "compliance.question_resolved"
    again = api.reply(auditor, asked, "Lo reabro.")
    assert again["status"] == "waiting_organization"
    turns = [(m["turn"], m["body"]) for m in again["messages"]]
    assert turns == [
        ("question", "¿Quién aprobó la política?"),
        ("answer", "El comité, el 3 de marzo."),
        ("answer", "El acta está en la evidencia."),
        ("question", "¿Y el acta?"),
        ("accepted", ""),
        ("question", "Lo reabro."),
    ]
    assert again["messages"][0]["written_by"] == uid(client, auditor)
    for verb, times in (("asked", 3), ("answered", 2), ("accepted", 1)):
        assert events(superuser, org, f"audit_question.{verb}") == times
    with superuser.connect() as conn:
        details = conn.execute(
            text(
                "SELECT string_agg(metadata::text, ' ') FROM audit_events"
                " WHERE organization_id = :o AND action LIKE 'audit_question.%'"
            ),
            {"o": org},
        ).scalar_one()
    assert "m.cat" in details
    assert "acta" not in details


def test_who_may_write_each_turn(client: TestClient, superuser: Engine, pack: str) -> None:
    org, subs = org_with(client, superuser, ana="member", leo="member")
    auditor = _add(superuser, client, org, "auditor", _future())
    second = _add(superuser, client, org, "auditor", _future())
    api = Questions(client, org, pack)
    for sub in (subs["owner"], subs["ana"]):  # the organization does not ask itself
        assert api.ask(sub, expect=403)["code"] == "identity.forbidden"
    asked = api.ask(auditor)
    assert api.accept(subs["owner"], asked, 1, expect=403)["code"] == "identity.forbidden"
    assign(client, org, pack, subs["owner"], uid(client, subs["ana"]))
    assert api.reply(subs["leo"], asked, "x", expect=403)["code"] == "compliance.not_owner"
    assert [q["can_reply"] for q in api.list(subs["leo"])] == [False]
    assert [q["can_reply"] for q in api.list(subs["ana"])] == [True]
    assert api.reply(subs["ana"], asked, "Yo la llevo.")["status"] == "waiting_auditor"
    assert api.accept(second, asked)["status"] == "resolved"  # the first may have left


def test_expired_access_and_other_organizations_write_nothing(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    other, others = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    gone = _add(superuser, client, org, "auditor", datetime.now(UTC) - timedelta(minutes=1))
    api = Questions(client, org, pack)
    asked = api.ask(auditor)
    assert api.ask(gone, expect=403)["code"] == "identity.access_expired"
    assert api.reply(gone, asked, "x", expect=403)["code"] == "identity.access_expired"
    elsewhere = Questions(client, other, pack)
    assert elsewhere.list(others["owner"]) == []
    assert (
        elsewhere.reply(others["owner"], asked, "x", expect=404)["code"]
        == "compliance.question_not_found"
    )
    assert api.reply(others["owner"], asked, "x", expect=404)["code"] == "identity.not_found"
    assert len(api.list(subs["owner"])) == 1


def test_a_question_needs_a_real_measure_and_some_text(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, _ = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api = Questions(client, org, pack)
    assert api.ask(auditor, code="nope", expect=404)["code"] == "compliance.requirement_not_found"
    assert api.ask(auditor, over={"framework_key": "nope"}, expect=404)
    api.ask(auditor, "   ", expect=422)
    api.ask(auditor, "x" * 4001, expect=422)
    assert api.list(auditor) == []


def test_the_list_starts_with_what_waits_longest_for_the_organization(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api = Questions(client, org, pack)
    names = {api.ask(auditor, name)["id"]: name for name in ("a", "b", "c", "d", "e")}
    by = {name: {"id": key} for key, name in names.items()}
    api.accept(auditor, by["a"])
    api.reply(subs["owner"], by["b"], "r")
    api.accept(auditor, by["d"])
    assert [names[q["id"]] for q in api.list(subs["owner"])] == ["c", "e", "b", "d", "a"]


def test_an_answer_added_meanwhile_is_not_accepted_unseen(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api = Questions(client, org, pack)
    asked = api.ask(auditor)
    api.reply(subs["owner"], asked, "Cada noche.")
    api.reply(subs["owner"], asked, "Corrijo: cada semana.")
    assert api.accept(auditor, asked, 2, expect=409)["code"] == "compliance.question_changed"
    assert api.accept(auditor, asked, 3)["status"] == "resolved"


def test_a_framework_the_plan_lost_takes_its_questions_with_it(
    client: TestClient, superuser: Engine, pack: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api = Questions(client, org, pack)
    asked = api.ask(auditor)
    with monkeypatch.context() as patch:
        patch.setattr("atesta_api.modules.billing.api.has_framework", lambda *_, **__: False)
        assert api.list(auditor) == []
        assert api.reply(subs["owner"], asked, "x", expect=403)["code"] == "billing.plan_limit"
        assert api.accept(auditor, asked, 1, expect=403)["code"] == "billing.plan_limit"
    assert [q["status"] for q in api.list(auditor)] == ["waiting_organization"]  # kept


def test_two_people_resolving_at_once_leave_one_turn(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, _ = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    api = Questions(client, org, pack)
    asked = api.ask(auditor)
    with ThreadPoolExecutor(4) as pool:
        codes = list(
            pool.map(
                lambda _: (
                    client.post(
                        f"{api.url}/{asked['id']}/accept",
                        json={"messages_read": 1},
                        headers=auth(auditor),
                    ).status_code
                ),
                range(4),
            )
        )
    assert sorted(codes) == [201, 409, 409, 409]


def test_messages_cannot_be_changed_or_deleted(
    client: TestClient, superuser: Engine, pack: str, db_commit: sessionmaker[Session]
) -> None:
    org, _ = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    Questions(client, org, pack).ask(auditor)
    for statement in (
        "UPDATE audit_question_messages SET body = 'x'",
        "DELETE FROM audit_question_messages",
        "UPDATE audit_questions SET requirement_code = 'x'",
        "DELETE FROM audit_questions",
    ):
        with in_org(db_commit, org) as session, pytest.raises(DBAPIError, match="permission"):
            session.execute(text(statement))


def test_admins_get_one_email_a_day_without_the_text(
    client: TestClient,
    superuser: Engine,
    pack: str,
    db_commit: sessionmaker[Session],
    mailer: MemoryMailer,
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    auditor = _add(superuser, client, org, "auditor", _future())
    api = Questions(client, org, pack)
    asked = api.ask(auditor, "Texto reservado")
    api.ask(auditor, "Otra")
    api.reply(subs["owner"], asked, "Respuesta")
    with superuser.connect() as conn:
        jobs = conn.execute(
            text(
                "SELECT args->>'event_id' FROM procrastinate_jobs"
                " WHERE task_name = 'atesta:notify_event' AND args->>'organization_id' = :o"
                " ORDER BY id"
            ),
            {"o": org},
        ).scalars()
        queued = [uuid.UUID(j) for j in jobs]
    assert len(queued) == 2  # one for each question, none for the answer
    for job in queued:
        with in_org(db_commit, org) as session:
            handle_event(session, uuid.UUID(org), job, now=NOW)
            session.commit()
    assert len(mailer.sent) == 1  # the owner: not the contributor, not the auditor
    message = mailer.sent[0]
    assert message.subject == "Atesta: el auditor ha preguntado"
    assert f"/app/audit-questions?org={org}" in message.body
    assert "Texto reservado" not in message.body
