"""Accounts of a connected system (account-reading spec)."""

import json
from datetime import UTC, date, datetime
from typing import Any

import pytest
from atesta_core.accounts import (
    MAX_ACCOUNTS,
    Account,
    AccountsError,
    Change,
    Known,
    Listing,
    account,
    compare,
    listing,
    read_listing,
    write_listing,
)
from atesta_core.connectors.accounts import read_accounts
from atesta_core.connectors.definition import Accounts, Condition

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
ANA = account("1", name="Ana", email="ana@fixture.example", enabled=True, roles=["Reader"])


def test_a_listing_survives_the_trip() -> None:
    found = listing([ANA, account(2, opened_on=date(2026, 1, 2))])
    assert read_listing(write_listing(found)) == found
    assert found.complete
    assert read_listing(write_listing(Listing(reason="denied"))) == Listing(reason="denied")


def test_an_account_keeps_only_clean_short_text() -> None:
    kept = account("1", name="A\x00na\u202e  B", email="e" * 500, roles=["b", "a", "a", None, " "])
    assert kept == Account("1", "A na B", "e" * 320, None, None, ("a", "b"))


@pytest.mark.parametrize("wrong", [None, "", True, 1.5, "a\nb", "x" * 201])
def test_an_account_without_a_usable_id_is_refused(wrong: Any) -> None:
    with pytest.raises(AccountsError):
        account(wrong)


def test_a_list_with_one_id_twice_or_too_long_is_unread() -> None:
    assert listing([ANA, ANA]).reason == "unanswered"
    many = [Account(str(n)) for n in range(MAX_ACCOUNTS + 1)]
    assert listing(many) == Listing(reason="too_many")


@pytest.mark.parametrize(
    "raw",
    [
        b"no",
        b"[]",
        b'{"version":2,"reason":null,"accounts":[]}',
        b'{"version":1,"reason":"made up","accounts":[]}',
        b'{"version":1,"reason":null}',
        b'{"version":1,"reason":null,"accounts":[{"id":"1"}]}',
        b'{"version":1,"reason":null,"accounts":[{"id":"1","roles":[],"enabled":"yes"}]}',
        b'{"version":1,"reason":null,"accounts":[{"id":"1","roles":[],"opened_on":"soon"}]}',
    ],
)
def test_what_the_scanner_does_not_write_is_refused(raw: bytes) -> None:
    with pytest.raises(AccountsError):
        read_listing(raw)


def test_unknown_fields_never_come_through() -> None:
    row = {"id": "1", "roles": [], "lastSignIn": "2026-12-25"}
    data = {"version": 1, "reason": None, "accounts": [row]}
    assert read_listing(json.dumps(data).encode()).accounts == (Account("1"),)


def known(*accounts: Account, gone: tuple[str, ...] = ()) -> dict[str, Known]:
    return {a.id: Known(a, a.id in gone) for a in accounts}


def test_nothing_changed() -> None:
    assert compare(known(ANA), [ANA]) == []


@pytest.mark.parametrize(
    ("before", "now", "change"),
    [
        ({}, [ANA], Change("joined", "1", ("Reader",))),
        (known(ANA, gone=("1",)), [ANA], Change("returned", "1", ("Reader",))),
        (known(ANA), [], Change("left", "1")),
        (known(ANA), [account("1", enabled=False, roles=["Reader"])], Change("disabled", "1")),
        (
            known(account("1", enabled=False)),
            [account("1", enabled=True)],
            Change("enabled", "1"),
        ),
        (
            known(ANA),
            [account("1", enabled=True, roles=["Admin", "Reader"])],
            Change("role_gained", "1", ("Admin",)),
        ),
        (known(ANA), [account("1", enabled=True)], Change("role_lost", "1", ("Reader",))),
    ],
)
def test_each_kind_of_change(before: dict[str, Known], now: list[Account], change: Change) -> None:
    assert compare(before, now) == [change]


def test_a_state_the_system_stops_giving_is_not_a_change() -> None:
    assert compare(known(ANA), [account("1", enabled=None, roles=["Reader"])]) == []


def test_an_account_that_left_does_not_leave_twice() -> None:
    assert compare(known(ANA, gone=("1",)), []) == []


SPEC = Accounts(
    "members",
    "id",
    ("first", "last"),
    "email",
    ("role", "groups.*.name"),
    (("Owner", Condition("owner", "is", True)),),
    "created",
    (Condition("pending", "is", False),),
    (Condition("off", "is", False),),
)


def test_an_application_row_becomes_an_account() -> None:
    row = {
        "id": 7,
        "first": "Ana",
        "last": "Gil",
        "email": "ana@fixture.example",
        "role": "admin",
        "groups": [{"name": "ops"}],
        "owner": True,
        "created": 1_700_000_000_000,
        "pending": False,
        "off": True,
        "phone": "not kept",
    }
    assert read_accounts(SPEC, [row, {"id": 8, "pending": True}], NOW) == [
        Account(
            "7",
            "Ana Gil",
            "ana@fixture.example",
            False,
            date(2023, 11, 14),
            ("Owner", "admin", "ops"),
        )
    ]


BARE = {"id": 7, "pending": False, "off": False, "role": "admin", "groups": [], "owner": False}


def test_a_name_an_email_and_a_date_may_be_missing() -> None:
    assert read_accounts(SPEC, [BARE], NOW) == [Account("7", enabled=True, roles=("admin",))]


@pytest.mark.parametrize("gap", ["id", "pending", "off", "role", "groups", "owner"])
def test_a_row_without_something_that_is_compared_makes_the_list_unread(gap: str) -> None:
    """Read as "no role" or "not disabled", it would show a change that never happened."""
    for row in (BARE | {gap: None}, {k: v for k, v in BARE.items() if k != gap}):
        with pytest.raises(AccountsError):
            read_accounts(SPEC, [BARE | {"id": 8}, row], NOW)


@pytest.mark.parametrize("mark", ["\u061c", "\x85", "\xad", "\ufeff", "\u2060", "\U000e0041"])
def test_a_mark_nobody_sees_is_not_kept(mark: str) -> None:
    assert account("1", name=f"Ana{mark}Gil").name == "Ana Gil"
    with pytest.raises(AccountsError):
        account(f"1{mark}")


def test_a_list_too_big_to_bring_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atesta_core.accounts.MAX_BYTES", 200)
    assert read_listing(write_listing(Listing((ANA,)))).accounts == (ANA,)
    assert read_listing(write_listing(Listing((ANA, account("2", name="x" * 99))))) == Listing(
        reason="too_many"
    )


def test_half_a_letter_never_reaches_the_database() -> None:
    kept = account("1", name="Ana \ud83d", email="a\udc00@fixture.example")
    assert (kept.name, kept.email) == ("Ana", "a @fixture.example")
    with pytest.raises(AccountsError):
        account("1\ud800")
