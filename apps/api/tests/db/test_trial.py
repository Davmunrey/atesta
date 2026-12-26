"""The end of the trial (customer-experience spec, #720): 7 more days, once, and two emails."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from atesta_api.modules.identity.api import trial
from atesta_api.modules.notifications.api import MemoryMailer, remind_trial
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with
from .test_notify_daily import in_org, mailer

__all__ = ["mailer"]  # the fixture


def ends_in(superuser: Engine, org: str, days: float) -> None:
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE organizations SET created_at = now() - interval '90 days',"
                " trial_ends_at = now() + make_interval(secs => :s) WHERE id = :o"
            ),
            {"o": org, "s": days * 86400},
        )


def extend(client: TestClient, org: str, sub: str) -> tuple[int, str | None]:
    response = client.post(f"/api/v1/orgs/{org}/trial/extension", headers=auth(sub))
    code = response.json()["detail"]["code"] if response.status_code >= 400 else None
    return response.status_code, code


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (4, (409, "identity.trial_extension_closed")),
        (2.9, (200, None)),
        (-29, (200, None)),
        (-31, (409, "identity.trial_extension_closed")),
    ],
)
def test_the_extension_is_open_from_3_days_before_until_30_after(
    client: TestClient, superuser: Engine, days: float, expected: tuple[int, str | None]
) -> None:
    org, subs = org_with(client, superuser)
    ends_in(superuser, org, days)
    offered = client.get(f"/api/v1/orgs/{org}/trial", headers=auth(subs["owner"])).json()
    assert offered["extendable"] is (expected[0] == 200)
    assert extend(client, org, subs["owner"]) == expected


@pytest.mark.parametrize("days", [2, -20])
def test_an_owner_adds_seven_days_once(client: TestClient, superuser: Engine, days: int) -> None:
    org, subs = org_with(client, superuser, adm="admin")
    ends_in(superuser, org, days)
    assert extend(client, org, subs["adm"])[0] == 403
    assert extend(client, org, subs["owner"]) == (200, None)
    after = client.get(f"/api/v1/orgs/{org}/trial", headers=auth(subs["adm"])).json()
    left = datetime.fromisoformat(after["ends_at"]) - datetime.now(UTC)
    # From the end while it runs; from today once it has ended.
    assert abs(left - timedelta(days=max(days, 0) + 7)) < timedelta(minutes=1)
    assert (after["ended"], after["extended"], after["extendable"]) == (False, True, False)
    assert extend(client, org, subs["owner"]) == (409, "identity.trial_already_extended")
    assert events(superuser, org, "organization.trial_extended") == 1
    write = client.put(
        f"/api/v1/orgs/{org}/locale", json={"locale": "en"}, headers=auth(subs["owner"])
    )
    assert write.status_code == 200, write.text


def test_an_organization_with_a_plan_has_no_trial_to_extend(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    ends_in(superuser, org, 1)
    with superuser.begin() as conn:
        conn.execute(
            text("INSERT INTO subscriptions (organization_id, plan) VALUES (:o, 'from_20_to_49')"),
            {"o": org},
        )
    assert extend(client, org, subs["owner"]) == (409, "identity.trial_extension_closed")


def _morning(db: sessionmaker[Session], org: str, now: datetime) -> None:
    with in_org(db, org) as session:
        remind_trial(session, UUID(org), now=now)
        session.commit()


def test_owners_and_admins_are_told_3_days_before_and_once_it_ended(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, _ = org_with(client, superuser, adm="admin", mem="member")
    real = datetime.now(UTC)
    now = real.replace(hour=7, minute=0)  # when the job runs; near midnight the end is a day later
    ends_in(superuser, org, 10.01 + (now - real) / timedelta(days=1))
    told = []
    for day in range(30):
        before = len(mailer.sent)
        _morning(db_commit, org, now + timedelta(days=day))
        told += [(day, m.subject.split(" ends on")[0]) for m in mailer.sent[before:]]
    assert told == [(7, "Grulla: Org's trial")] * 2 + [(11, "Grulla: Org's trial has ended")] * 2
    first, last = mailer.sent[0].body, mailer.sent[-1].body
    assert "add 7 days" in first and "nothing is deleted" in first and "read-only" in last


def test_an_extension_is_announced_again_without_offering_another(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser)
    ends_in(superuser, org, 1)
    now = datetime.now(UTC)
    _morning(db_commit, org, now)
    assert extend(client, org, subs["owner"]) == (200, None)
    _morning(db_commit, org, now + timedelta(days=1))
    assert len(mailer.sent) == 1
    _morning(db_commit, org, now + timedelta(days=5))
    assert len(mailer.sent) == 2 and "añadir 7 días" not in mailer.sent[1].body


def test_an_end_long_past_or_a_closing_organization_is_no_news(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    old, _ = org_with(client, superuser)
    ends_in(superuser, old, -40)
    closing, _ = org_with(client, superuser)
    ends_in(superuser, closing, 1)
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE organizations SET closure_requested_at = now() WHERE id = :o"),
            {"o": closing},
        )
    for org in (old, closing):
        _morning(db_commit, org, datetime.now(UTC))
    assert mailer.sent == []


def test_the_home_offers_the_days_from_the_morning_of_the_email(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    """Ends at 17:00: the email leaves at 08:00 three days before, with more than 72 hours left."""
    org, _ = org_with(client, superuser)
    end = datetime(2027, 1, 14, 16, tzinfo=UTC)
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE organizations SET trial_ends_at = :e WHERE id = :o"), {"e": end, "o": org}
        )
    for day, expected in ((10, False), (11, True)):
        now = datetime(2027, 1, day, 7, tzinfo=UTC)
        _morning(db_commit, org, now)
        with in_org(db_commit, org) as session:
            found = trial(session, UUID(org), now=now)
        assert found is not None
        assert (len(mailer.sent) == 1, found.near, found.extendable(now)) == (expected,) * 3
