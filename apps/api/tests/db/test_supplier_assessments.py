"""Supplier assessments (supplier-assessment spec, #601): the public link, risk and follow-up."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast

import pytest
from atesta_api.modules.compliance.suppliers import supplier_risks
from atesta_api.modules.identity.api import enter_assessment_link_context, token_hash
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with
from .test_notify_daily import in_org
from .test_rbac import _add, _future
from .test_suppliers import PROFILE, add, day

QUESTIONS: list[dict[str, Any]] = [
    {"kind": "control", "text": "¿Exige MFA?", "topic": "Accesos", "weight": 3},
    {"kind": "control", "text": "¿Hace copias?", "help": "Y las prueba", "weight": 2},
    {"kind": "control", "text": "¿Forma a su personal?"},
    {"kind": "open", "text": "¿Dónde están los datos?"},
]
ANSWERS: list[dict[str, Any]] = [
    {"question": 1, "value": "yes", "document_url": "https://proveedor.example/iso.pdf"},
    {"question": 2, "value": "partial", "comment": "Solo semanales"},
    {"question": 3, "value": "no"},
    {"question": 4, "comment": "En Madrid"},
]
PERSON = {"full_name": "Luz Vega", "email": "Luz@Proveedor.example"}
REVIEW: dict[str, Any] = {"outcome": "with_measures", "impact": "Sin correo", "measures": "Plan"}


def call(client: TestClient, method: str, org: str, sub: str, path: str, body: object) -> Response:
    return client.request(method, f"/api/v1/orgs/{org}/{path}", json=body, headers=auth(sub))


def ok(response: Response, status: int = 201) -> Any:
    assert response.status_code == status, response.text
    return response.json()


def refused(response: Response, status: int, code: str) -> None:
    assert (response.status_code, response.json()["detail"]["code"]) == (status, code)


def questionnaire(client: TestClient, org: str, sub: str, **over: object) -> dict[str, Any]:
    body = {"title": "Seguridad básica", "intro": "Hola", "questions": QUESTIONS, **over}
    return dict(ok(call(client, "POST", org, sub, "supplier-questionnaires", body)))


def send(client: TestClient, org: str, sub: str, supplier: str, form: str) -> tuple[str, str]:
    made = ok(
        call(
            client,
            "POST",
            org,
            sub,
            f"suppliers/{supplier}/assessments",
            {"questionnaire_id": form, "answer_by": day(14)},
        )
    )
    return made["id"], made["link"].split("#token=")[1]


def answer(client: TestClient, token: str, **over: object) -> Response:
    return client.post(
        "/api/v1/supplier-assessment/answers",
        json={"token": token, **PERSON, "answers": ANSWERS, **over},
    )


def opened(client: TestClient, token: str) -> Response:
    return client.post("/api/v1/supplier-assessment/link", json={"token": token})


@pytest.fixture
def sent(client: TestClient, superuser: Engine) -> tuple[str, str, str, str, str]:
    """An organization with one supplier and one unanswered assessment."""
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    supplier = add(client, org, owner)["id"]
    form = questionnaire(client, org, owner)["id"]
    return (org, owner, supplier, *send(client, org, owner, supplier, form))


def test_questionnaires_are_versioned_and_an_assessment_keeps_its_own(
    client: TestClient, superuser: Engine, sent: tuple[str, str, str, str, str]
) -> None:
    org, owner, supplier, assessment, token = sent
    form = ok(call(client, "GET", org, owner, "supplier-questionnaires", None), 200)[0]
    path = f"supplier-questionnaires/{form['id']}"
    same = {k: form[k] for k in ("title", "intro", "questions", "retired")} | {"version": 1}
    assert ok(call(client, "PUT", org, owner, path, same), 200)["versions"] == 1
    changed = {**same, "questions": QUESTIONS[:1], "retired": True}
    assert ok(call(client, "PUT", org, owner, path, changed), 200)["versions"] == 2
    # Typed over the first version, which somebody has replaced since.
    refused(
        call(client, "PUT", org, owner, path, {**same, "title": "Otro"}),
        409,
        "compliance.questionnaire_changed",
    )
    assert len(opened(client, token).json()["questions"]) == 4
    again = {"questionnaire_id": form["id"], "answer_by": day(5)}
    refused(
        call(client, "POST", org, owner, f"suppliers/{supplier}/assessments", again),
        409,
        "compliance.questionnaire_retired",
    )
    assert events(superuser, org, "supplier_questionnaire.updated") == 1


@pytest.mark.parametrize(
    "questions",
    [
        [],
        [QUESTIONS[3]],
        [QUESTIONS[0]] * 101,
        [{**QUESTIONS[0], "weight": 4}],
        [QUESTIONS[0], {**QUESTIONS[3], "weight": 3}],
        [{**QUESTIONS[0], "text": "  "}],
        [{**QUESTIONS[0], "text": "a\u0000b"}],
    ],
)
def test_a_questionnaire_that_cannot_be_scored_or_stored_is_refused(
    client: TestClient, superuser: Engine, questions: list[dict[str, Any]]
) -> None:
    org, subs = org_with(client, superuser)
    body = {"title": "T", "questions": questions}
    response = call(client, "POST", org, subs["owner"], "supplier-questionnaires", body)
    assert response.status_code == 422


def test_the_link_shows_only_the_questionnaire(
    client: TestClient, sent: tuple[str, str, str, str, str]
) -> None:
    *_, token = sent
    page = ok(opened(client, token), 200)
    assert set(page) == {"organization_name", "title", "intro", "answer_by", "questions"}
    assert all(set(q) == {"kind", "text", "help", "topic"} for q in page["questions"])
    for private in (PROFILE["name"], PROFILE["service"], "critical", "weight"):
        assert private not in str(page)


def test_the_token_is_stored_as_a_hash_and_never_travels_in_a_query(
    client: TestClient, superuser: Engine, sent: tuple[str, str, str, str, str]
) -> None:
    *_, assessment, token = sent
    with superuser.connect() as conn:
        row = conn.execute(
            text("SELECT a::text FROM supplier_assessments a WHERE id = :i"), {"i": assessment}
        ).scalar_one()
    assert token not in row
    url = f"/api/v1/supplier-assessment/link?token={token}"
    refused(client.post(url, json={"token": token}), 400, "identity.token_in_query")


def test_a_supplier_answers_once_and_the_answers_are_not_shown_again(
    client: TestClient, superuser: Engine, sent: tuple[str, str, str, str, str]
) -> None:
    org, owner, _, assessment, token = sent
    assert ok(answer(client, token)) == {"submitted": True}
    refused(answer(client, token), 410, "compliance.assessment_answered")
    refused(opened(client, token), 410, "compliance.assessment_answered")
    seen = ok(call(client, "GET", org, owner, f"supplier-assessments/{assessment}", None), 200)
    assert seen["status"] == "answered"
    assert seen["response"]["email"] == "luz@proveedor.example"
    assert seen["response"]["answers"][1]["comment"] == "Solo semanales"
    assert events(superuser, org, "supplier_assessment.answered") == 1
    with superuser.connect() as conn:
        rows = conn.execute(
            text("SELECT metadata::text, actor_user_id FROM audit_events WHERE target_id = :i"),
            {"i": assessment},
        ).all()
    assert all("Luz" not in str(m) and "semanales" not in str(m) for m, _ in rows)
    assert any(actor is None for _, actor in rows)


def test_two_submissions_at_once_leave_one_response(
    client: TestClient, superuser: Engine, sent: tuple[str, str, str, str, str]
) -> None:
    *_, assessment, token = sent
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: answer(client, token), range(4)))
    assert codes == [201, 410, 410, 410]


@pytest.mark.parametrize(
    "answers",
    [
        ANSWERS[:3],
        [*ANSWERS, ANSWERS[0]],
        [*ANSWERS[:3], {"question": 5, "comment": "x"}],
        [{"question": 1}, *ANSWERS[1:]],
        [ANSWERS[0], {"question": 2, "value": "partial"}, *ANSWERS[2:]],
        [ANSWERS[0], {"question": 2, "value": "not_applicable"}, *ANSWERS[2:]],
        [*ANSWERS[:3], {"question": 4}],
        [*ANSWERS[:3], {"question": 4, "value": "yes", "comment": "x"}],
    ],
)
def test_incomplete_or_foreign_answers_are_refused_and_the_link_still_works(
    client: TestClient, sent: tuple[str, str, str, str, str], answers: list[dict[str, Any]]
) -> None:
    *_, token = sent
    refused(answer(client, token, answers=answers), 422, "compliance.assessment_answers_invalid")
    ok(answer(client, token))


@pytest.mark.parametrize(
    "bad",
    [
        {"document_url": "javascript:alert(1)"},
        {"document_url": "http://proveedor.example/a"},
        {"document_url": "https://banco.example@malo.example/a"},
        {"document_url": "https://s3.example/a?X-Amz-Signature=abc"},
        {"comment": "x" * 2001},
        {"comment": "a\u0000b"},
    ],
)
def test_unsafe_links_and_oversized_text_are_refused(
    client: TestClient, sent: tuple[str, str, str, str, str], bad: dict[str, str]
) -> None:
    *_, token = sent
    response = answer(client, token, answers=[{**ANSWERS[0], **bad}, *ANSWERS[1:]])
    assert response.status_code == 422
    assert "X-Amz" not in response.text


def test_a_large_or_undeclared_body_is_refused_before_it_is_read(client: TestClient) -> None:
    url = "/api/v1/supplier-assessment/answers"
    refused(
        client.post(url, content=b"x" * (512 * 1024 + 1)), 413, "compliance.assessment_too_large"
    )
    refused(client.post(url, content=iter([b"{}"])), 411, "compliance.assessment_length_required")


def test_a_new_link_stops_the_earlier_one_and_cancelling_stops_both(
    client: TestClient, sent: tuple[str, str, str, str, str]
) -> None:
    org, owner, _, assessment, token = sent
    path = f"supplier-assessments/{assessment}"
    made = ok(call(client, "POST", org, owner, f"{path}/link", {"answer_by": day(30)}))
    fresh = made["link"].split("#token=")[1]
    refused(opened(client, token), 404, "compliance.assessment_link_invalid")
    assert opened(client, fresh).json()["answer_by"] == day(30)
    assert ok(call(client, "POST", org, owner, f"{path}/cancel", None), 200)["status"] == (
        "cancelled"
    )
    refused(opened(client, fresh), 410, "compliance.assessment_closed")
    refused(answer(client, fresh), 410, "compliance.assessment_closed")
    again = call(client, "POST", org, owner, f"{path}/link", {"answer_by": day(30)})
    refused(again, 409, "compliance.assessment_cancelled")


@pytest.mark.parametrize("offset", [0, 91])
def test_the_answer_date_is_1_to_90_days_ahead(
    client: TestClient, sent: tuple[str, str, str, str, str], offset: int
) -> None:
    org, owner, _, assessment, _ = sent
    path = f"supplier-assessments/{assessment}/link"
    body = {"answer_by": day(offset)}
    assert call(client, "POST", org, owner, path, body).status_code == 422


@pytest.mark.parametrize("why", ["late", "suspended", "ended"])
def test_a_link_closes_with_its_date_its_organization_or_its_supplier(
    client: TestClient, superuser: Engine, sent: tuple[str, str, str, str, str], why: str
) -> None:
    org, owner, supplier, assessment, token = sent
    if why == "ended":
        body = {**PROFILE, "ended_on": day(0)}
        ok(call(client, "PUT", org, owner, f"suppliers/{supplier}", body), 200)
    else:
        statement = (
            "UPDATE supplier_assessments SET answer_by = current_date - 2 WHERE id = :i"
            if why == "late"
            else "UPDATE organizations SET suspended_at = now(), suspension_reason = 'other'"
            " WHERE id = :i"
        )
        with superuser.begin() as conn:
            conn.execute(text(statement), {"i": assessment if why == "late" else org})
    refused(opened(client, token), 410, "compliance.assessment_closed")
    refused(answer(client, token), 410, "compliance.assessment_closed")


def test_an_unknown_token_reads_nothing(client: TestClient) -> None:
    refused(opened(client, "x" * 43), 404, "compliance.assessment_link_invalid")


def evaluated(
    client: TestClient, org: str, owner: str, assessment: str, corrections: list[dict[str, Any]]
) -> Response:
    body = {**REVIEW, "reviewed_on": day(0), "corrections": corrections}
    path = f"supplier-assessments/{assessment}/evaluations"
    return call(client, "POST", org, owner, path, body)


def test_an_evaluation_is_a_review_with_an_explained_risk(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    sent: tuple[str, str, str, str, str],
) -> None:
    org, owner, supplier, assessment, token = sent
    refused(evaluated(client, org, owner, assessment, []), 409, "compliance.assessment_unanswered")
    ok(answer(client, token))
    path = f"supplier-assessments/{assessment}"
    # Declared: 2 of 6 points missing. Exposure 4 (critical, personal data).
    before = ok(call(client, "POST", org, owner, f"{path}/risk", {}), 200)
    assert (before["exposure"], before["gap_percent"], before["gap_level"]) == (4, 33.3, 3)
    assert (before["score"], before["level"]) == (12, "very_high")
    assert before["contributions"] == [
        {"question": 2, "percent": 16.7},
        {"question": 3, "percent": 16.7},
    ]
    fix = {"question": 3, "value": "yes", "reason": "Vimos los registros"}
    done = ok(evaluated(client, org, owner, assessment, [fix]))
    assert done["status"] == "evaluated"
    assert (done["evaluation"]["gap_level"], done["evaluation"]["level"]) == (2, "high")
    assert done["evaluation"]["corrections"] == [fix]
    assert done["response"]["answers"][2]["value"] == "no"  # what was declared stays

    seen = ok(call(client, "GET", org, owner, f"suppliers/{supplier}", None), 200)
    assert (seen["risk"], seen["risk_outdated"]) == ("high", False)
    assert seen["last_review"]["outcome"] == "with_measures"
    with superuser.connect() as conn:
        statements = conn.execute(
            text("SELECT statement FROM evidence_statements WHERE organization_id = :o"),
            {"o": org},
        ).scalars()
        (statement,) = statements
    assert "Riesgo alto: 8 de 16" in statement
    assert "16,7 % sin cubrir" in statement
    with in_org(db_commit, org) as session:
        (risk,) = supplier_risks(session, uuid.UUID(org))
    assert (risk.name, risk.level, risk.score, risk.outdated) == ("Nube Ejemplo", "high", 8, False)

    body = {**PROFILE, "personal_data": False}
    after = ok(call(client, "PUT", org, owner, f"suppliers/{supplier}", body), 200)
    assert (after["risk"], after["risk_outdated"]) == ("high", True)


def test_a_high_risk_is_offered_to_the_risk_register_until_a_risk_answers_to_it(
    client: TestClient, sent: tuple[str, str, str, str, str]
) -> None:
    org, owner, supplier, assessment, token = sent
    ok(answer(client, token))

    def offered() -> list[dict[str, Any]]:
        found = ok(call(client, "GET", org, owner, "risks", None), 200)
        return cast(list[dict[str, Any]], found["supplier_candidates"])

    assert offered() == []  # nobody has evaluated it yet
    ok(evaluated(client, org, owner, assessment, []))
    assert offered() == [
        {
            "supplier_id": supplier,
            "name": "Nube Ejemplo",
            "service": PROFILE["service"],
            "level": "very_high",
            "assessment_id": assessment,
        }
    ]
    body = {"title": "Dependencia de la nube", "category": "operational", "supplier_id": supplier}
    risk = ok(call(client, "POST", org, owner, "risks", body))["id"]
    assert offered() == []
    ok(call(client, "POST", org, owner, f"risks/{risk}/close", {"note": "Asumido"}))
    assert offered() == []  # a person decided after the evaluation
    ok(evaluated(client, org, owner, assessment, []))
    assert [c["supplier_id"] for c in offered()] == [supplier]  # evaluated again since then
    fixes = [{"question": q, "value": "yes", "reason": "Visto"} for q in (2, 3)]
    ok(evaluated(client, org, owner, assessment, fixes))
    assert offered() == []  # no longer high


def test_corrections_must_change_a_scored_answer_once(
    client: TestClient, sent: tuple[str, str, str, str, str]
) -> None:
    org, owner, _, assessment, token = sent
    ok(answer(client, token))
    same = {"question": 1, "value": "yes", "reason": "r"}
    opened_question = {"question": 4, "value": "yes", "reason": "r"}
    fix = {"question": 1, "value": "no", "reason": "r"}
    for bad in ([same], [opened_question], [fix, fix], [{**fix, "question": 9}]):
        refused(
            evaluated(client, org, owner, assessment, bad),
            422,
            "compliance.assessment_correction_invalid",
        )
    nothing = [{"question": n, "value": "not_applicable", "reason": "r"} for n in (1, 2, 3)]
    refused(
        evaluated(client, org, owner, assessment, nothing),
        422,
        "compliance.assessment_nothing_applies",
    )


def test_the_application_cannot_change_what_a_supplier_declared(
    client: TestClient, db_commit: sessionmaker[Session], sent: tuple[str, str, str, str, str]
) -> None:
    org, *_, token = sent
    ok(answer(client, token))
    for statement in (
        "UPDATE supplier_responses SET answers = '[]'",
        "DELETE FROM supplier_responses",
    ):
        with in_org(db_commit, org) as session, pytest.raises(ProgrammingError, match="denied"):
            session.execute(text(statement))


def test_roles_and_other_organizations(
    client: TestClient, superuser: Engine, sent: tuple[str, str, str, str, str]
) -> None:
    org, owner, supplier, assessment, token = sent
    ok(answer(client, token))
    member = _add(superuser, client, org, "member", None)
    auditor = _add(superuser, client, org, "auditor", _future())
    form = {"title": "T", "questions": QUESTIONS}
    followup = f"suppliers/{supplier}/followups"
    for sub in (member, auditor):
        assert call(client, "POST", org, sub, "supplier-questionnaires", form).status_code == 403
        assert evaluated(client, org, sub, assessment, []).status_code == 403
        assert call(client, "POST", org, sub, followup, {"title": "t"}).status_code == 403
        ok(call(client, "GET", org, sub, f"supplier-assessments/{assessment}", None), 200)
    other, subs = org_with(client, superuser)
    for method, path in (
        ("GET", f"supplier-assessments/{assessment}"),
        ("POST", f"supplier-assessments/{assessment}/cancel"),
        ("POST", f"supplier-assessments/{assessment}/risk"),
        ("GET", f"suppliers/{supplier}/assessments"),
        ("GET", followup),
    ):
        assert call(client, method, other, subs["owner"], path, {}).status_code == 404


def test_a_followup_has_an_owner_a_date_and_a_history(
    client: TestClient, superuser: Engine, sent: tuple[str, str, str, str, str]
) -> None:
    org, owner, supplier, assessment, _ = sent
    member = _add(superuser, client, org, "member", None)
    with superuser.connect() as conn:
        ids = {
            sub: str(
                conn.execute(
                    text("SELECT id FROM users WHERE cognito_sub = :s"), {"s": sub}
                ).scalar_one()
            )
            for sub in (member,)
        }
    path = f"suppliers/{supplier}/followups"
    origin = {"assessment_id": assessment, "question": 2}
    beyond = {"title": "t", "assessment_id": assessment, "question": 5}
    refused(call(client, "POST", org, owner, path, beyond), 404, "compliance.assessment_not_found")
    body = {"title": "Pedir copias diarias", "owner_user_id": ids[member], "due_on": day(-2)}
    (made,) = ok(call(client, "POST", org, owner, path, {**body, **origin}))
    assert (made["status"], made["question"]) == ("open", 2)
    one = f"{path}/{made['id']}"
    drop = {"outcome": "dropped", "note": "n"}
    refused(
        call(client, "POST", org, member, f"{one}/close", drop),
        403,
        "compliance.followup_not_yours",
    )
    due = ok(call(client, "GET", org, owner, "routines/due", None), 200)
    assert {(d["kind"], d["overdue"]) for d in due if d["kind"].startswith("supplier_")} == {
        ("supplier_unreviewed", False),
        ("supplier_assessment", False),
        ("supplier_followup", True),
    }
    (closed,) = ok(
        call(client, "POST", org, member, f"{one}/close", {"outcome": "done", "note": "Recibido"})
    )
    assert [h["status"] for h in closed["history"]] == ["done", "open"]
    refused(call(client, "POST", org, owner, f"{one}/plan", {}), 409, "compliance.followup_closed")
    (again,) = ok(call(client, "POST", org, owner, f"{one}/reopen", {"note": "Falta uno"}))
    assert (again["status"], again["due_on"]) == ("open", day(-2))


def test_answers_to_evaluate_fall_due_without_a_date(
    client: TestClient, sent: tuple[str, str, str, str, str]
) -> None:
    org, owner, _, assessment, token = sent
    ok(answer(client, token))
    due = ok(call(client, "GET", org, owner, "routines/due", None), 200)
    (item,) = [d for d in due if d["kind"] == "supplier_evaluation"]
    assert (item["item_id"], item["due_on"]) == (assessment, None)
    ok(evaluated(client, org, owner, assessment, []))
    due = ok(call(client, "GET", org, owner, "routines/due", None), 200)
    assert not [d for d in due if d["kind"] in ("supplier_evaluation", "supplier_unreviewed")]


def test_the_link_policy_reads_one_row_and_writes_nothing(
    client: TestClient,
    superuser: Engine,
    db_rollback: Session,
    sent: tuple[str, str, str, str, str],
) -> None:
    org, owner, supplier, assessment, token = sent
    form = questionnaire(client, org, owner)["id"]
    send(client, org, owner, supplier, form)
    enter_assessment_link_context(db_rollback, token_hash(token))
    rows = db_rollback.execute(text("SELECT id::text FROM supplier_assessments")).scalars().all()
    assert rows == [assessment]
    for hidden in (
        "SELECT count(*) FROM suppliers",
        "SELECT count(*) FROM supplier_responses",
        "SELECT count(*) FROM supplier_questionnaire_versions",
    ):
        assert db_rollback.execute(text(hidden)).scalar_one() == 0
    changed = db_rollback.execute(
        text("UPDATE supplier_assessments SET answer_by = current_date RETURNING id")
    ).all()
    assert changed == []
