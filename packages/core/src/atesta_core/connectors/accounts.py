"""The accounts of an application, from the list its definition names (account-reading spec).

Pure: rows in, accounts out. What the vendor did not say is never guessed. A row that cannot be
told apart, that may not be an account, or that lacks a state or a role its definition names makes
the whole list unread: compared with another day, the gap would read as a role taken away.
"""

from collections.abc import Sequence
from datetime import date, datetime

from atesta_core.accounts import Account, AccountsError, account
from atesta_core.connectors.definition import Accounts
from atesta_core.connectors.evaluate import UnansweredError, holds, moment, read_field


def _roles(spec: Accounts, row: object, now: datetime) -> list[object]:
    held: list[object] = []
    for path in spec.roles:
        value = read_field(row, path)
        held += value if isinstance(value, list) else [value]
    if None in held:
        raise UnansweredError("a row does not say its roles")
    return held + [label for label, condition in spec.flags if holds(condition, row, now)]


def _opened(spec: Accounts, row: object) -> date | None:
    try:
        return moment(read_field(row, spec.opened)).date() if spec.opened else None
    except UnansweredError:
        return None


def read_accounts(spec: Accounts, rows: Sequence[object], now: datetime) -> list[Account]:
    """`rows` is the whole list; a caller that could not read all of it must not call."""
    found = []
    for row in rows:
        try:
            if not all([holds(c, row, now) for c in spec.where]):
                continue
            enabled = all([holds(c, row, now) for c in spec.enabled]) if spec.enabled else None
            roles = _roles(spec, row, now)
        except UnansweredError:
            raise AccountsError("a row does not answer what its definition names") from None
        names = [read_field(row, path) for path in spec.name]
        found.append(
            account(
                read_field(row, spec.id),
                name=" ".join(n for n in names if isinstance(n, str)),
                email=read_field(row, spec.email) if spec.email else None,
                enabled=enabled,
                opened_on=_opened(spec, row),
                roles=roles,
            )
        )
    return found
