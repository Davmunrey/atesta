"""Notices during a mail outage (notifications spec, "Mail outages").

A notice that mail could not take stays queued, and its job runs again later for whoever is still
missing it. A refusal, or an answer that was lost, is final: trying again could send it twice.
"""

import dataclasses
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from atesta_api.modules.notifications.api import (
    DueItem,
    LawNotice,
    MailConfig,
    MailSendError,
    MemoryMailer,
    Message,
    UnsubscribeTokens,
    configure_mail,
    handle_event,
    retry_daily_mail,
    send_clock_notices,
    send_due_digest,
    send_law_notices,
)
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .test_members import org_with
from .test_notify_events import clocks, event, in_org


class Flaky(MemoryMailer):
    """Answers as a throttled provider while `down`."""

    down = True
    asked = 0

    def send(self, message: Message) -> str:
        self.asked += 1
        if self.down:
            raise MailSendError("ServiceUnavailable", retry=True)
        return super().send(message)


@pytest.fixture
def flaky(monkeypatch: pytest.MonkeyPatch) -> Iterator[Flaky]:
    monkeypatch.setattr("atesta_api.modules.notifications.send.time.sleep", lambda _: None)
    mailer = Flaky()
    tokens = UnsubscribeTokens(bytes(range(32)))
    configure_mail(MailConfig(mailer, "avisos@example.com", "https://app.example.com", tokens))
    yield mailer
    configure_mail(None)


def retries(superuser: Engine, org: str) -> list[tuple[str, float]]:
    """(task, minutes from now) of each retry waiting for the organization."""
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT task_name, extract(epoch FROM scheduled_at - now()) / 60 AS minutes"
                " FROM procrastinate_jobs WHERE status = 'todo' AND queueing_lock LIKE 'retry:%'"
                " AND args->>'organization_id' = :o ORDER BY id"
            ),
            {"o": org},
        )
        return [(r.task_name, float(r.minutes)) for r in rows]


def statuses(superuser: Engine, org: str) -> list[str]:
    with superuser.connect() as conn:
        return list(
            conn.execute(
                text(
                    "SELECT status FROM notification_deliveries WHERE organization_id = :o"
                    " ORDER BY status"
                ),
                {"o": org},
            ).scalars()
        )


def test_an_alert_goes_out_once_mail_is_back_and_once_to_each_person(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], flaky: Flaky
) -> None:
    org, _ = org_with(client, superuser, adm="admin")
    with in_org(db_commit, org) as session:
        revoked = event(session, org, "connection.revoked")
        session.commit()

    def job() -> None:
        with in_org(db_commit, org) as session:
            handle_event(session, uuid.UUID(org), revoked, now=datetime.now(UTC))
            session.commit()

    job()
    assert (flaky.sent, statuses(superuser, org)) == ([], ["queued", "queued"])
    job()  # still down: one retry waits, never two
    [(task, minutes)] = retries(superuser, org)
    assert task == "atesta:notify_event" and 4 < minutes <= 5
    flaky.down = False
    job()
    job()
    assert len(flaky.sent) == 2 and len({m.to for m in flaky.sent}) == 2
    assert statuses(superuser, org) == ["sent", "sent"]


def test_the_wait_grows_with_the_outage(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], flaky: Flaky
) -> None:
    org, _ = org_with(client, superuser)
    with in_org(db_commit, org) as session:
        problem = event(session, org, "scan.failed", trigger="scheduled")
        two_hours_in = datetime.now(UTC) + timedelta(hours=2)
        handle_event(session, uuid.UUID(org), problem, now=two_hours_in)
        session.commit()
    [(_, minutes)] = retries(superuser, org)
    assert 118 < minutes <= 121


def test_a_day_later_the_notice_is_failed_and_no_retry_waits(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], flaky: Flaky
) -> None:
    org, _ = org_with(client, superuser)
    with in_org(db_commit, org) as session:
        revoked = event(session, org, "connection.revoked")
        handle_event(session, uuid.UUID(org), revoked, now=datetime.now(UTC))
        session.commit()
    with superuser.begin() as conn:
        # Delivery rows are fixed once written: the trigger is off only to backdate this one.
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(
            text(
                "UPDATE notification_deliveries SET created_at = now() - interval '25 hours'"
                " WHERE organization_id = :o"
            ),
            {"o": org},
        )
        conn.execute(
            text("DELETE FROM procrastinate_jobs WHERE args->>'organization_id' = :o"), {"o": org}
        )
    with in_org(db_commit, org) as session:
        handle_event(session, uuid.UUID(org), revoked, now=datetime.now(UTC))
        session.commit()
    assert (statuses(superuser, org), retries(superuser, org)) == (["failed"], [])


def test_a_clock_met_during_the_outage_sends_nothing_late(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], flaky: Flaky
) -> None:
    org, _ = org_with(client, superuser)
    due = datetime.now(UTC) + timedelta(hours=20)
    running = clocks(due, "running")
    met = dataclasses.replace(running, clocks=clocks(due, "met").clocks)
    with in_org(db_commit, org) as session:
        send_clock_notices(session, uuid.UUID(org), running, now=datetime.now(UTC))
        session.commit()
    assert [task for task, _ in retries(superuser, org)] == ["atesta:notify_clock"]
    flaky.down = False
    with in_org(db_commit, org) as session:
        send_clock_notices(session, uuid.UUID(org), met, now=datetime.now(UTC))
        assert flaky.sent == []
        send_clock_notices(session, uuid.UUID(org), running, now=datetime.now(UTC))
        session.commit()
    assert len(flaky.sent) == 1


@pytest.mark.parametrize(
    ("hour_utc", "retried"),
    [(7, ["atesta:retry_daily_mail"]), (22, [])],
    ids=["morning", "near midnight"],
)
def test_the_daily_digest_is_retried_the_same_day_only(  # noqa: PLR0913 - fixtures and one case
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    flaky: Flaky,
    hour_utc: int,
    retried: list[str],
) -> None:
    org, _ = org_with(client, superuser)
    # Late on a winter day in Madrid: 22:58 UTC is 23:58, and five minutes later is tomorrow.
    now = datetime(2026, 12, 1, hour_utc, 58, tzinfo=UTC)
    item = DueItem("policy_review", "Copias", None, now.date() + timedelta(days=7), None, "/app")
    with in_org(db_commit, org) as session:
        send_due_digest(session, uuid.UUID(org), [item], now=now)
        retry_daily_mail(session, uuid.UUID(org), now=now)
        session.commit()
    assert [task for task, _ in retries(superuser, org)] == retried


def test_an_amendment_is_owed_until_someone_reviews_it(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    flaky: Flaky,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Still true days later, so no 24-hour limit; the same day it is retried like the digest."""
    org, _ = org_with(client, superuser)
    morning = datetime(2026, 12, 1, 7, 58, tzinfo=UTC)
    notice = LawNotice(uuid.uuid4(), "Ley sintética", "Ley que modifica", morning.date())

    def send() -> None:
        with in_org(db_commit, org) as session:
            send_law_notices(session, uuid.UUID(org), [notice], now=morning)
            retry_daily_mail(session, uuid.UUID(org), now=morning, amendments=[notice.id])
            session.commit()

    send()
    assert [task for task, _ in retries(superuser, org)] == ["atesta:retry_daily_mail"]
    monkeypatch.setattr("atesta_api.modules.notifications.deliveries.GIVE_UP_AFTER", timedelta(0))
    send()  # still down
    flaky.down = False
    send()
    send()
    assert len(flaky.sent) == 1


def test_an_incident_clock_is_tried_again_within_the_hour(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], flaky: Flaky
) -> None:
    """A warning before the deadline is owed for three hours: a longer wait would miss it."""
    org, _ = org_with(client, superuser)
    running = clocks(datetime.now(UTC) + timedelta(hours=48), "running")
    with in_org(db_commit, org) as session:
        later = datetime.now(UTC) + timedelta(hours=18)
        send_clock_notices(session, uuid.UUID(org), running, now=later)
        session.commit()
    [(_, minutes)] = retries(superuser, org)
    assert 58 < minutes <= 60


def test_a_retry_asks_mail_once_so_an_outage_does_not_hold_the_worker(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], flaky: Flaky
) -> None:
    org, _ = org_with(client, superuser)
    with in_org(db_commit, org) as session:
        revoked = event(session, org, "connection.revoked")
        session.commit()
    asked = []
    for _ in range(2):
        flaky.asked = 0
        with in_org(db_commit, org) as session:
            handle_event(session, uuid.UUID(org), revoked, now=datetime.now(UTC))
            session.commit()
        asked.append(flaky.asked)
    assert asked == [5, 1]
