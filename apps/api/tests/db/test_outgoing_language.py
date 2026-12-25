"""What an organization sends out is in the language it chose (english-only spec), on PostgreSQL."""

import json
import uuid
from datetime import UTC, datetime, timedelta

from atesta_api.modules.notifications.api import MemoryMailer
from atesta_api.modules.notifications.events import handle_event
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import org_with
from .test_notify_events import in_org, mailer  # noqa: F401 - mailer is a fixture
from .test_routines import _statements
from .test_routines_b import _ack, _campaign
from .test_work_plan import Work, _assigned, uid


def choose(client: TestClient, org: str, owner: str, language: str) -> None:
    done = client.put(f"/api/v1/orgs/{org}/locale", json={"locale": language}, headers=auth(owner))
    assert done.status_code == 200, done.text


def test_a_training_course_and_its_record_follow_the_organization(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    campaign, token = _campaign(client, org, owner)
    link = {"token": token}
    assert client.post("/api/v1/training/link", json=link).json()["lang"] == "en"
    choose(client, org, owner, "es")
    assert client.post("/api/v1/training/link", json=link).json()["lang"] == "es"
    _ack(client, token, "ana@example.com")
    url = f"/api/v1/orgs/{org}/training-campaigns/{campaign['id']}/close"
    assert client.post(url, headers=auth(owner)).status_code == 200
    [statement] = _statements(superuser, org, "ctl.people_awareness")
    assert "Formación «Phishing 2026». Confirmaciones de lectura: 1." in statement


def test_a_record_already_written_never_changes_its_language(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    url = f"/api/v1/orgs/{org}/policies"
    policy = client.post(url, json={"title": "Backups"}, headers=auth(owner)).json()["id"]
    first = {
        "version": "1.0",
        "approver_name": "Ana",
        "approved_on": local_today().isoformat(),
        "text_number": None,
    }
    client.post(f"{url}/{policy}/approvals", json=first, headers=auth(owner))
    before = _statements(superuser, org, "ctl.security_policies")
    choose(client, org, owner, "es")
    client.post(f"{url}/{policy}/approvals", json={**first, "version": "2.0"}, headers=auth(owner))
    after = _statements(superuser, org, "ctl.security_policies")
    assert len(before) == 1 and before[0].startswith("Policy “Backups”, version 1.0")
    assert sorted(after) == sorted([*before, *[s for s in after if "«Backups»" in s]])
    assert len(after) == 2


def test_a_policy_starts_in_the_language_of_the_organization_unless_told(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    url = f"/api/v1/orgs/{org}"

    def titles() -> tuple[str, str]:
        listed = client.get(f"{url}/policy-templates", headers=owner).json()
        body = {"template_key": "access_control"}
        made = client.post(f"{url}/policies", json=body, headers=owner).json()
        return next(t["title"] for t in listed if t["key"] == "access_control"), made["title"]

    assert titles() == ("Access control policy",) * 2
    choose(client, org, subs["owner"], "es")
    assert titles() == ("Política de control de acceso",) * 2
    english = {"template_key": "access_control", "locale": "en"}
    made = client.post(f"{url}/policies", json=english, headers=owner).json()
    assert made["title"] == "Access control policy"


def test_who_is_given_work_reads_the_notice_in_the_language_of_the_organization(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    mailer: MemoryMailer,  # noqa: F811 - the fixture
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    choose(client, org, subs["owner"], "es")
    due = (local_today() + timedelta(days=5)).isoformat()
    task = {"title": "Copias", "owner_user_id": uid(client, subs["ana"]), "due_on": due}
    Work(client, org).post(subs["owner"], "/tasks", task)
    with in_org(db_commit, org) as session:
        for event, _, _ in _assigned(superuser, org):
            handle_event(session, uuid.UUID(org), event, now=datetime.now(UTC))
    [message] = mailer.sent
    assert "te han asignado trabajo" in message.subject + message.body
    assert "Atesta te envía este aviso" in message.body


def test_the_answers_to_a_questionnaire_are_in_its_own_language(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    choose(client, org, subs["owner"], "es")
    asked = {"client": "Cliente SA", "title": "Seguridad", "questions": "Do you have insurance?"}
    url = f"/api/v1/orgs/{org}/client-questionnaires/pasted"
    made = client.post(url, json=asked | {"lang": "en"}, headers=owner)
    assert made.status_code == 201, made.text
    assert json.dumps(made.json()).count('"lang": "en"') == 1
