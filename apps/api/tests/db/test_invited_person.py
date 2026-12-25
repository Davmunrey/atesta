"""Invitations by email, and the person who finds theirs without the link (customer-experience
spec, #716), on real PostgreSQL with RLS."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.identity import invitations
from atesta_api.modules.identity.api import enter_user_context
from atesta_api.modules.identity.models import Invitation
from atesta_api.modules.notifications.api import (
    INVITATION_TASK,
    MailSendError,
    MemoryMailer,
    configure_mail,
    mail_config,
    send_invitation,
)
from atesta_api.modules.notifications.invitations import plain_name
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import FakeProvider, app, auth, new_sub
from .test_invitations import accept, invite, token_of
from .test_members import org_with, uid
from .test_notify_events import in_org
from .test_notify_events import mailer as mailer

NOW = datetime.now(UTC)


@pytest.fixture(autouse=True)
def mail_is_on() -> Iterator[None]:
    app.state.notification_tokens = object()
    yield
    app.state.notification_tokens = None


def offers(client: TestClient, sub: str) -> list[dict[str, Any]]:
    response = client.get("/api/v1/me/invitations", headers=auth(sub))
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()
    return found


def take(client: TestClient, sub: str, invitation: str) -> tuple[int, str]:
    response = client.post(f"/api/v1/me/invitations/{invitation}/accept", headers=auth(sub))
    body = response.json()
    return response.status_code, body.get("role") or body["detail"]["code"]


def guest_of(client: TestClient) -> tuple[str, str]:
    """A person who has signed in once, and their address."""
    sub = new_sub()
    return sub, str(client.get("/api/v1/me", headers=auth(sub)).json()["email"])


def test_the_invited_person_finds_it_and_accepts_without_the_link(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    name = client.patch(
        "/api/v1/me", json={"display_name": " Marta  Ejemplo "}, headers=auth(subs["owner"])
    )
    assert name.json() == {"display_name": "Marta Ejemplo"}
    sub, email = guest_of(client)
    made = invite(client, org, subs["owner"], email.upper())
    assert made["by_email"] is True
    invite(client, org, subs["owner"], "otra@example.com")
    assert offers(client, sub) == [
        {
            "id": made["id"],
            "organization_name": "Org",
            "invited_by": "Marta Ejemplo",
            "role": "member",
            "access_expires_on": None,
        }
    ]
    stranger, _ = guest_of(client)
    assert offers(client, stranger) == []
    assert take(client, stranger, made["id"]) == (404, "identity.invitation_invalid")
    assert take(client, sub, made["id"]) == (200, "member")
    assert offers(client, sub) == []
    assert take(client, sub, made["id"]) == (404, "identity.invitation_invalid")
    assert accept(client, sub, token_of(made["accept_link"]))[0] == 410


def test_only_a_verified_address_finds_it(
    client: TestClient, superuser: Engine, provider: FakeProvider, app_engine: Engine
) -> None:
    org, subs = org_with(client, superuser)
    sub, email = guest_of(client)
    made = invite(client, org, subs["owner"], email)
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE users SET email_verified = false WHERE cognito_sub = :s"), {"s": sub}
        )
    # The policy itself, before any code of ours: an unverified address reads nothing.
    with Session(app_engine) as session:
        with superuser.connect() as conn:
            user_id = conn.execute(
                text("SELECT id FROM users WHERE cognito_sub = :s"), {"s": sub}
            ).scalar_one()
        enter_user_context(session, sub, user_id)
        assert session.scalars(select(Invitation.id)).all() == []
        session.rollback()
        with superuser.begin() as conn:
            conn.execute(
                text("UPDATE users SET email_verified = true WHERE id = :u"), {"u": user_id}
            )
        enter_user_context(session, sub, user_id)
        assert session.scalars(select(Invitation.id)).all() == [uuid.UUID(made["id"])]


def test_what_no_longer_holds_is_not_offered(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, adm="admin")
    sub, email = guest_of(client)
    made = invite(client, org, subs["adm"], email)
    link = {"token": token_of(made["accept_link"])}
    assert client.post("/api/v1/invitations/link", json=link).status_code == 200
    adm = uid(client, subs["adm"])
    client.delete(f"/api/v1/orgs/{org}/members/{adm}", headers=auth(subs["owner"]))
    assert offers(client, sub) == []  # whoever invited them left
    assert client.post("/api/v1/invitations/link", json=link).status_code == 410


def test_a_link_says_what_it_offers_before_signing_in(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    made = invite(client, org, subs["owner"], "lucia@example.com")
    url = "/api/v1/invitations/link"
    offer = client.post(url, json={"token": token_of(made["accept_link"])}).json()
    assert (offer["organization_name"], offer["role"]) == ("Org", "member")
    assert offer["sent_to"] == "l***@example.com"  # enough to choose the account, never all of it
    assert client.post(url, json={"token": "x" * 43}).status_code == 404
    assert client.post(url + "?token=x", json={"token": "x" * 43}).status_code == 400


def test_the_email_goes_once_and_holds_no_secret(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    mailer: MemoryMailer,
) -> None:
    org, subs = org_with(client, superuser)
    made = invite(client, org, subs["owner"], "lucia@example.com")
    with superuser.connect() as conn:
        queued = text(
            "SELECT task_name, args FROM procrastinate_jobs WHERE args->>'invitation_id' = :i"
        )
        [(task, args)] = conn.execute(queued, {"i": made["id"]}).all()
    assert task == INVITATION_TASK == invitations.EMAIL_TASK
    assert set(args) == {"organization_id", "invitation_id"}
    key = uuid.UUID(org), uuid.UUID(made["id"])
    with in_org(db_commit, org) as session:
        assert send_invitation(session, *key, now=NOW)
        assert not send_invitation(session, *key, now=NOW)
        session.commit()
    [mail] = mailer.sent
    assert (mail.to, mail.subject) == ("lucia@example.com", "You are invited to Org on Grulla")
    assert "https://app.example.com/app and sign in with lucia@example.com" in mail.body
    assert token_of(made["accept_link"]) not in mail.body and "invite#" not in mail.body
    listed = client.get(f"/api/v1/orgs/{org}/invitations", headers=auth(subs["owner"])).json()
    assert listed[0]["emailed_at"] is not None


def test_a_chosen_name_cannot_carry_a_link_to_a_stranger(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser)
    name = {"display_name": "Cobra en https://evil.example/@x"}
    client.patch("/api/v1/me", json=name, headers=auth(subs["owner"]))
    made = invite(client, org, subs["owner"], "lucia@example.com")
    with in_org(db_commit, org) as session:
        assert send_invitation(session, uuid.UUID(org), uuid.UUID(made["id"]), now=NOW)
        session.commit()
    assert "evil" not in mailer.sent[0].body
    assert f"{subs['owner']}@example.com" in mailer.sent[0].body


def test_a_revoked_one_is_not_sent_and_an_outage_is_tried_again(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser)
    gone, kept = (invite(client, org, subs["owner"], f"{n}@example.com") for n in ("a", "b"))
    client.delete(f"/api/v1/orgs/{org}/invitations/{gone['id']}", headers=auth(subs["owner"]))

    class Down:
        def send(self, message: object) -> str:
            raise MailSendError("Throttling", retry=True)

    config = mail_config()
    assert config is not None
    with in_org(db_commit, org) as session:
        assert not send_invitation(session, uuid.UUID(org), uuid.UUID(gone["id"]), now=NOW)
        configure_mail(type(config)(Down(), config.sender_address, config.web_base_url, None))
        with pytest.raises(MailSendError):
            send_invitation(session, uuid.UUID(org), uuid.UUID(kept["id"]), now=NOW)
        session.rollback()
    configure_mail(config)
    with in_org(db_commit, org) as session:
        assert send_invitation(session, uuid.UUID(org), uuid.UUID(kept["id"]), now=NOW)
    assert [m.to for m in mailer.sent] == ["b@example.com"]


def test_past_the_days_limit_only_the_link_is_left(
    client: TestClient, superuser: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(invitations, "EMAILS_A_DAY", 1)
    org, subs = org_with(client, superuser)
    made = [invite(client, org, subs["owner"], f"{n}@example.com")["by_email"] for n in "ab"]
    assert made == [True, False]
    with superuser.begin() as conn:
        old = {"at": NOW - timedelta(days=2), "o": org}
        conn.execute(
            text("UPDATE invitations SET created_at = :at WHERE organization_id = :o"), old
        )
    assert invite(client, org, subs["owner"], "c@example.com")["by_email"] is True


def test_without_mail_it_promises_no_email(client: TestClient, superuser: Engine) -> None:
    app.state.notification_tokens = None
    org, subs = org_with(client, superuser)
    made = invite(client, org, subs["owner"], "a@example.com")
    assert made["by_email"] is False and made["accept_link"]


def test_a_name_that_reads_as_a_link_is_left_out() -> None:
    assert plain_name("Construcciones  Ejemplo, S.L.") == "Construcciones Ejemplo, S.L."
    for bad in ("Gana en premio.example", "https://x", "a@b", "x" * 81):
        assert plain_name(bad) is None


def test_a_name_is_one_line_and_empty_goes_back_to_the_email(client: TestClient) -> None:
    me = auth(new_sub())
    put = lambda v: client.patch("/api/v1/me", json={"display_name": v}, headers=me)  # noqa: E731
    assert put("Ana\nEjemplo").json() == {"display_name": "Ana Ejemplo"}
    assert client.get("/api/v1/me", headers=me).json()["display_name"] == "Ana Ejemplo"
    assert put("Ana\x07").status_code == put("x" * 101).status_code == 422
    assert put(" ").json() == {"display_name": None}
