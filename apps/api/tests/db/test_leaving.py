"""An organization leaves (customer-experience spec, #719): what its owners are emailed while it
closes and once it is erased. Real Postgres; mail kept in memory or in files."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path

import pytest
from atesta_api.modules.identity import accounts
from atesta_api.modules.identity.api import CLOSURE_TASK
from atesta_api.modules.notifications.api import (
    MailSendError,
    MemoryMailer,
    Message,
    email_closure,
    remind_closure,
)
from atesta_api.modules.notifications.texts import day as written_day
from atesta_core.dates import local_day
from fastapi.testclient import TestClient
from sqlalchemy import URL, Connection, Engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_erasure_runner import _events, _request, _run, files, owner
from .test_members import org_with, uid
from .test_notify_daily import in_org, mailer
from .test_org_closure import _request_closure

__all__ = ["files", "mailer", "owner"]  # the fixtures


def _events_to_email(superuser: Engine, org: str) -> list[uuid.UUID]:
    with superuser.connect() as conn:
        rows = conn.scalars(
            text(
                "SELECT args->>'event_id' FROM procrastinate_jobs WHERE task_name = :t"
                " AND args->>'organization_id' = :o ORDER BY id"
            ),
            {"t": CLOSURE_TASK, "o": org},
        )
        return [uuid.UUID(event) for event in rows]


def _address(superuser: Engine, client: TestClient, sub: str) -> str:
    with superuser.connect() as conn:
        found = conn.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": uid(client, sub)})
    return str(found)


def _close(client: TestClient, org: str, sub: str) -> None:
    url = f"/api/v1/orgs/{org}/closure"
    response = client.post(url, json={"confirm_name": "Org"}, headers=auth(sub))
    assert response.status_code == 202, response.text


def _tell(db: sessionmaker[Session], org: str, event: uuid.UUID) -> bool:
    with in_org(db, org) as session:
        done = email_closure(session, uuid.UUID(org), event, now=datetime.now(UTC))
        session.commit()
    return done


def _remind(db: sessionmaker[Session], org: str, now: datetime) -> None:
    with in_org(db, org) as session:
        remind_closure(session, uuid.UUID(org), now=now)
        session.commit()


def test_owners_are_emailed_when_a_closure_starts_and_when_it_is_cancelled(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser, adm="admin")
    owner_sub = subs["owner"]
    _close(client, org, owner_sub)
    _close(client, org, owner_sub)  # a second click
    [started] = _events_to_email(superuser, org)
    for _ in range(2):  # a retried job
        assert _tell(db_commit, org, started)
    [mail] = mailer.sent
    assert (mail.to, mail.subject) == (
        _address(superuser, client, owner_sub),
        "Grulla: you have started closing Org",
    )
    assert "cancel the closure" in mail.body and f"/app/settings?org={org}" in mail.body
    assert client.delete(f"/api/v1/orgs/{org}/closure", headers=auth(owner_sub)).status_code == 204
    cancelled = _events_to_email(superuser, org)[1]
    assert _tell(db_commit, org, started)  # overtaken: says nothing more
    assert _tell(db_commit, org, cancelled)
    assert [m.subject for m in mailer.sent[1:]] == ["Grulla: the closure of Org is cancelled"]
    assert "Nothing was deleted" in mailer.sent[1].body


def test_a_closure_cancelled_before_the_email_leaves_only_the_last_word(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser)
    _close(client, org, subs["owner"])
    client.delete(f"/api/v1/orgs/{org}/closure", headers=auth(subs["owner"]))
    for event in _events_to_email(superuser, org):
        assert _tell(db_commit, org, event)
    assert [m.subject for m in mailer.sent] == ["Grulla: the closure of Org is cancelled"]


def test_when_mail_is_down_the_email_is_owed(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    mailer: MemoryMailer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, subs = org_with(client, superuser)
    _close(client, org, subs["owner"])
    [event] = _events_to_email(superuser, org)
    monkeypatch.setattr("time.sleep", lambda _: None)

    def down(_: Message) -> str:
        raise MailSendError("Throttled", retry=True)

    with monkeypatch.context() as patched:
        patched.setattr(mailer, "send", down)
        assert _tell(db_commit, org, event) is False
    assert _tell(db_commit, org, event) is True
    assert len(mailer.sent) == 1


def test_owners_are_reminded_a_week_and_a_day_before_the_erasure(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, _ = org_with(client, superuser, adm="admin")
    _request_closure(superuser, org, days_ago=0)
    asked = datetime.now(UTC)
    sent = []
    for day in range(31):  # the daily job, every morning of the closure
        before = len(mailer.sent)
        _remind(db_commit, org, asked + timedelta(days=day))
        sent += [(day, m.subject.split(" is deleted")[0]) for m in mailer.sent[before:]]
    assert sent == [(23, "Grulla: Org"), (29, "Grulla: last notice, Org")]


def test_a_reminder_missed_on_its_day_goes_on_the_next_and_none_once_cancelled(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser)
    _request_closure(superuser, org, days_ago=25)
    _remind(db_commit, org, datetime.now(UTC))
    assert len(mailer.sent) == 1
    client.delete(f"/api/v1/orgs/{org}/closure", headers=auth(subs["owner"]))
    _remind(db_commit, org, datetime.now(UTC) + timedelta(days=4))
    assert len(mailer.sent) == 1


# --- the certificate -------------------------------------------------------------------------


def _mails(directory: Path) -> list[EmailMessage]:
    found = [
        message_from_bytes(p.read_bytes(), policy=policy.default) for p in directory.glob("*.eml")
    ]
    return [m for m in found if isinstance(m, EmailMessage)]


def _waiting(superuser: Engine, request: uuid.UUID) -> list[str] | None:
    with superuser.connect() as conn:
        found = conn.scalar(
            text("SELECT recipients FROM erasure_certificates WHERE request_id = :r"),
            {"r": request},
        )
    return None if found is None else list(found)


def _erased(
    client: TestClient, superuser: Engine, database: URL, monkeypatch: pytest.MonkeyPatch
) -> tuple[uuid.UUID, set[str]]:
    """An organization with two owners, its rows erased a day ago; mail is not set up yet."""
    org, subs = org_with(client, superuser, second="owner", adm="admin")
    owners = {_address(superuser, client, subs[k]) for k in ("owner", "second")}
    _request_closure(superuser, org, days_ago=31)
    request = _request(superuser, uuid.UUID(org))
    assert _run(monkeypatch, database, "--request", str(request), "--execute") == 0
    assert set(_waiting(superuser, request) or []) == owners
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE erasure_receipts SET erased_at = now() - interval '25 hours'"
                " WHERE organization_id = :o"
            ),
            {"o": org},
        )
    return request, owners


def test_each_owner_gets_a_certificate_and_their_address_is_forgotten(
    client: TestClient,
    superuser: Engine,
    database: URL,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    request, owners = _erased(client, superuser, database, monkeypatch)
    monkeypatch.setenv("ATESTA_MAIL_DIR", str(tmp_path / "mail"))
    monkeypatch.setenv("ATESTA_MAIL_FROM", "avisos@example.com")
    monkeypatch.delenv("ATESTA_WEB_BASE_URL", raising=False)
    capsys.readouterr()
    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    mails = [m for m in _mails(tmp_path / "mail") if m["To"] in owners]
    assert {m["To"] for m in mails} == owners and len(mails) == 2
    body = mails[0].get_content()
    with superuser.connect() as conn:
        receipt = conn.scalar(
            text("SELECT receipt_id FROM erasure_requests WHERE id = :r"), {"r": request}
        )
    assert mails[0]["Subject"] == "Certificate of erasure of Org"
    assert f"Receipt number: {receipt}" in body
    assert "Records deleted: " in body and "Files deleted, with every version: 0" in body
    assert "nothing is left in the service: " in body
    assert "copies of the database made before the deletion" in " ".join(body.split())  # (#877)
    assert _waiting(superuser, request) is None
    output = capsys.readouterr().out
    assert not any(address in output for address in owners)  # rule 2
    assert _run(monkeypatch, database, "--pending", "--execute") == 0  # and only once
    assert len([m for m in _mails(tmp_path / "mail") if m["To"] in owners]) == 2


def test_a_certificate_waits_until_the_accounts_of_the_organization_are_deleted(
    client: TestClient,
    superuser: Engine,
    database: URL,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """It says that nothing is left in the service (#880)."""
    org, subs = org_with(client, superuser, second="owner")
    owners = {_address(superuser, client, subs[k]) for k in ("owner", "second")}
    # Its only person also belongs elsewhere, so this one leaves no account to delete.
    other, others = org_with(client, superuser)
    client.post("/api/v1/orgs", json={"name": "Kept"}, headers=auth(others["owner"]))

    refused = {subs["second"]}

    class SignIn:
        def delete(self, subject: str) -> None:
            if subject in refused:
                raise ConnectionError

    monkeypatch.setattr("atesta_api.ops.erase.sign_in_accounts_from_env", SignIn)
    waits, free = (_request(superuser, uuid.UUID(o)) for o in (org, other))
    for closed in (org, other):
        _request_closure(superuser, closed, days_ago=31)
    for request in (waits, free):
        assert _run(monkeypatch, database, "--request", str(request), "--execute") in (0, 1)
    with superuser.begin() as conn:  # a day later
        conn.execute(
            text(
                "UPDATE users SET deletion_requested_at = deletion_requested_at"
                " - interval '25 hours' WHERE cognito_sub = :s"
            ),
            {"s": subs["second"]},
        )
        conn.execute(
            text(
                "UPDATE erasure_receipts SET erased_at = erased_at - interval '25 hours'"
                " WHERE organization_id IN (:o, :p)"
            ),
            {"o": org, "p": other},
        )
    monkeypatch.setenv("ATESTA_MAIL_DIR", str(tmp_path / "mail"))
    monkeypatch.setenv("ATESTA_MAIL_FROM", "avisos@example.com")
    assert _run(monkeypatch, database, "--pending", "--execute") == 1
    assert _waiting(superuser, free) is None  # one organization never holds back another
    assert set(_waiting(superuser, waits) or []) == owners
    assert not [m for m in _mails(tmp_path / "mail") if m["To"] in owners]
    with superuser.begin() as conn:  # the files were confirmed gone long before the account
        files_gone = conn.scalar(
            text(
                "UPDATE erasure_requests SET executed_at = now() - interval '9 days' WHERE id = :r"
                " RETURNING executed_at"
            ),
            {"r": waits},
        )
    refused.clear()
    assert _run(monkeypatch, database, "--pending", "--execute") == 0
    assert _waiting(superuser, waits) is None
    sent = [m for m in _mails(tmp_path / "mail") if m["To"] in owners]
    assert {m["To"] for m in sent} == owners
    assert (
        written_day(local_day(files_gone)) not in sent[0].get_content()
    )  # nor certified


def test_an_account_that_cannot_be_deleted_keeps_no_address_past_its_time(
    client: TestClient,
    superuser: Engine,
    database: URL,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Down:
        def delete(self, subject: str) -> None:
            raise ConnectionError

    org, _ = org_with(client, superuser)
    _request_closure(superuser, org, days_ago=31)
    request = _request(superuser, uuid.UUID(org))
    monkeypatch.setattr("atesta_api.ops.erase.sign_in_accounts_from_env", Down)
    assert _run(monkeypatch, database, "--request", str(request), "--execute") == 1
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE erasure_requests SET executed_at = now() - interval '31 days' WHERE id = :r"
            ),
            {"r": request},
        )
    assert _run(monkeypatch, database, "--pending", "--execute") == 1
    assert _waiting(superuser, request) is None
    monkeypatch.setattr("atesta_api.ops.erase.sign_in_accounts_from_env", accounts.NoAccounts)
    assert _run(monkeypatch, database, "--pending", "--execute") == 0  # and leaves none behind


def test_a_certificate_waits_while_mail_is_down_and_its_addresses_expire(
    client: TestClient,
    superuser: Engine,
    database: URL,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    request, owners = _erased(client, superuser, database, monkeypatch)
    assert _run(monkeypatch, database, "--pending", "--execute") == 0  # mail is not set up
    assert set(_waiting(superuser, request) or []) == owners
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE erasure_requests SET executed_at = now() - interval '31 days' WHERE id = :r"
            ),
            {"r": request},
        )
    capsys.readouterr()
    assert _run(monkeypatch, database, "--pending", "--execute") == 1  # lost, so the alarm says it
    assert _waiting(superuser, request) is None
    [event] = [e for e in _events(capsys.readouterr().out) if e["event"] == "erasure.certificates"]
    assert json.dumps(event).count("@") == 0 and event["expired"] == 1


@pytest.mark.parametrize("role", ["atesta_app", "atesta_operator"])
def test_no_service_role_reads_who_awaits_a_certificate(owner: Connection, role: str) -> None:
    owner.exec_driver_sql(f"SET LOCAL ROLE {role}")
    with pytest.raises(ProgrammingError, match="permission denied"):
        owner.execute(text("SELECT recipients FROM erasure_certificates"))
