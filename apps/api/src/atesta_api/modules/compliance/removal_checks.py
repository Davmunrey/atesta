"""What the readings of a system say of the accounts that a review decided to remove (issue 858).

A review that started from a reading (account-reading spec) knows its connection, so every later
whole reading says whether each account is still there. Nothing new is stored: the answer comes from
`system_accounts` and `account_changes`, and goes with them 24 months after the account was last
seen (ADR-012 amendment 21). What cannot be told has no answer, and is never read as removed.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable
from datetime import date, datetime
from typing import Literal, NamedTuple

from atesta_core.dates import local_day
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.access_removals import latest_decisions
from atesta_api.modules.compliance.models import (
    AccessReview,
    AccessReviewEntry,
    AccountChange,
    AccountReading,
    SystemAccount,
)
from atesta_api.modules.compliance.text import collapse

# disabled: listed, and nobody can enter with it. no_roles: it stayed and lost every role it had,
# which may be all that the review meant. listed: it is there, and nothing says it is disabled.
type RemovalState = Literal["gone", "disabled", "no_roles", "listed"]
type RemovalFate = Literal["pending", "recorded", "read", "contradicted", "kept"]


class RemovalCheck(BaseModel):
    state: RemovalState
    read_at: datetime  # the reading that says so
    gone_at: datetime | None = None  # it had gone after the decision, and it is back


class _ToRemove(NamedTuple):
    entry_id: uuid.UUID
    account: str
    decided_at: datetime
    started: datetime  # the reading that the review took its accounts from


def fate(outcome: str | None, done_on: date | None, check: RemovalCheck | None) -> RemovalFate:
    """What became of an account to remove, from what a person recorded and what a reading says."""
    if outcome == "kept":
        return "kept"
    if check is not None and check.state == "gone":
        return "read"
    if outcome is None or done_on is None:
        return "pending"
    if check is not None and check.state == "listed" and local_day(check.read_at) > done_on:
        return "contradicted"
    return "recorded"


def removal_checks(
    session: Session, org: uuid.UUID, review_id: uuid.UUID | None = None
) -> dict[uuid.UUID, RemovalCheck]:
    """By entry, for the closed reviews that started from a reading, or for one of them."""
    of_review = [] if review_id is None else [AccessReviewEntry.review_id == review_id]
    decided = latest_decisions(org, *of_review)
    systems: dict[uuid.UUID, list[_ToRemove]] = defaultdict(list)
    for connection_id, key, account, decided_at, started in session.execute(
        select(
            AccountReading.connection_id,
            AccessReviewEntry.id,
            AccessReviewEntry.account,
            decided.c.decided_at,
            AccountReading.read_at,
        )
        .select_from(AccessReview)
        .join(AccessReviewEntry, AccessReviewEntry.review_id == AccessReview.id)
        .join(decided, decided.c.entry_id == AccessReviewEntry.id)
        .join(AccountReading, AccountReading.id == AccessReview.reading_id)
        .where(
            AccessReview.organization_id == org,
            AccountReading.organization_id == org,
            AccessReviewEntry.organization_id == org,
            AccessReview.closed_at.is_not(None),
            decided.c.decision == "revoke",
            *of_review,
        )
    ):
        systems[connection_id].append(_ToRemove(key, account, decided_at, started))
    if not systems:
        return {}
    last_read = _last_whole(session, org, systems)
    found: dict[uuid.UUID, RemovalCheck] = {}
    for connection_id, entries in systems.items():
        if connection_id in last_read:
            found |= _checks(session, org, connection_id, last_read[connection_id], entries)
    return found


def _last_whole(
    session: Session, org: uuid.UUID, connections: Collection[uuid.UUID]
) -> dict[uuid.UUID, datetime]:
    rows = session.execute(
        select(AccountReading.connection_id, AccountReading.read_at)
        .where(
            AccountReading.organization_id == org,
            AccountReading.connection_id.in_(connections),
            AccountReading.reason.is_(None),
        )
        .ext(distinct_on(AccountReading.connection_id))
        .order_by(AccountReading.connection_id, AccountReading.read_at.desc())
    )
    return {connection_id: read_at for connection_id, read_at in rows}


def _checks(
    session: Session,
    org: uuid.UUID,
    connection_id: uuid.UUID,
    last_read: datetime,
    entries: Iterable[_ToRemove],
) -> dict[uuid.UUID, RemovalCheck]:
    later = [e for e in entries if e.decided_at < last_read]
    accounts = _accounts(session, org, connection_id, {called(e.account) for e in later})
    changes: dict[uuid.UUID, list[AccountChange]] = defaultdict(list)
    for change in session.scalars(
        select(AccountChange)
        .where(
            AccountChange.organization_id == org,
            AccountChange.account_id.in_([a.id for same in accounts.values() for a in same]),
            AccountChange.kind.in_(("left", "role_lost")),
        )
        .order_by(AccountChange.detected_at)
    ):
        changes[change.account_id].append(change)
    found = {}
    for entry in later:
        same = accounts[called(entry.account)]
        known = [
            a
            for a in same
            if a.first_seen_at <= entry.started and (a.gone_at is None or a.gone_at > entry.started)
        ]
        if len(known) == 1:  # two by one name are nobody's
            back = [a for a in same if a is not known[0] and a.gone_at is None]
            found[entry.entry_id] = _check(known[0], back, changes[known[0].id], entry, last_read)
    return found


def _check(
    account: SystemAccount,
    back: list[SystemAccount],
    changes: list[AccountChange],
    entry: _ToRemove,
    last_read: datetime,
) -> RemovalCheck:
    """`back`: accounts opened later under the same name, which may be the same person's."""
    left = [c.detected_at for c in changes if c.kind == "left" and c.detected_at > entry.decided_at]
    gone_at = left[-1] if left else None
    if account.gone_at is not None and not back:
        return RemovalCheck(state="gone", read_at=gone_at or last_read)
    present = [*back, *([account] if account.gone_at is None else [])]
    state: RemovalState = "listed"
    if all(a.enabled is False for a in present):
        state = "disabled"
    elif present == [account] and not account.roles and _lost_a_role(changes, entry.started):
        state = "no_roles"
    return RemovalCheck(state=state, read_at=last_read, gone_at=gone_at)


def _lost_a_role(changes: list[AccountChange], since: datetime) -> bool:
    return any(c.kind == "role_lost" and c.detected_at > since for c in changes)


def label(account: SystemAccount) -> str:
    """How a review names an account: by its email or, without one, its name or the system's id."""
    return account.email or account.name or account.external_id


def called(name: str) -> str:
    return collapse(name).lower()


def _accounts(
    session: Session, org: uuid.UUID, connection_id: uuid.UUID, names: Collection[str]
) -> dict[str, list[SystemAccount]]:
    """The accounts that `label` calls by each of these names. Nothing else is compared: a name
    somebody shows can be another person's email."""
    said = func.lower(
        func.coalesce(
            func.nullif(SystemAccount.email, ""),
            func.nullif(SystemAccount.name, ""),
            SystemAccount.external_id,
        )
    )
    accounts: dict[str, list[SystemAccount]] = defaultdict(list)
    for name, account in session.execute(
        select(said, SystemAccount).where(
            SystemAccount.organization_id == org,
            SystemAccount.connection_id == connection_id,
            said.in_(names),
        )
    ):
        accounts[name].append(account)
    return accounts
