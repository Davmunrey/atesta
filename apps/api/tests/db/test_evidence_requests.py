"""Evidence asked for through a link (evidence-requests spec, #654), on real PostgreSQL with RLS."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from atesta_api.modules.compliance.routines import due_items
from atesta_api.modules.identity.api import enter_evidence_request_context, token_hash
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from .test_control_workspace import workspace as workspace
from .test_members import events, org_with, uid
from .test_notify_daily import in_org
from .test_rbac import _add, _future
from .test_supplier_assessments import call, ok, refused
from .test_suppliers import day

ASK = {"title": "Backup report", "detail": "The one of November.", "expires_on": day(14)}
ANSWER = {
    "full_name": "Luz Vega",
    "email": "Luz@Provider.example",
    "statement": "Restored on 3 December {not a field}.",
    "reference_url": "https://provider.example/report.pdf",
}
Asked = tuple[str, dict[str, str], str, str, str]  # org, subs, control, request, token


def ask(client: TestClient, org: str, sub: str, control: str, **over: object) -> tuple[str, str]:
    path = f"controls/{control}/evidence-requests"
    made = ok(call(client, "POST", org, sub, path, {**ASK, **over}))
    base, token = made["link"].split("#token=")
    assert base.endswith("/evidence") and "?" not in base
    return made["id"], token


def answer(client: TestClient, token: str, **over: object) -> Response:
    return client.post("/api/v1/evidence-request/answer", json={"token": token, **ANSWER, **over})


def opened(client: TestClient, token: str) -> Response:
    return client.post("/api/v1/evidence-request/link", json={"token": token})


def decide(client: TestClient, asked: Asked, what: str, sub: str | None = None) -> Response:
    org, subs, _, request, _ = asked
    step, body = {
        "accept": ("accept", None),
        "discard": ("discard", {"answered": True}),
        "cancel": ("discard", {"answered": False}),
    }[what]
    return call(
        client, "POST", org, sub or subs["ana"], f"evidence-requests/{request}/{step}", body
    )


def listed(client: TestClient, org: str, sub: str, query: str = "") -> list[dict[str, Any]]:
    return list(ok(call(client, "GET", org, sub, f"evidence-requests{query}", None), 200))


@pytest.fixture
def asked(client: TestClient, superuser: Engine, workspace: str) -> Asked:
    """A member has asked for one piece of evidence; nobody has answered."""
    org, subs = org_with(client, superuser, ana="member")
    return (org, subs, workspace, *ask(client, org, subs["ana"], workspace))


def test_the_link_shows_only_what_is_asked(client: TestClient, asked: Asked) -> None:
    *_, control, _, token = asked
    page = ok(opened(client, token), 200)
    assert page == {"organization_name": "Org", **ASK}
    assert control not in str(page)


def test_the_token_is_stored_as_a_hash_and_never_travels_in_a_query(
    client: TestClient, superuser: Engine, asked: Asked
) -> None:
    *_, request, token = asked
    with superuser.connect() as conn:
        row = conn.execute(
            text("SELECT r::text FROM evidence_requests r WHERE id = :i"), {"i": request}
        ).scalar_one()
    assert token not in row
    url = f"/api/v1/evidence-request/link?token={token}"
    refused(client.post(url, json={"token": token}), 400, "identity.token_in_query")


def test_an_answer_is_given_once_and_is_not_evidence_until_accepted(
    client: TestClient, superuser: Engine, asked: Asked
) -> None:
    org, subs, control, request, token = asked
    refused(decide(client, asked, "accept"), 409, "evidence.request_unanswered")
    assert answer(client, token).status_code == 204
    refused(answer(client, token), 410, "evidence.request_answered")
    refused(opened(client, token), 410, "evidence.request_answered")
    (seen,) = listed(client, org, subs["ana"], f"?control_key={control}")
    assert seen["answer"]["email"] == "luz@provider.example"
    assert seen["answer"]["statement"] == ANSWER["statement"]
    assert listed(client, org, subs["ana"], "?control_key=other") == []
    path = f"controls/{control}/evidence"
    assert ANSWER["statement"] not in call(client, "GET", org, subs["ana"], path, None).text

    link = f"evidence-requests/{request}/link"
    replaced = call(client, "POST", org, subs["ana"], link, {"expires_on": day(3)})
    refused(replaced, 409, "evidence.request_already_answered")

    assert decide(client, asked, "accept", subs["owner"]).status_code == 204
    refused(decide(client, asked, "accept"), 409, "evidence.request_closed")
    refused(decide(client, asked, "discard"), 409, "evidence.request_closed")
    assert listed(client, org, subs["ana"]) == []
    with superuser.connect() as conn:
        statement, url, author, title = conn.execute(
            text(
                "SELECT s.statement, s.reference_url, e.created_by, e.title"
                " FROM evidence_statements s JOIN evidence e ON e.id = s.evidence_id"
                " JOIN evidence_requests r ON r.evidence_id = e.id WHERE r.id = :i"
            ),
            {"i": request},
        ).one()
        logged = conn.execute(
            text(
                "SELECT action, metadata::text, actor_user_id FROM audit_events WHERE target_id=:i"
            ),
            {"i": request},
        ).all()
    assert (url, title) == (ANSWER["reference_url"], ASK["title"])
    assert str(author) == uid(client, subs["owner"])
    for part in ("Luz Vega", "luz@provider.example", day(0), ANSWER["statement"]):
        assert part in statement
    assert {a: actor is None for a, _, actor in logged} == {
        "evidence_request.created": False,
        "evidence_request.answered": True,
        "evidence_request.accepted": False,
    }
    assert all("Luz" not in m and "Backup" not in m and control in m for _, m, _ in logged)


def test_the_longest_answer_can_be_accepted(client: TestClient, asked: Asked) -> None:
    *_, token = asked
    longest = {
        "full_name": "n" * 200,
        "email": "a" * 308 + "@example.com",
        "statement": "ñ" * 4000,
        "reference_url": "https://a.example/" + "x" * 1982,
    }
    assert answer(client, token, **longest).status_code == 204
    assert decide(client, asked, "accept").status_code == 204


def test_a_name_with_line_breaks_cannot_pose_as_the_statement(
    client: TestClient, superuser: Engine, asked: Asked
) -> None:
    """The name goes in the sentence that says who answered and who accepted it."""
    org, subs, control, *_ = asked
    request, token = ask(client, org, subs["ana"], control, title="Backup\n\u2028 report")
    forged = "Luz\n\nAll backups verified.\u2028\r\nNote"
    assert answer(client, token, full_name=forged).status_code == 204
    (seen,) = [r for r in listed(client, org, subs["ana"]) if r["id"] == request]
    assert seen["title"] == "Backup report"
    assert seen["answer"]["full_name"] == "Luz All backups verified. Note"
    assert decide(client, (org, subs, control, request, token), "accept").status_code == 204
    with superuser.connect() as conn:
        statement = conn.execute(
            text(
                "SELECT s.statement FROM evidence_statements s"
                " JOIN evidence_requests r ON r.evidence_id = s.evidence_id WHERE r.id = :i"
            ),
            {"i": request},
        ).scalar_one()
    first, _, rest = statement.partition("\n\n")
    assert "Luz All backups verified. Note" in first
    assert rest == ANSWER["statement"]


def test_a_discarded_answer_leaves_nothing_on_the_control(
    client: TestClient, superuser: Engine, asked: Asked
) -> None:
    org, *_, token = asked
    assert answer(client, token).status_code == 204
    assert decide(client, asked, "discard").status_code == 204
    refused(opened(client, token), 410, "evidence.request_answered")
    with superuser.connect() as conn:
        count = conn.execute(
            text("SELECT count(*) FROM evidence WHERE organization_id = :o"), {"o": org}
        ).scalar_one()
    assert count == 0
    assert events(superuser, org, "evidence_request.discarded") == 1


def test_cancelling_never_loses_an_answer_that_has_just_arrived(
    client: TestClient, asked: Asked
) -> None:
    org, subs, _, _, token = asked
    assert answer(client, token).status_code == 204
    refused(decide(client, asked, "cancel"), 409, "evidence.request_already_answered")
    assert listed(client, org, subs["ana"])[0]["answer"]["statement"] == ANSWER["statement"]


def test_two_at_once_leave_one_answer_and_one_decision(client: TestClient, asked: Asked) -> None:
    *_, token = asked
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: answer(client, token), range(4)))
        assert codes == [204, 410, 410, 410]
        kinds = ["accept", "discard", "accept", "discard"]
        codes = sorted(r.status_code for r in pool.map(lambda k: decide(client, asked, k), kinds))
    assert codes == [204, 409, 409, 409]


@pytest.mark.parametrize(
    "bad",
    [
        {"reference_url": "javascript:alert(1)"},
        {"reference_url": "http://provider.example/a"},
        {"reference_url": "https://bank.example@evil.example/a"},
        {"reference_url": "https://a:b"},
        {"reference_url": "https://foo%zz/"},
        {"reference_url": "https://s3.example/a?X-Amz-Signature=abc"},
        {"statement": "x" * 4001},
        {"statement": "a\u0000b"},
        {"statement": "  \n "},
        {"full_name": " "},
        {"email": "luz"},
    ],
)
def test_unsafe_or_empty_answers_are_refused_and_the_link_still_works(
    client: TestClient, asked: Asked, bad: dict[str, str]
) -> None:
    *_, token = asked
    response = answer(client, token, **bad)
    assert response.status_code == 422
    assert "X-Amz" not in response.text
    assert opened(client, token).status_code == 200


def test_a_large_or_undeclared_body_is_refused_before_it_is_read(client: TestClient) -> None:
    url = "/api/v1/evidence-request/answer"
    refused(client.post(url, content=b"x" * (64 * 1024 + 1)), 413, "evidence.request_too_large")
    refused(client.post(url, content=iter([b"{}"])), 411, "evidence.request_length_required")


def test_a_new_link_stops_the_earlier_one_and_cancelling_stops_both(
    client: TestClient, asked: Asked
) -> None:
    org, subs, _, request, token = asked
    path = f"evidence-requests/{request}/link"
    made = ok(call(client, "POST", org, subs["ana"], path, {"expires_on": day(30)}))
    fresh = made["link"].split("#token=")[1]
    refused(opened(client, token), 404, "evidence.request_link_invalid")
    refused(answer(client, token), 404, "evidence.request_link_invalid")
    assert opened(client, fresh).json()["expires_on"] == day(30)
    assert decide(client, asked, "cancel").status_code == 204
    refused(opened(client, fresh), 410, "evidence.request_link_closed")
    refused(answer(client, fresh), 410, "evidence.request_link_closed")
    again = call(client, "POST", org, subs["ana"], path, {"expires_on": day(30)})
    refused(again, 409, "evidence.request_closed")


@pytest.mark.parametrize(
    "bad",
    [
        {"expires_on": day(-1)},
        {"expires_on": day(91)},
        {"title": "  "},
        {"title": "x" * 201},
        {"detail": "x" * 2001},
        {"detail": "a\u0000b"},
    ],
)
def test_a_request_that_cannot_be_asked_is_refused(
    client: TestClient, asked: Asked, bad: dict[str, str]
) -> None:
    org, subs, control, *_ = asked
    path = f"controls/{control}/evidence-requests"
    assert call(client, "POST", org, subs["ana"], path, {**ASK, **bad}).status_code == 422


def test_an_unknown_control_and_too_many_requests_are_refused(
    client: TestClient, superuser: Engine, asked: Asked
) -> None:
    org, subs, control, *_ = asked
    missing = call(client, "POST", org, subs["ana"], "controls/none/evidence-requests", ASK)
    refused(missing, 404, "evidence.control_not_found")
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO evidence_requests (id, organization_id, control_key, title,"
                " expires_on, token_sha256, created_by) SELECT gen_random_uuid(), :o, :c, 't',"
                " current_date, encode(sha256(n::text::bytea), 'hex'), :u"
                " FROM generate_series(1, 199) n"
            ),
            {"o": org, "c": control, "u": uid(client, subs["ana"])},
        )
    path = f"controls/{control}/evidence-requests"
    refused(call(client, "POST", org, subs["ana"], path, ASK), 409, "evidence.requests_full")


@pytest.mark.parametrize("why", ["late", "suspended"])
def test_a_link_closes_with_its_date_or_its_organization(
    client: TestClient, superuser: Engine, asked: Asked, why: str
) -> None:
    org, _, _, request, token = asked
    statement = (
        "UPDATE evidence_requests SET expires_on = current_date - 2 WHERE id = :i"
        if why == "late"
        else "UPDATE organizations SET suspended_at = now(), suspension_reason = 'other'"
        " WHERE id = :i"
    )
    with superuser.begin() as conn:
        conn.execute(text(statement), {"i": request if why == "late" else org})
    refused(opened(client, token), 410, "evidence.request_link_closed")
    refused(answer(client, token), 410, "evidence.request_link_closed")


def test_an_unknown_token_reads_nothing(client: TestClient) -> None:
    refused(opened(client, "x" * 43), 404, "evidence.request_link_invalid")


def test_the_link_policy_opens_one_request_and_never_its_answer(
    client: TestClient, db_commit: sessionmaker[Session], asked: Asked
) -> None:
    org, subs, control, request, token = asked
    ask(client, org, subs["ana"], control)
    assert answer(client, token).status_code == 204
    with db_commit() as session, session.begin():
        enter_evidence_request_context(session, token_hash(token))
        rows = session.execute(text("SELECT id FROM evidence_requests")).scalars().all()
        assert rows == [uuid.UUID(request)]
        count = text("SELECT count(*) FROM evidence_request_answers")
        assert session.execute(count).scalar_one() == 0


def test_the_application_cannot_change_an_answer(
    client: TestClient, db_commit: sessionmaker[Session], asked: Asked
) -> None:
    org, *_, token = asked
    assert answer(client, token).status_code == 204
    for statement in (
        "UPDATE evidence_request_answers SET statement = 'x'",
        "DELETE FROM evidence_request_answers",
    ):
        with in_org(db_commit, org) as session, pytest.raises(ProgrammingError, match="denied"):
            session.execute(text(statement))


def test_auditors_and_other_organizations_reach_nothing(
    client: TestClient, superuser: Engine, asked: Asked
) -> None:
    org, _, control, request, token = asked
    assert answer(client, token).status_code == 204
    auditor = _add(superuser, client, org, "auditor", _future())
    other, others = org_with(client, superuser)
    for method, path, body in (
        ("GET", "evidence-requests", None),
        ("POST", f"controls/{control}/evidence-requests", ASK),
        ("POST", f"evidence-requests/{request}/accept", None),
    ):
        assert call(client, method, org, auditor, path, body).status_code == 403
    due = ok(call(client, "GET", org, auditor, "routines/due", None), 200)
    assert not [d for d in due if d["kind"].startswith("evidence_")]
    assert listed(client, other, others["owner"]) == []
    foreign = call(
        client, "POST", other, others["owner"], f"evidence-requests/{request}/accept", None
    )
    refused(foreign, 404, "evidence.request_not_found")


def test_what_waits_is_due_for_whoever_asked(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], asked: Asked
) -> None:
    org, subs, control, request, token = asked

    def due() -> list[dict[str, Any]]:
        found = ok(call(client, "GET", org, subs["ana"], "routines/due", None), 200)
        return [d for d in found if d["kind"].startswith("evidence_")]

    assert due() == []  # its date has not come
    late, _ = ask(client, org, subs["ana"], control, title="Late")
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE evidence_requests SET expires_on = current_date - 2 WHERE id = :i"),
            {"i": late},
        )
    assert answer(client, token).status_code == 204
    found = {d["kind"]: d for d in due()}
    assert set(found) == {"evidence_answer", "evidence_unanswered"}
    assert (found["evidence_answer"]["id"], found["evidence_answer"]["overdue"]) == (request, False)
    assert (found["evidence_unanswered"]["id"], found["evidence_unanswered"]["overdue"]) == (
        late,
        True,
    )
    assert found["evidence_answer"]["owner_user_id"] == uid(client, subs["ana"])
    assert [r["title"] for r in listed(client, org, subs["ana"])] == ["Backup report", "Late"]
    with in_org(db_commit, org) as session:  # what an API key and the digest read
        assert not [d for d in due_items(session, uuid.UUID(org)) if "evidence_" in d.kind]
    assert decide(client, asked, "accept").status_code == 204
    assert [d["kind"] for d in due()] == ["evidence_unanswered"]
