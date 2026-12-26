"""What anyone who works there reports, without an account (employee-training spec)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atesta_api.main import app
from atesta_api.modules.compliance import employee_reports
from atesta_api.modules.notifications.api import (
    MailConfig,
    MemoryMailer,
    SealedLinks,
    UnsubscribeTokens,
    configure_mail,
    handle_event,
)
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with
from .test_notify_events import in_org
from .test_rbac import _add as add_member
from .test_rbac import _future

KEY = bytes(range(32))
LINKS = SealedLinks(KEY)


@pytest.fixture(autouse=True)
def links() -> Iterator[None]:
    app.state.sealed_links = LINKS
    yield
    app.state.sealed_links = None


def _open(client: TestClient, org: str, sub: str) -> str:
    made = client.post(f"/api/v1/orgs/{org}/employee-reports/link", headers=auth(sub))
    assert made.status_code == 201, made.text
    prefix = "https://app.example.com/report#token="
    assert made.json()["url"].startswith(prefix)
    return str(made.json()["url"]).removeprefix(prefix)


def _send(client: TestClient, token: str, **body: Any) -> Any:
    wanted = {
        "token": token,
        "what": "A strange email\nasked for my password",
        "noticed_at": datetime.now(UTC).isoformat(),
        **body,
    }
    return client.post("/api/v1/employee-reports", json=wanted)


def _list(client: TestClient, org: str, sub: str) -> Any:
    return client.get(f"/api/v1/orgs/{org}/employee-reports", headers=auth(sub)).json()


def _code(response: Any) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


def test_a_report_becomes_an_incident_once(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, member="member")
    subs["auditor"] = add_member(superuser, client, org, "auditor", _future())
    assert _list(client, org, subs["owner"])["link"] == {"url": None, "available": True}
    token = _open(client, org, subs["owner"])
    page = client.post("/api/v1/employee-reports/link", json={"token": token})
    assert page.json() == {"lang": "en", "organization": "Org"}
    assert _send(client, token, name="Ana", contact="ext. 12").status_code == 201

    seen = _list(client, org, subs["member"])
    assert seen["waiting"] == 1
    [report] = seen["reports"]
    assert (report["name"], report["contact"], report["decision"]) == ("Ana", "ext. 12", None)
    url = f"/api/v1/orgs/{org}/employee-reports"
    assert client.get(url, headers=auth(subs["auditor"])).status_code == 403

    due = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(subs["member"])).json()
    assert [(d["title"], d["id"]) for d in due if d["kind"] == "employee_report"] == [
        ("1", report["id"])
    ]
    for_auditor = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(subs["auditor"]))
    assert all(d["kind"] != "employee_report" for d in for_auditor.json())

    incident = {
        "title": "Phishing",
        "aware_at": report["received_at"],
        "significant": False,
        "personal_data": False,
    }
    made = client.post(
        f"{url}/{report['id']}/incident", json=incident, headers=auth(subs["member"])
    )
    assert made.status_code == 201, made.text
    again = client.post(
        f"{url}/{report['id']}/dismissal", json={"note": "x"}, headers=auth(subs["member"])
    )
    assert _code(again) == (409, "compliance.report_decided")
    after = _list(client, org, subs["member"])
    assert after["waiting"] == 0
    assert after["reports"][0]["decision"]["incident_id"] == made.json()["id"]
    assert events(superuser, org, "employee_report.received") == 1
    assert events(superuser, org, "employee_report.became_incident") == 1
    with superuser.connect() as conn:  # rule 2: never their words
        said = conn.execute(
            text("SELECT string_agg(metadata::text, '') FROM audit_events"
                 " WHERE organization_id = :o"),
            {"o": org},
        ).scalar_one()  # fmt: skip
    assert "strange" not in said and "Ana" not in said


def test_a_report_is_dismissed_with_a_reason(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    token = _open(client, org, subs["owner"])
    _send(client, token)
    [report] = _list(client, org, subs["owner"])["reports"]
    url = f"/api/v1/orgs/{org}/employee-reports/{report['id']}/dismissal"
    assert client.post(url, json={"note": " "}, headers=auth(subs["owner"])).status_code == 422
    assert client.post(url, json={"note": "A test"}, headers=auth(subs["owner"])).status_code == 201
    decision = _list(client, org, subs["owner"])["reports"][0]["decision"]
    assert (decision["note"], decision["incident_id"]) == ("A test", None)
    missing = f"/api/v1/orgs/{org}/employee-reports/{uuid.uuid4()}/dismissal"
    absent = client.post(missing, json={"note": "x"}, headers=auth(subs["owner"]))
    assert _code(absent) == (404, "compliance.report_not_found")


def test_a_replaced_or_closed_link_stops_at_once(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, member="member")
    url = f"/api/v1/orgs/{org}/employee-reports/link"
    assert client.post(url, headers=auth(subs["member"])).status_code == 403
    first = _open(client, org, subs["owner"])
    second = _open(client, org, subs["owner"])
    assert _code(_send(client, first)) == (404, "compliance.report_link_invalid")
    assert _send(client, second).status_code == 201
    assert client.delete(url, headers=auth(subs["owner"])).status_code == 204
    assert _code(_send(client, second)) == (404, "compliance.report_link_invalid")
    assert _code(_send(client, "x" * 80)) == (404, "compliance.report_link_invalid")
    assert events(superuser, org, "employee_report.link_closed") == 1


def test_what_the_public_form_refuses(
    client: TestClient, superuser: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser)
    token = _open(client, org, subs["owner"])
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    assert _send(client, token, what="  ").status_code == 422
    assert _send(client, token, what="x" * 4001).status_code == 422
    assert _send(client, token, noticed_at=tomorrow).status_code == 422
    assert _send(client, token, noticed_at="0001-01-01T00:00:00+14:00").status_code == 422
    monkeypatch.setattr(employee_reports, "MAX_WAITING", 1)
    assert _send(client, token).status_code == 201
    assert _code(_send(client, token)) == (409, "compliance.report_full")
    app.state.sealed_links = None
    assert _code(_send(client, token)) == (503, "compliance.links_unavailable")


def test_owners_and_admins_get_one_email_an_hour_without_the_text(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    mailer = MemoryMailer()
    base = "https://app.example.com"
    configure_mail(MailConfig(mailer, "avisos@example.com", base, UnsubscribeTokens(KEY), LINKS))
    try:
        org, subs = org_with(client, superuser, member="member")
        token = _open(client, org, subs["owner"])
        _send(client, token)
        _send(client, token)
        with superuser.connect() as conn:
            queued = conn.execute(
                text("SELECT id FROM audit_events WHERE organization_id = :o"
                     " AND action = 'employee_report.received'"),
                {"o": org},
            ).scalars().all()  # fmt: skip
        for event in queued:
            with in_org(db_commit, org) as session:
                handle_event(session, uuid.UUID(org), event, now=datetime.now(UTC))
                session.commit()
    finally:
        configure_mail(None)
    [message] = mailer.sent
    assert "strange" not in message.body
    assert f"/app/incidents?org={org}" in message.body


def test_what_someone_without_an_account_sends_is_read_up_to_64_kib(client: TestClient) -> None:
    for path in (
        "training/link",
        "training/acknowledge",
        "employee-reports/link",
        "employee-reports",
    ):
        big = client.post(f"/api/v1/{path}", json={"token": "t" * 80, "what": "x" * 65_536})
        assert big.status_code == 413, path
