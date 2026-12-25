"""Trainings in people's names: guides, questions, policies, emails and reminders
(employee-training spec), on real PostgreSQL with RLS."""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atesta_api.main import app
from atesta_api.modules.compliance import training, training_mail, training_people
from atesta_api.modules.compliance.api import mail_training, owed_training_mail
from atesta_api.modules.compliance.training_catalog import training_guides
from atesta_api.modules.notifications.api import (
    MailConfig,
    MailSendError,
    MemoryMailer,
    Message,
    SealedLinks,
    configure_mail,
)
from atesta_api.platform.clock import local_today
from atesta_worker import context, jobs
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with
from .test_notify_events import in_org
from .test_rbac import _add as add_member
from .test_rbac import _future
from .test_routines import _statements

LINKS = SealedLinks(bytes(range(32)))
ANA = {"full_name": "Ana Pérez", "email": "Ana@Example.com", "team": "Sales"}
LUIS = {"full_name": "Luis Gil", "email": "luis@example.com", "team": "Workshop"}


class Post(MemoryMailer):
    """Takes the mail, or answers as told."""

    problem: MailSendError | None = None

    def send(self, message: Message) -> str:
        if self.problem is not None:
            raise self.problem
        return super().send(message)


@pytest.fixture
def post() -> Iterator[Post]:
    mailer = Post()
    base = "https://app.example.com"
    configure_mail(MailConfig(mailer, "avisos@example.com", base, None, LINKS))
    app.state.sealed_links = LINKS
    yield mailer
    configure_mail(None)
    app.state.sealed_links = None


def _add(client: TestClient, org: str, sub: str, *people: dict[str, str]) -> Any:
    return client.post(
        f"/api/v1/orgs/{org}/training-people", json={"people": list(people)}, headers=auth(sub)
    )


def _start(client: TestClient, org: str, sub: str, **body: Any) -> Any:
    wanted = {
        "title": "Security basics",
        "closes_on": (local_today() + timedelta(days=60)).isoformat(),
        "guides": ["phishing"],
        "audience": "everyone",
        **body,
    }
    return client.post(f"/api/v1/orgs/{org}/training-campaigns", json=wanted, headers=auth(sub))


def _detail(client: TestClient, org: str, sub: str, campaign: str) -> Any:
    url = f"/api/v1/orgs/{org}/training-campaigns/{campaign}"
    return client.get(url, headers=auth(sub)).json()


def _approve(
    client: TestClient, policy: str, who: dict[str, str], body: str, version: str, number: int
) -> None:
    wrote = client.post(f"{policy}/texts", json={"body": body, "based_on": number - 1}, headers=who)
    assert wrote.status_code == 201, wrote.text
    approval: dict[str, Any] = {
        "version": version,
        "approver_name": "Eva Ruiz",
        "text_number": number,
    }
    approval["approved_on"] = local_today().isoformat()
    approved = client.post(f"{policy}/approvals", json=approval, headers=who)
    assert approved.status_code == 201, approved.text


def _right(*keys: str) -> dict[str, list[int]]:
    return {key: list(training_guides()[key].answers) for key in keys}


def _wrong(*keys: str) -> dict[str, list[int]]:
    return {key: [(a + 1) % 3 for a in answers] for key, answers in _right(*keys).items()}


def _tokens(superuser: Engine, org: str) -> dict[str, str]:
    """Each person's own link, as the email carries it."""
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT p.email, r.id FROM training_recipients r JOIN training_people p"
                " ON p.id = r.person_id WHERE r.organization_id = :o"
            ),
            {"o": org},
        ).all()
    return {r.email: LINKS.seal("training", uuid.UUID(org), r.id) for r in rows}


def _complete(client: TestClient, token: str, **body: Any) -> Any:
    return client.post("/api/v1/training/acknowledge", json={"token": token, **body})


def _run_mail(
    db_commit: sessionmaker[Session], org: str, campaign: str, now: datetime | None = None
) -> int:
    """As the worker's job does."""
    at = now or datetime.now(UTC)
    ids = uuid.UUID(org), uuid.UUID(campaign)
    with in_org(db_commit, org) as session:
        owed = owed_training_mail(session, *ids, now=at)
    sent = 0
    for recipient in owed:
        with in_org(db_commit, org) as session:
            sent += mail_training(session, ids[0], recipient, now=at)
            session.commit()
    return sent


def _jobs(superuser: Engine, org: str) -> int:
    with superuser.connect() as conn:
        query = text(
            "SELECT count(*) FROM procrastinate_jobs WHERE task_name = :t"
            " AND args->>'organization_id' = :o"
        )
        return int(conn.execute(query, {"t": training_people.MAIL_TASK, "o": org}).scalar_one())


def test_the_list_adds_updates_and_forgets_people(
    client: TestClient, superuser: Engine, post: Post
) -> None:
    org, subs = org_with(client, superuser, member="member")
    subs["auditor"] = add_member(superuser, client, org, "auditor", _future())
    assert _add(client, org, subs["owner"], ANA, LUIS).json() == {"added": 2, "updated": 0}
    moved = _add(client, org, subs["owner"], {**ANA, "email": "ana@example.com", "team": "HR"})
    assert moved.json() == {"added": 0, "updated": 1}
    url = f"/api/v1/orgs/{org}/training-people"
    listed = client.get(url, headers=auth(subs["member"])).json()
    assert [(p["full_name"], p["email"], p["team"]) for p in listed["people"]] == [
        ("Ana Pérez", "ana@example.com", "HR"),
        ("Luis Gil", "luis@example.com", "Workshop"),
    ]
    assert (listed["by_email"], listed["limit"]) == (True, training_people.TRIAL_PEOPLE)
    luis = listed["people"][1]["id"]
    assert client.delete(f"{url}/{luis}", headers=auth(subs["member"])).status_code == 403
    assert client.delete(f"{url}/{luis}", headers=auth(subs["owner"])).status_code == 204
    assert client.delete(f"{url}/{luis}", headers=auth(subs["owner"])).status_code == 404
    assert len(client.get(url, headers=auth(subs["owner"])).json()["people"]) == 1
    assert client.get(url, headers=auth(subs["auditor"])).status_code == 403
    assert _add(client, org, subs["member"], ANA).status_code == 403
    assert _add(client, org, subs["owner"], {**ANA, "email": "no address"}).status_code == 422
    assert events(superuser, org, "training_people.added") == 2
    assert events(superuser, org, "training_people.removed") == 1


def test_the_list_has_a_limit(
    client: TestClient, superuser: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(training_people, "TRIAL_PEOPLE", 1)
    org, subs = org_with(client, superuser)
    assert _add(client, org, subs["owner"], ANA).status_code == 201
    assert _add(client, org, subs["owner"], ANA).status_code == 201  # the same person again
    full = _add(client, org, subs["owner"], LUIS)
    assert (full.status_code, full.json()["detail"]["code"]) == (
        409,
        "compliance.training_people_limit",
    )
    # Taking someone off makes no room: a trial is not a way to write to strangers in batches.
    people = f"/api/v1/orgs/{org}/training-people"
    ana = client.get(people, headers=auth(subs["owner"])).json()["people"][0]["id"]
    assert client.delete(f"{people}/{ana}", headers=auth(subs["owner"])).status_code == 204
    assert _add(client, org, subs["owner"], LUIS).status_code == 409
    assert _add(client, org, subs["owner"], ANA).status_code == 201


def test_a_person_completes_a_training_from_their_own_link(
    client: TestClient, superuser: Engine, post: Post
) -> None:
    org, subs = org_with(client, superuser, member="member")
    _add(client, org, subs["owner"], ANA, LUIS)
    created = _start(client, org, subs["owner"])
    assert created.status_code == 201, created.text
    campaign = created.json()["id"]
    assert (created.json()["expected"], created.json()["completed"]) == (2, 0)
    assert _jobs(superuser, org) == 1
    token = _tokens(superuser, org)["ana@example.com"]

    page = client.post("/api/v1/training/link", json={"token": token}).json()
    assert page["person"] == {"full_name": "Ana Pérez", "email": "ana@example.com"}
    assert (page["organization"], page["completed"], page["lang"]) == ("Org", False, "en")
    [guide] = page["guides"]
    assert guide["key"] == "phishing" and len(guide["questions"]) == 4
    assert set(guide["questions"][0]) == {"text", "options"}  # never which is right, nor why

    missing = _complete(client, token)
    assert missing.json()["detail"]["code"] == "compliance.training_answers_missing"
    failed = _complete(client, token, answers=_wrong("phishing"))
    assert failed.status_code == 200, failed.text
    assert {k: failed.json()[k] for k in ("recorded", "passed", "correct", "total")} == {
        "recorded": False, "passed": False, "correct": 0, "total": 4,
    }  # fmt: skip
    assert all(r["why"] and not r["right"] for r in failed.json()["review"])
    # Whoever opens another person's page cannot sign as somebody else.
    done = _complete(
        client, token, answers=_right("phishing"), full_name="Eva", email="eva@example.com"
    )
    assert done.json()["recorded"] is True
    assert client.post("/api/v1/training/link", json={"token": token}).json()["completed"] is True

    seen = _detail(client, org, subs["owner"], campaign)
    assert (seen["expected"], seen["completed"], seen["acknowledged"]) == (2, 1, 1)
    ana, luis = seen["people"]
    assert (ana["attempts"], ana["correct"], ana["total"]) == (2, 4, 4)
    assert ana["completed_at"] and not luis["completed_at"]
    assert _detail(client, org, subs["member"], campaign)["people"][0]["correct"] is None

    url = f"/api/v1/orgs/{org}/training-campaigns/{campaign}/close"
    assert client.post(url, headers=auth(subs["owner"])).status_code == 200
    [statement] = _statements(superuser, org, "ctl.people_awareness")
    assert "Spotting scam messages" in statement and "75" in statement
    assert client.post("/api/v1/training/link", json={"token": token}).status_code == 410


def test_three_of_four_pass_and_two_do_not(
    client: TestClient, superuser: Engine, post: Post
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    _start(client, org, subs["owner"])
    token = _tokens(superuser, org)["ana@example.com"]
    right, wrong = _right("phishing")["phishing"], _wrong("phishing")["phishing"]
    two = _complete(client, token, answers={"phishing": right[:2] + wrong[2:]})
    assert (two.json()["passed"], two.json()["correct"]) == (False, 2)
    three = _complete(client, token, answers={"phishing": right[:3] + wrong[3:]})
    assert (three.json()["passed"], three.json()["correct"]) == (True, 3)


def test_someone_who_leaves_is_no_longer_expected_and_their_link_stops(
    client: TestClient, superuser: Engine, post: Post, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA, LUIS)
    campaign = _start(client, org, subs["owner"]).json()["id"]
    token = _tokens(superuser, org)["luis@example.com"]
    url = f"/api/v1/orgs/{org}/training-people"
    people = client.get(url, headers=auth(subs["owner"])).json()["people"]
    assert [p["pending"] for p in people] == [1, 1]
    client.delete(f"{url}/{people[1]['id']}", headers=auth(subs["owner"]))
    assert client.post("/api/v1/training/link", json={"token": token}).status_code == 404
    assert _detail(client, org, subs["owner"], campaign)["expected"] == 1
    assert _run_mail(db_commit, org, campaign) == 1
    assert [m.to for m in post.sent] == ["ana@example.com"]


def test_emails_go_once_and_reminders_only_to_whoever_is_missing(
    client: TestClient, superuser: Engine, post: Post, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA, LUIS)
    campaign = _start(client, org, subs["owner"], remind="monthly").json()["id"]
    now = datetime.now(UTC)
    assert _run_mail(db_commit, org, campaign, now) == 2
    assert _run_mail(db_commit, org, campaign, now) == 0
    body = next(m for m in post.sent if m.to == "ana@example.com").body
    token = body.split("/training#token=")[1].split()[0]
    assert _complete(client, token, answers=_right("phishing")).json()["recorded"] is True
    assert _run_mail(db_commit, org, campaign, now + timedelta(days=29)) == 0
    assert _run_mail(db_commit, org, campaign, now + timedelta(days=30)) == 1
    assert [m.to for m in post.sent[2:]] == ["luis@example.com"]
    luis = _detail(client, org, subs["owner"], campaign)["people"][1]
    assert luis["mails"] == 2
    # Past its closing date nobody is written to.
    assert _run_mail(db_commit, org, campaign, now + timedelta(days=61)) == 0


def test_mail_that_is_down_is_tried_again_and_a_refusal_is_not(
    client: TestClient, superuser: Engine, post: Post, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    campaign = _start(client, org, subs["owner"]).json()["id"]
    post.problem = MailSendError("ServiceUnavailable", retry=True)
    with pytest.raises(MailSendError):
        _run_mail(db_commit, org, campaign)
    post.problem = MailSendError("SendingPausedException")  # the account, not this address
    with pytest.raises(MailSendError):
        _run_mail(db_commit, org, campaign)
    post.problem = MailSendError("MessageRejected")
    _run_mail(db_commit, org, campaign)
    post.problem = None
    assert _run_mail(db_commit, org, campaign) == 0 and post.sent == []


def test_whoever_joins_gets_the_open_trainings_of_their_team(
    client: TestClient, superuser: Engine, post: Post
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    nobody = _start(client, org, subs["owner"], audience="teams", teams=["Workshop"])
    assert nobody.json()["detail"]["code"] == "compliance.training_nobody"
    sales = _start(client, org, subs["owner"], audience="teams", teams=["Sales"]).json()["id"]
    everyone = _start(client, org, subs["owner"], title="All").json()["id"]
    _add(client, org, subs["owner"], LUIS)
    assert _detail(client, org, subs["owner"], sales)["expected"] == 1
    assert _detail(client, org, subs["owner"], everyone)["expected"] == 2


def test_a_shared_link_still_works_with_guides(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    created = _start(client, org, subs["owner"], audience="link", guides=["passwords", "phishing"])
    assert created.json()["guides"] == ["phishing", "passwords"]
    assert created.json()["expected"] is None
    token = created.json()["link"].split("#token=")[1]
    nameless = _complete(client, token, answers=_right("phishing", "passwords"))
    assert nameless.json()["detail"]["code"] == "compliance.training_name_missing"
    answers = _right("phishing", "passwords")
    who = {"full_name": "Ana", "email": "ana@example.com"}
    assert _complete(client, token, answers=answers, **who).json()["recorded"] is True


def test_attempts_are_capped(
    client: TestClient, superuser: Engine, post: Post, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(training, "MAX_ATTEMPTS", 1)
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    _start(client, org, subs["owner"])
    token = _tokens(superuser, org)["ana@example.com"]
    _complete(client, token, answers=_wrong("phishing"))
    capped = _complete(client, token, answers=_right("phishing"))
    assert (capped.status_code, capped.json()["detail"]["code"]) == (
        409,
        "compliance.training_attempts",
    )


def test_a_colleague_cannot_use_up_someones_attempts(
    client: TestClient, superuser: Engine, post: Post, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The shared link takes any email; what is tried there does not close Ana's own link."""
    monkeypatch.setattr(training, "MAX_ATTEMPTS", 1)
    monkeypatch.setattr(training, "MAX_CAMPAIGN_ATTEMPTS", 1)
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    shared = _start(client, org, subs["owner"]).json()["link"].partition("token=")[2]
    as_ana = {"full_name": "Someone", "email": "ana@example.com"}
    assert not _complete(client, shared, answers=_wrong("phishing"), **as_ana).json()["passed"]
    assert _complete(client, shared, answers=_wrong("phishing"), **as_ana).status_code == 409
    own = _complete(client, _tokens(superuser, org)["ana@example.com"], answers=_right("phishing"))
    assert own.json()["recorded"] is True


def _shared(created: Any) -> str:
    return str(created.json()["link"].partition("#token=")[2])


def test_the_shared_link_never_completes_it_in_a_colleagues_name(
    client: TestClient, superuser: Engine, post: Post, db_commit: sessionmaker[Session]
) -> None:
    """Whoever has it can type Ana's email. It is told apart, and Ana is still written to."""
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA, LUIS)
    created = _start(client, org, subs["owner"])
    campaign, shared = created.json()["id"], _shared(created)
    as_ana = {"full_name": "Someone", "email": "ana@example.com"}
    typed = _complete(client, shared, answers=_right("phishing"), **as_ana)
    assert typed.json()["recorded"] is True
    seen = _detail(client, org, subs["owner"], campaign)
    assert (seen["expected"], seen["completed"], seen["typed"]) == (2, 0, 1)
    ana = seen["people"][0]
    assert ana["completed_at"] is None and ana["typed_at"]
    people = f"/api/v1/orgs/{org}/training-people"
    listed = client.get(people, headers=auth(subs["owner"])).json()["people"]
    assert [p["pending"] for p in listed] == [1, 1]
    assert _run_mail(db_commit, org, campaign) == 2
    seen = _detail(client, org, subs["owner"], campaign)
    assert (seen["typed"], seen["missing"]) == (1, 2)  # Ana has her own link and did not use it
    assert (seen["people"][0]["attempts"], seen["people"][0]["correct"]) == (0, None)
    own = _tokens(superuser, org)["ana@example.com"]
    assert client.post("/api/v1/training/link", json={"token": own}).json()["completed"] is False
    assert _complete(client, own, answers=_wrong("phishing")).json()["passed"] is False
    assert _complete(client, own, answers=_right("phishing")).json()["recorded"] is True
    _complete(client, shared, answers=_right("phishing"), full_name="Eva", email="eva@example.com")

    seen = _detail(client, org, subs["owner"], campaign)
    assert (seen["completed"], seen["typed"], seen["acknowledged"]) == (1, 0, 2)
    assert (seen["people"][0]["attempts"], seen["people"][0]["typed_at"]) == (2, None)  # Ana's own
    assert [a["full_name"] for a in seen["acknowledgements"]] == ["Ana Pérez", "Eva"]
    [listed] = client.get(
        f"/api/v1/orgs/{org}/training-campaigns", headers=auth(subs["owner"])
    ).json()
    assert [listed[k] for k in ("expected", "completed", "typed", "missing")] == [2, 1, 0, 1]
    url = f"/api/v1/orgs/{org}/training-campaigns/{campaign}/close"
    assert client.post(url, headers=auth(subs["owner"])).status_code == 200
    [statement] = _statements(superuser, org, "ctl.people_awareness")
    assert "completed with their own link: 1." in statement
    assert "typed and not verified: 1." in statement


def test_without_mail_the_shared_link_counts_and_says_so(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    created = _start(client, org, subs["owner"])
    who = {"full_name": "Ana", "email": "ana@example.com"}
    _complete(client, _shared(created), answers=_wrong("phishing"), **who)
    failed = _detail(client, org, subs["owner"], created.json()["id"])
    assert (failed["missing"], failed["people"][0]["attempts"]) == (1, 1)
    _complete(client, _shared(created), answers=_right("phishing"), **who)
    url = f"/api/v1/orgs/{org}/training-people"
    assert client.get(url, headers=auth(subs["owner"])).json()["people"][0]["pending"] == 0
    seen = _detail(client, org, subs["owner"], created.json()["id"])
    assert (seen["completed"], seen["typed"], seen["people"][0]["correct"]) == (0, 1, 4)
    [listed] = client.get(
        f"/api/v1/orgs/{org}/training-campaigns", headers=auth(subs["owner"])
    ).json()
    assert seen["missing"] == listed["missing"] == 0


def test_a_full_shared_link_does_not_stop_anyones_own(
    client: TestClient, superuser: Engine, post: Post, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(training, "MAX_ACKNOWLEDGEMENTS", 1)
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA, LUIS)
    shared = _shared(_start(client, org, subs["owner"]))
    answers = _right("phishing")
    made_up = [{"full_name": "X", "email": f"x{n}@example.com"} for n in range(2)]
    assert _complete(client, shared, answers=answers, **made_up[0]).status_code == 200
    full = _complete(client, shared, answers=answers, **made_up[1])
    assert full.json()["detail"]["code"] == "compliance.training_full"
    for token in _tokens(superuser, org).values():
        assert _complete(client, token, answers=answers).json()["recorded"] is True


def test_nothing_is_completed_once_it_is_closed(
    client: TestClient, superuser: Engine, post: Post, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An answer that was on its way when the training closed: the evidence is already written."""
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    campaign = _start(client, org, subs["owner"]).json()["id"]
    token = _tokens(superuser, org)["ana@example.com"]
    opened = training._open_by_token

    def and_then_it_closes(*args: Any) -> Any:
        found = opened(*args)
        url = f"/api/v1/orgs/{org}/training-campaigns/{campaign}/close"
        assert client.post(url, headers=auth(subs["owner"])).status_code == 200
        return found

    monkeypatch.setattr(training, "_open_by_token", and_then_it_closes)
    late = _complete(client, token, answers=_right("phishing"))
    assert (late.status_code, late.json()["detail"]["code"]) == (410, "compliance.training_closed")
    assert _detail(client, org, subs["owner"], campaign)["completed"] == 0


def test_a_days_emails_have_a_limit_and_the_rest_wait(
    client: TestClient,
    superuser: Engine,
    post: Post,
    db_commit: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(training_mail, "TRIAL_MAILS_A_DAY", 3)
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA, LUIS)
    first, second = (_start(client, org, subs["owner"]).json()["id"] for _ in range(2))
    now = datetime.now(UTC).replace(hour=12)
    assert [_run_mail(db_commit, org, c, now) for c in (first, second, second)] == [2, 1, 0]
    # A job that chose them before the limit was reached is stopped too.
    left = uuid.UUID(_waiting(superuser, second))
    with in_org(db_commit, org) as session:
        assert mail_training(session, uuid.UUID(org), left, now=now) is False
    assert _run_mail(db_commit, org, second, now + timedelta(days=1)) == 1
    assert len(post.sent) == 4


def _waiting(superuser: Engine, campaign: str) -> str:
    query = "SELECT id FROM training_recipients WHERE campaign_id = :c AND mailed_at IS NULL"
    with superuser.connect() as conn:
        return str(conn.execute(text(query), {"c": campaign}).scalar_one())


@pytest.mark.parametrize(
    "state",
    [
        "UPDATE organizations SET trial_ends_at = now() WHERE id = :o",
        "UPDATE organizations SET paused_at = now() WHERE id = :o",
        "UPDATE organizations SET suspended_at = now(), suspension_reason = 'other' WHERE id = :o",
        "UPDATE organizations SET closure_requested_at = now() WHERE id = :o",
    ],
)
def test_an_organization_that_stopped_writes_to_nobody(
    client: TestClient,
    superuser: Engine,
    post: Post,
    db_commit: sessionmaker[Session],
    state: str,
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    campaign = _start(client, org, subs["owner"], remind="weekly").json()["id"]
    recipient = uuid.UUID(_waiting(superuser, campaign))
    with superuser.begin() as conn:
        conn.execute(text(state), {"o": org})
    assert _run_mail(db_commit, org, campaign) == 0
    with in_org(db_commit, org) as session:
        assert not mail_training(session, uuid.UUID(org), recipient, now=datetime.now(UTC))
    assert post.sent == []


def test_nobody_joins_unseen_by_a_training_that_is_starting(
    client: TestClient, superuser: Engine, post: Post, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    with ThreadPoolExecutor(1) as pool, in_org(db_commit, org) as other:
        training_people.lock_list(other, uuid.UUID(org))  # someone else's list, being saved
        starting = pool.submit(_start, client, org, subs["owner"])
        with pytest.raises(TimeoutError):
            starting.result(timeout=0.5)
        other.commit()
        assert starting.result(timeout=10).status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {"guides": []},
        {"guides": ["unknown"]},
        {"audience": "teams"},
        {"audience": "everyone", "teams": ["Sales"]},
        {"audience": "link", "remind": "weekly"},
        {"closes_on": "2020-01-01"},
        {"closes_on": "2099-01-01"},
    ],
)
def test_a_training_that_makes_no_sense_is_refused(
    client: TestClient, superuser: Engine, body: dict[str, Any]
) -> None:
    org, subs = org_with(client, superuser)
    assert _start(client, org, subs["owner"], **body).status_code == 422


def test_a_policy_is_read_as_it_was_approved(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    base, who = f"/api/v1/orgs/{org}/policies", auth(subs["owner"])
    made = client.post(base, json={"title": "Acceptable use"}, headers=who)
    assert made.status_code == 201, made.text
    policy = made.json()["id"]
    early = _start(client, org, subs["owner"], audience="link", guides=[], policy_ids=[policy])
    assert early.json()["detail"]["code"] == "compliance.training_policy_unapproved"
    _approve(client, f"{base}/{policy}", who, "Lock your screen.", "1.0", 1)
    created = _start(client, org, subs["owner"], audience="link", guides=[], policy_ids=[policy])
    assert created.status_code == 201, created.text
    _approve(client, f"{base}/{policy}", who, "Something else.", "2.0", 2)
    token = created.json()["link"].split("#token=")[1]
    page = client.post("/api/v1/training/link", json={"token": token}).json()
    assert page["policies"] == [
        {"title": "Acceptable use", "version": "1.0", "body": "Lock your screen.\n"}
    ]


def test_another_organization_cannot_use_or_see_it(
    client: TestClient, superuser: Engine, post: Post
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA)
    campaign = _start(client, org, subs["owner"]).json()["id"]
    other, theirs = org_with(client, superuser)
    url = f"/api/v1/orgs/{other}/training-campaigns/{campaign}"
    assert client.get(url, headers=auth(theirs["owner"])).status_code == 404
    with superuser.connect() as conn:
        recipient = conn.execute(
            text("SELECT id FROM training_recipients WHERE organization_id = :o"), {"o": org}
        ).scalar_one()
    crossed = LINKS.seal("training", uuid.UUID(other), recipient)
    assert client.post("/api/v1/training/link", json={"token": crossed}).status_code == 404
    report = LINKS.seal("employee_report", uuid.UUID(org), recipient)
    assert client.post("/api/v1/training/link", json={"token": report}).status_code == 404


def test_a_long_list_is_mailed_in_batches_by_the_worker(
    client: TestClient,
    superuser: Engine,
    app_engine: Engine,
    post: Post,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, subs = org_with(client, superuser)
    _add(client, org, subs["owner"], ANA, LUIS, {**ANA, "email": "eva@example.com"})
    campaign = _start(client, org, subs["owner"]).json()["id"]
    context.configure(app_engine)
    monkeypatch.setattr(jobs, "TRAINING_MAILS", 2)
    queued = _jobs(superuser, org)
    jobs.email_training(org, campaign)
    assert len(post.sent) == 2
    assert _jobs(superuser, org) == queued + 1  # the rest, in a job that waits behind the others
    jobs.email_training(org, campaign)
    jobs.email_training(org, campaign)  # nobody gets it twice
    assert len(post.sent) == 3
    assert _jobs(superuser, org) == queued + 1
