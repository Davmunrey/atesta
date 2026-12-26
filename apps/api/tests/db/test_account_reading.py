"""Accounts read from the connected systems (account-reading spec), on real PostgreSQL with RLS."""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.api import (
    account_presence,
    expire_accounts,
    record_accounts,
)
from atesta_api.platform.clock import local_today
from atesta_core.accounts import Account, Listing
from atesta_worker import context, jobs
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, column, func, select, text
from sqlalchemy import table as sa_table
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with
from .test_notify_events import in_org
from .test_org_closure import _request_closure
from .test_org_closure import operator as operator
from .test_rbac import _add, _future, uid
from .test_routines import _statements

START = datetime(2026, 12, 1, 8, tzinfo=UTC)
ANA = Account("1", "Ana Gil", "ana@fixture.example", True, date(2024, 3, 1), ("Global Reader",))
LUIS = Account("2", "Luis Paz", "luis@fixture.example", True)
EVA = Account("3", "Eva Sol", "eva@fixture.example", True, date(2026, 11, 20))


class Systems:
    """An organization with connected systems, and short ways to read them."""

    def __init__(
        self, client: TestClient, superuser: Engine, factory: sessionmaker[Session]
    ) -> None:
        self.client, self.superuser, self.factory = client, superuser, factory
        self.org, self.subs = org_with(client, superuser, ana="member")
        self.user = uuid.UUID(uid(client, self.subs["owner"]))
        self.url = f"/api/v1/orgs/{self.org}"
        self.days = 0

    def connect(self, provider: str = "m365", status: str = "active") -> uuid.UUID:
        key = uuid.uuid4()
        reference = None if provider == "m365" else f"local:connector-{key}"
        with self.superuser.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO connections (id, organization_id, provider, status, display_name,"
                    " external_tenant_id, credential_ref, created_by)"
                    " VALUES (:id, :o, :p, :s, 'Acme', :t, :r, :u)"
                ),
                {
                    "id": key,
                    "o": self.org,
                    "p": provider,
                    "s": status,
                    "t": str(uuid.uuid4()),
                    "r": reference,
                    "u": self.user,
                },
            )
        return key

    def read(
        self,
        connection: uuid.UUID,
        *accounts: Account,
        reason: str | None = None,
        at: datetime | None = None,
        scan: uuid.UUID | None = None,
    ) -> None:
        self.days += 1
        with in_org(self.factory, self.org) as session:
            record_accounts(
                session,
                uuid.UUID(self.org),
                connection_id=connection,
                scan_id=scan or uuid.uuid4(),
                read_at=at or START + timedelta(days=self.days),
                found=Listing(accounts, reason),
            )
            session.commit()

    def get(self, path: str, who: str = "ana", expect: int = 200, **params: Any) -> Any:
        found = self.client.get(self.url + path, params=params, headers=auth(self.subs[who]))
        assert found.status_code == expect, found.text
        return found.json()

    def post(self, path: str, who: str = "ana", expect: int = 200, **body: Any) -> Any:
        found = self.client.post(self.url + path, json=body, headers=auth(self.subs[who]))
        assert found.status_code == expect, found.text
        return found.json() if expect < 400 else found.json()["detail"]["code"]

    def changes(self, **params: Any) -> list[dict[str, Any]]:
        return list(self.get("/account-changes", **params)["changes"])

    def kinds(self) -> set[tuple[str, str]]:
        return {(c["kind"], c["name"]) for c in self.changes()}

    def system(self, connection: uuid.UUID) -> dict[str, Any]:
        rows = self.get("/account-systems")
        return next(dict(r) for r in rows if r["connection_id"] == str(connection))


@pytest.fixture
def systems(client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]) -> Systems:
    return Systems(client, superuser, db_commit)


def test_the_first_reading_proposes_nothing_and_the_next_ones_say_what_changed(
    systems: Systems,
) -> None:
    m365 = systems.connect()
    assert systems.system(m365)["state"] == "waiting"
    systems.read(m365, ANA, LUIS)
    assert systems.changes() == []
    seen = systems.system(m365)
    assert (seen["state"], seen["total"], seen["with_roles"]) == ("read", 2, 1)

    systems.read(m365, Account("1", "Ana Gil", ANA.email, False, ANA.opened_on), EVA)
    assert systems.kinds() == {
        ("joined", "Eva Sol"),
        ("left", "Luis Paz"),
        ("disabled", "Ana Gil"),
        ("role_lost", "Ana Gil"),
    }
    systems.read(m365, ANA, LUIS, EVA)
    assert ("returned", "Luis Paz") in systems.kinds()
    assert ("enabled", "Ana Gil") in systems.kinds()


@pytest.mark.parametrize("reason", ["denied", "transient", None])
def test_a_list_not_read_whole_makes_nobody_leave(systems: Systems, reason: str | None) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA)
    systems.read(m365, reason=reason)  # None: the vendor answered an empty list
    seen = systems.system(m365)
    assert (seen["total"], seen["pending"]) == (1, 0)
    assert seen["unread_reason"] == (reason or "empty")
    systems.read(m365, ANA)
    assert systems.system(m365)["unread_reason"] is None


def test_an_empty_first_list_is_not_where_the_comparison_starts(systems: Systems) -> None:
    m365 = systems.connect()
    systems.read(m365)
    seen = systems.system(m365)
    assert (seen["state"], seen["unread_reason"]) == ("waiting", "empty")
    systems.read(m365, ANA, LUIS)
    assert systems.changes() == []  # nobody joined: they were there


def test_two_people_confirming_the_last_changes_leave_one_statement(systems: Systems) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA)
    systems.read(m365, ANA, LUIS, EVA)
    ids = [c["id"] for c in systems.changes()]
    with ThreadPoolExecutor(2) as both:
        list(
            both.map(
                lambda key: systems.post("/account-changes/confirm", ids=[key]),
                ids,
            )
        )
    assert systems.system(m365)["pending"] == 0
    assert len(_statements(systems.superuser, systems.org, "ctl.access_review")) == 1


def test_a_repeated_or_older_reading_changes_nothing(systems: Systems) -> None:
    m365, scan = systems.connect(), uuid.uuid4()
    systems.read(m365, ANA)
    systems.read(m365, ANA, LUIS, scan=scan)
    systems.read(m365, ANA, scan=scan)
    systems.read(m365, ANA, EVA, at=START)
    assert systems.kinds() == {("joined", "Luis Paz")}


def test_changes_are_confirmed_together_and_leave_evidence_without_names(
    systems: Systems, superuser: Engine
) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA, LUIS)
    systems.read(m365, ANA, EVA)
    due = [i for i in systems.get("/routines/due") if i["kind"] == "account_changes"]
    assert [(i["id"], i["title"]) for i in due] == [(str(m365), "Microsoft 365")]
    by_kind = {c["kind"]: c for c in systems.changes()}

    left = systems.post(
        "/account-changes/confirm", ids=[by_kind["left"]["id"]], happened_on="2026-11-30"
    )
    assert left == {"reviewed": 1, "pending": 1}
    assert _statements(superuser, systems.org, "ctl.access_review") == []
    ids = [by_kind["left"]["id"], by_kind["joined"]["id"]]  # one was already confirmed
    assert systems.post("/account-changes/confirm", ids=ids) == {"reviewed": 1, "pending": 0}
    assert systems.post("/account-changes/confirm", expect=409, ids=ids) == (
        "compliance.account_change_reviewed"
    )

    kept = {c["kind"]: c for c in systems.changes(reviewed=True)}
    assert kept["left"]["happened_on"] == "2026-11-30"  # corrected by the person
    assert kept["joined"]["happened_on"] == "2026-11-20"  # the day the system gives
    [statement] = _statements(superuser, systems.org, "ctl.access_review")
    assert "Reviewed: 2; joined: 1; left: 1;" in statement
    assert not any(name in statement for name in ("Eva", "Luis"))
    assert not [i for i in systems.get("/routines/due") if i["kind"] == "account_changes"]
    assert events(superuser, systems.org, "account_changes.confirmed") == 2


def test_what_should_not_have_happened_becomes_a_corrective_action(systems: Systems) -> None:
    m365 = systems.connect()
    systems.read(m365, LUIS)
    systems.read(m365, Account("2", "Luis Paz", LUIS.email, True, None, ("Global Administrator",)))
    [change] = systems.changes()
    assert (change["kind"], change["roles"]) == ("role_gained", ["Global Administrator"])
    path = f"/account-changes/{change['id']}/unexpected"
    task = {
        "title": "Take the role away",
        "note": "Nobody asked for it",
        "owner_user_id": uid(systems.client, systems.subs["ana"]),
        "due_on": (local_today() + timedelta(days=7)).isoformat(),
    }
    for gap in ({"note": " "}, {"title": " "}, {"owner_user_id": None}, {"due_on": None}):
        assert (
            systems.client.post(
                systems.url + path, json=task | gap, headers=auth(systems.subs["ana"])
            ).status_code
            == 422
        )
    done = systems.post(path, expect=201, **task)
    assert done == {"reviewed": 1, "pending": 0}
    [kept] = systems.changes(reviewed=True)
    assert kept["outcome"] == "unexpected"
    titles = [i["title_es"] for i in systems.get("/plan")["items"]]
    assert "Take the role away" in titles
    assert systems.post(path, expect=409, **task) == ("compliance.account_change_reviewed")


def test_someone_who_left_the_directory_and_is_active_elsewhere_is_marked(
    systems: Systems,
) -> None:
    m365, sentry = systems.connect(), systems.connect("sentry")
    upper = Account("s2", "Luis", "LUIS@fixture.example", None)
    systems.read(m365, ANA, LUIS)
    systems.read(sentry, Account("s1", "Ana", ANA.email), upper)
    assert systems.system(sentry)["still_active"] == 0
    systems.read(m365, ANA)
    [left] = systems.changes()
    assert (left["name"], left["still_active_in"]) == ("Luis Paz", ["Sentry"])
    assert systems.system(sentry)["still_active"] == 1
    listed = systems.get(f"/account-systems/{sentry}/accounts", state="still_active")
    assert [a["external_id"] for a in listed["accounts"]] == ["s2"]
    assert listed["accounts"][0]["state_known"] is False

    systems.post("/account-changes/confirm", ids=[left["id"]])
    assert systems.system(sentry)["still_active"] == 1  # confirming closes nothing in Sentry
    systems.read(sentry, Account("s1", "Ana", ANA.email))
    assert systems.system(sentry)["still_active"] == 0


def test_who_is_active_after_leaving_is_found_among_thousands(systems: Systems) -> None:
    """Asked once per account, this took minutes, and any member can ask."""
    m365, sentry = systems.connect(), systems.connect("sentry")
    people = [Account(str(n), f"P{n}", f"p{n}@fixture.example", True) for n in range(8000)]
    systems.read(m365, *people)
    systems.read(m365, *people[4000:])
    systems.read(sentry, *people)
    started = time.monotonic()
    found = systems.get(f"/account-systems/{sentry}/accounts", state="still_active")
    assert (found["total"], found["system"]["still_active"]) == (4000, 4000)
    assert time.monotonic() - started < 5


def test_the_list_is_searched_and_filtered(systems: Systems) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA, LUIS, EVA)
    systems.read(m365, ANA, Account("2", "Luis Paz", LUIS.email, False))
    path = f"/account-systems/{m365}/accounts"

    def names(**params: Any) -> list[str]:
        return [a["name"] for a in systems.get(path, **params)["accounts"]]

    assert names() == ["Ana Gil", "Luis Paz"]
    assert names(q="LUIS@") == ["Luis Paz"]
    assert names(q="%") == []
    assert (names(state="disabled"), names(state="gone")) == (["Luis Paz"], ["Eva Sol"])
    assert names(state="with_roles") == ["Ana Gil"]
    page = systems.get(path, limit=1, offset=1)
    assert (page["total"], [a["name"] for a in page["accounts"]]) == (2, ["Luis Paz"])
    systems.get(f"/account-systems/{uuid.uuid4()}/accounts", expect=404)


def test_an_access_review_starts_from_the_last_reading(systems: Systems, superuser: Engine) -> None:
    m365 = systems.connect()
    path = f"/account-systems/{m365}/access-review"
    assert systems.post(path, "owner", 409, title="Q4") == "compliance.accounts_not_read"
    systems.read(m365, ANA, Account("2", "Luis Paz", LUIS.email, False))
    systems.post(path, "ana", 403, title="Q4")  # administrators start reviews
    assert (
        systems.client.post(
            systems.url + path, json={"title": "  "}, headers=auth(systems.subs["owner"])
        ).status_code
        == 422
    )
    review = systems.post(path, "owner", 201, title="Q4")
    assert review["system"] == "Microsoft 365 (Acme)"
    assert [(e["account"], e["detail"]) for e in review["entries"]] == [
        ("ana@fixture.example", "Ana Gil · Global Reader"),
        ("luis@fixture.example", "Luis Paz · Disabled"),
    ]
    only = systems.post(path, "owner", 201, title="Roles", only_with_roles=True)
    assert only["total"] == 1
    with superuser.connect() as conn:
        linked = conn.scalar(
            text(
                "SELECT count(*) FROM access_reviews r JOIN account_readings a"
                " ON a.id = r.reading_id WHERE r.organization_id = :o AND r.connection_id = :c"
            ),
            {"o": systems.org, "c": m365},
        )
    assert linked == 2


def test_presence_tells_absent_from_disabled_and_from_unknown(systems: Systems) -> None:
    m365 = systems.connect()

    def presence(account: str) -> tuple[str, datetime | None]:
        with in_org(systems.factory, systems.org) as session:
            found = account_presence(session, uuid.UUID(systems.org), m365, account)
            assert (found.reading_id is None) == (found.read_at is None)
            return found.state, found.read_at

    assert presence(ANA.email) == ("unknown", None)
    twin = Account("9", "Eva Sol", "eva2@fixture.example", True)
    systems.read(m365, ANA, LUIS, EVA, twin)
    systems.read(m365, ANA, Account("3", "Eva Sol", EVA.email, False), twin)
    whole = START + timedelta(days=2)
    systems.read(m365, reason="transient")  # says nothing about anybody
    assert presence(" ANA@fixture.example ") == ("seen", whole)
    assert presence(LUIS.email) == ("absent", whole)
    assert presence("Luis Paz") == ("absent", whole)
    assert presence("3") == ("disabled", whole)
    assert presence("Eva Sol") == ("unknown", whole)  # two people by that name
    assert presence("nobody@fixture.example") == ("unknown", whole)


def test_an_account_and_its_changes_are_erased_after_24_months_and_never_sooner(
    systems: Systems, superuser: Engine, app_engine: Engine
) -> None:
    m365 = systems.connect()
    old = datetime.now(UTC) - timedelta(days=740)
    systems.read(m365, ANA, LUIS, at=old - timedelta(days=1))
    systems.read(m365, ANA, at=old)  # Luis left, and was last seen the day before
    systems.read(m365, ANA, EVA, at=datetime.now(UTC) - timedelta(days=700))

    def left() -> tuple[int, int]:
        with superuser.connect() as conn:
            both = text(
                "SELECT (SELECT count(*) FROM system_accounts WHERE organization_id = :o),"
                " (SELECT count(*) FROM account_changes WHERE organization_id = :o)"
            )
            accounts, changes = conn.execute(both, {"o": systems.org}).one()
            return accounts, changes

    assert left() == (3, 2)
    org = uuid.UUID(systems.org)
    with in_org(systems.factory, systems.org) as session:
        # A job with a wrong clock asks for everything: the database gives only what is old.
        assert expire_accounts(session, org, now=datetime.now(UTC) + timedelta(days=9000)) == 1
        session.commit()
    assert left() == (2, 1)
    with in_org(systems.factory, systems.org) as session:
        assert expire_accounts(session, org, now=datetime.now(UTC)) == 0
        session.execute(text("DELETE FROM account_changes"))  # no WHERE at all
        session.commit()
    assert left() == (2, 1)
    with superuser.begin() as conn:
        conn.execute(text("SET LOCAL session_replication_role = replica"))  # past its trigger
        conn.execute(
            text(
                "UPDATE system_accounts SET first_seen_at = :at, last_seen_at = :at"
                " WHERE organization_id = :o AND external_id = '3'"
            ),
            {"at": old, "o": systems.org},
        )
    context.configure(app_engine)
    jobs.notify_daily(systems.org)
    assert left() == (1, 0)


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE system_accounts SET last_seen_at = last_seen_at - interval '3 years',"
        " first_seen_at = first_seen_at - interval '3 years'",
        "UPDATE account_changes SET account_id = gen_random_uuid()",
    ],
)
def test_no_row_is_made_old_to_be_deleted(systems: Systems, change: str) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA)
    systems.read(m365, ANA, LUIS)
    with in_org(systems.factory, systems.org) as session, pytest.raises(IntegrityError) as refused:
        session.execute(text(change))
    assert "never goes back" in str(refused.value)


def test_the_accounts_leave_with_the_organization_whatever_their_age(
    systems: Systems, superuser: Engine, operator: Connection
) -> None:
    from atesta_api.modules.identity.erasure import erase_organization

    m365 = systems.connect()
    systems.read(m365, ANA)
    systems.read(m365, ANA, LUIS)
    _request_closure(superuser, systems.org, days_ago=31)
    erased = erase_organization(operator, uuid.UUID(systems.org), note="ended", execute=True)
    counted = ("account_readings", "system_accounts", "account_changes")
    assert [erased[table] for table in counted] == [2, 2, 1]
    for table in counted:
        left = select(func.count()).select_from(sa_table(table, column("organization_id")))
        left = left.where(column("organization_id") == uuid.UUID(systems.org))
        assert operator.scalar(left) == 0, table


def test_only_the_organizations_own_people_read_it(
    systems: Systems, client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA)
    systems.read(m365, ANA, LUIS)
    systems.subs["auditor"] = _add(superuser, client, systems.org, "auditor", _future())
    for path in ("/account-systems", "/account-changes", f"/account-systems/{m365}/accounts"):
        systems.get(path, "auditor", 403)
    assert not [
        i for i in systems.get("/routines/due", "auditor") if i["kind"] == "account_changes"
    ]
    [change] = systems.changes()
    other = Systems(client, superuser, db_commit)
    assert other.get("/account-systems") == []
    other.get(f"/account-systems/{m365}/accounts", expect=404)
    assert other.post("/account-changes/confirm", expect=404, ids=[change["id"]]) == (
        "compliance.account_change_not_found"
    )


def test_a_disconnected_system_waits_for_nobody(systems: Systems, superuser: Engine) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA)
    systems.read(m365, ANA, LUIS)
    [change] = systems.changes()
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE connections SET status = 'disconnected' WHERE id = :id"), {"id": m365}
        )
    # Somebody had the page open when the connection ended.
    assert systems.post("/account-changes/confirm", expect=404, ids=[change["id"]]) == (
        "compliance.account_change_not_found"
    )
    assert (systems.get("/account-systems"), systems.changes()) == ([], [])
    assert not [i for i in systems.get("/routines/due") if i["kind"] == "account_changes"]


def test_nothing_is_confirmed_for_a_day_that_has_not_come(systems: Systems) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA)
    systems.read(m365, ANA, LUIS)
    [change] = systems.changes()
    assert systems.post(
        "/account-changes/confirm", expect=422, ids=[change["id"]], happened_on="2999-01-01"
    ) == ("compliance.account_change_in_future")
