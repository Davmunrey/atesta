"""The accounts of a connected system, and what changed between two readings (account-reading spec).

Pure: no I/O, no clock. The scanner writes a listing and the API reads it back as untrusted text
(rule 5): only these fields are taken, each with its own limit. A list that could not be read
whole is `unread`, and nothing is ever compared with it, so nobody "left" because a vendor failed.
"""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

type ChangeKind = Literal[
    "joined", "returned", "left", "disabled", "enabled", "role_gained", "role_lost"
]
type Presence = Literal["seen", "disabled", "absent", "unknown"]

# Why a list is unread: the vendor refused it, failed, answered something else, or had too many;
# `empty` when it named nobody, and `unsealed` when the file did not open.
UNREAD_REASONS = ("denied", "transient", "unanswered", "too_many", "empty", "unsealed")
MAX_ACCOUNTS = 20_000
MAX_ROLES = 50
_VERSION = 1
_LIMITS = {"id": 200, "name": 200, "email": 320}
_ROLE = 100
MAX_BYTES = 32 * 1024 * 1024  # of a written listing; the ingest reads 100 MiB of a file at most
# Control characters, marks nobody sees or that turn the text around, tags, and half letters.
_UNSEEN = re.compile(
    r"[\x00-\x1f\x7f-\x9f\xad\u061c\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ud800-\udfff"
    r"\U000e0000-\U000e007f]+"
)


class AccountsError(ValueError):
    """Not a list of accounts Grulla reads. The message never holds a value from it."""


@dataclass(frozen=True, slots=True)
class Account:
    id: str
    name: str = ""
    email: str = ""
    enabled: bool | None = None  # None: the system does not say
    opened_on: date | None = None
    roles: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Listing:
    accounts: tuple[Account, ...] = ()
    reason: str | None = None  # why it is unread; None when the list is whole

    @property
    def complete(self) -> bool:
        return self.reason is None


@dataclass(frozen=True, slots=True)
class Known:
    """An account as the last whole reading left it."""

    account: Account
    gone: bool = False


@dataclass(frozen=True, slots=True)
class Change:
    kind: ChangeKind
    account_id: str
    roles: tuple[str, ...] = ()  # the ones held on joining, or gained or lost


def _clean(value: object, limit: int) -> str:
    return " ".join(_UNSEEN.sub(" ", str(value)).split())[:limit].strip()


def account(
    id: object,  # noqa: A002 - the field's own name
    *,
    name: object = None,
    email: object = None,
    enabled: bool | None = None,
    opened_on: date | None = None,
    roles: Iterable[object] = (),
) -> Account:
    """One account from what a system answered. Without an id there is no telling it from others."""
    if isinstance(id, bool) or not isinstance(id, str | int):
        raise AccountsError("an account has no id")
    key = str(id)
    # Cutting or cleaning an id could make two accounts one.
    if not key or len(key) > _LIMITS["id"] or _UNSEEN.search(key):
        raise AccountsError("an account id is not one Grulla keeps")
    held = {_clean(role, _ROLE) for role in roles if isinstance(role, str | int)} - {""}
    return Account(
        key,
        _clean(name, _LIMITS["name"]) if isinstance(name, str) else "",
        _clean(email, _LIMITS["email"]) if isinstance(email, str) else "",
        enabled,
        opened_on,
        tuple(sorted(held)[:MAX_ROLES]),
    )


def listing(accounts: Sequence[Account]) -> Listing:
    """A whole list, unless it is longer than Grulla keeps or names one account twice."""
    if len(accounts) > MAX_ACCOUNTS:
        return Listing(reason="too_many")
    if len({a.id for a in accounts}) != len(accounts):
        return Listing(reason="unanswered")
    return Listing(tuple(sorted(accounts, key=lambda a: a.id)))


def write_listing(found: Listing) -> bytes:
    data = _written(found)
    return data if len(data) <= MAX_BYTES else _written(Listing(reason="too_many"))


def _written(found: Listing) -> bytes:
    return json.dumps(
        {
            "version": _VERSION,
            "reason": found.reason,
            "accounts": [
                {
                    "id": a.id,
                    "name": a.name,
                    "email": a.email,
                    "enabled": a.enabled,
                    "opened_on": a.opened_on and a.opened_on.isoformat(),
                    "roles": list(a.roles),
                }
                for a in found.accounts
            ],
        },
        separators=(",", ":"),
    ).encode()


def _row(row: Any) -> Account:
    if not isinstance(row, dict) or not isinstance(row.get("roles"), list):
        raise AccountsError("an account is malformed")
    enabled, opened = row.get("enabled"), row.get("opened_on")
    if not isinstance(enabled, bool | None) or not isinstance(opened, str | None):
        raise AccountsError("an account is malformed")
    try:
        opened_on = date.fromisoformat(opened) if opened else None
    except ValueError:
        raise AccountsError("an account's date is malformed") from None
    return account(
        row.get("id"),
        name=row.get("name"),
        email=row.get("email"),
        enabled=enabled,
        opened_on=opened_on,
        roles=row["roles"],
    )


def read_listing(raw: bytes) -> Listing:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise AccountsError("the list is not JSON") from None
    if (
        not isinstance(data, dict)
        or data.get("version") != _VERSION
        or not isinstance(data.get("accounts"), list)
    ):
        raise AccountsError("the list has an unknown format")
    reason = data.get("reason")
    if reason is not None:
        if reason not in UNREAD_REASONS:
            raise AccountsError("the list gives an unknown reason")
        return Listing(reason=reason)
    return listing([_row(row) for row in data["accounts"]])


def compare(known: Mapping[str, Known], seen: Sequence[Account]) -> list[Change]:
    """What a whole reading changed. The caller handles the first one, which changes nothing."""
    found: list[Change] = []
    for now in seen:
        before = known.get(now.id)
        if before is None or before.gone:
            found.append(Change("joined" if before is None else "returned", now.id, now.roles))
            continue
        was = before.account
        if None not in (was.enabled, now.enabled) and was.enabled != now.enabled:
            found.append(Change("enabled" if now.enabled else "disabled", now.id))
        gained = tuple(role for role in now.roles if role not in was.roles)
        lost = tuple(role for role in was.roles if role not in now.roles)
        if gained:
            found.append(Change("role_gained", now.id, gained))
        if lost:
            found.append(Change("role_lost", now.id, lost))
    present = {a.id for a in seen}
    found += [
        Change("left", key) for key, was in known.items() if not was.gone and key not in present
    ]
    return found
