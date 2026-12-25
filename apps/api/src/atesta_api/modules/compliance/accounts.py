"""Joiners, leavers and access read from the connected systems (account-reading spec).

A scan brings the accounts of its system. What changed since the last whole reading is proposed to
a person, who confirms it, corrects its date or says that it should not have happened. Grulla
changes nothing in any system (rule 1) and confirms nothing by itself (ADR-005). Names, emails
and notes are returned to the organization's own people, never logged or copied into audit metadata.
"""

import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal, cast

from atesta_core.accounts import Account, Change, ChangeKind, Known, Listing, Presence, compare
from atesta_core.dates import add_months, local_day
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import CursorResult, and_, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql.elements import ColumnElement

from atesta_api.modules.compliance.corrective import ActionPlanIn, Parent, add_action
from atesta_api.modules.compliance.models import AccountChange, AccountReading, SystemAccount
from atesta_api.modules.compliance.routines import (
    ACCESS_CONTROL,
    AccessReviewIn,
    AccessReviewOut,
    AccountIn,
    start_access_review,
)
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.connections.api import ended_connection_ids, list_connections
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import (
    Member,
    Role,
    current_emails,
    require_role,
    signer,
)
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.connectors import CONSENTED, definition_of, provider_name
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import words

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

RETENTION_MONTHS = 24  # after an account was last seen; the database holds the same limit
MAX_BATCH = 500
MAX_REVIEWED = 2000  # accounts in one access review
PAGE = 100

type SystemState = Literal["read", "waiting", "not_listed"]
type AccountState = Literal["active", "disabled", "gone"]
type Shown = Literal["active", "disabled", "gone", "with_roles", "still_active"]
type UnreadReason = Literal["denied", "transient", "unanswered", "too_many", "empty", "unsealed"]
Person = Annotated[Member, Depends(require_role(Role.MEMBER))]


def lists_accounts(provider: str) -> bool:
    """Whether a scan of this system also reads who has an account in it."""
    if provider in CONSENTED:
        return True
    definition = definition_of(provider)
    return definition is not None and definition.accounts is not None


# --- what a scan brings --------------------------------------------------------------------


def _live(account: type[SystemAccount]) -> ColumnElement[bool]:
    """Someone can still enter with it. A system that does not say counts as yes."""
    return and_(account.gone_at.is_(None), account.enabled.is_not(False))


def _last_whole(
    session: Session, org: uuid.UUID, connection_id: uuid.UUID
) -> AccountReading | None:
    return session.scalars(
        select(AccountReading)
        .where(
            AccountReading.organization_id == org,
            AccountReading.connection_id == connection_id,
            AccountReading.reason.is_(None),
        )
        .order_by(AccountReading.read_at.desc())
        .limit(1)
    ).one_or_none()


def _values(found: Account) -> dict[str, Any]:
    return {
        "name": found.name,
        "email": found.email,
        "enabled": found.enabled,
        "opened_on": found.opened_on,
        "roles": list(found.roles),
    }


def _known(row: SystemAccount) -> Known:
    return Known(
        Account(row.external_id, row.name, row.email, row.enabled, row.opened_on, tuple(row.roles)),
        gone=row.gone_at is not None,
    )


def _one_at_a_time(session: Session, connection_id: uuid.UUID) -> None:
    """Until this transaction ends, nobody else reads into this system or reviews its changes."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"accounts:{connection_id}"},
    )


def record_accounts(  # noqa: PLR0913 - one reading: where it comes from, when, and what it found
    session: Session,
    organization_id: uuid.UUID,
    *,
    connection_id: uuid.UUID,
    scan_id: uuid.UUID,
    read_at: datetime,
    found: Listing,
) -> None:
    """Keep one reading and propose what it changed. A repeated one, or one older than the last,
    changes nothing; the first whole one is where the comparison starts."""
    _one_at_a_time(session, connection_id)
    org = organization_id
    if session.scalar(
        select(AccountReading.id).where(
            AccountReading.organization_id == org, AccountReading.scan_id == scan_id
        )
    ):
        return
    last = _last_whole(session, org, connection_id)
    if last is not None and last.read_at >= read_at:
        return
    rows = {
        row.external_id: row
        for row in session.scalars(
            select(SystemAccount).where(
                SystemAccount.organization_id == org, SystemAccount.connection_id == connection_id
            )
        )
    }
    reason = found.reason
    if found.complete and not found.accounts:
        reason = "empty"  # whoever connected the system has an account: it was not read
    reading = AccountReading(
        id=uuid.uuid4(),
        organization_id=org,
        connection_id=connection_id,
        scan_id=scan_id,
        read_at=read_at,
        reason=reason,
        total=0 if reason else len(found.accounts),
    )
    session.add(reading)
    session.flush()
    if reason:
        return
    changes = compare({key: _known(row) for key, row in rows.items()}, found.accounts)
    _apply(session, org, reading, rows, found.accounts)
    if last is not None:
        _propose(session, org, reading, rows, changes)


def _apply(
    session: Session,
    org: uuid.UUID,
    reading: AccountReading,
    rows: dict[str, SystemAccount],
    accounts: Sequence[Account],
) -> None:
    same: list[uuid.UUID] = []
    for found in accounts:
        row = rows.get(found.id)
        if row is None:
            row = SystemAccount(
                id=uuid.uuid4(),
                organization_id=org,
                connection_id=reading.connection_id,
                external_id=found.id,
                first_seen_at=reading.read_at,
                last_seen_at=reading.read_at,
                **_values(found),
            )
            session.add(row)
            rows[found.id] = row
        elif _known(row) == Known(found):
            same.append(row.id)
        else:
            for name, value in _values(found).items():
                setattr(row, name, value)
            row.last_seen_at, row.gone_at = reading.read_at, None
    present = {found.id for found in accounts}
    for key, row in rows.items():
        if key not in present and row.gone_at is None:
            row.gone_at = reading.read_at
    session.flush()
    if same:  # most of them, every day: one statement
        session.execute(
            update(SystemAccount)
            .where(SystemAccount.organization_id == org, SystemAccount.id.in_(same))
            .values(last_seen_at=reading.read_at)
            .execution_options(synchronize_session=False)
        )


def _propose(
    session: Session,
    org: uuid.UUID,
    reading: AccountReading,
    rows: dict[str, SystemAccount],
    changes: Sequence[Change],
) -> None:
    session.add_all(
        AccountChange(
            organization_id=org,
            connection_id=reading.connection_id,
            account_id=rows[change.account_id].id,
            reading_id=reading.id,
            kind=change.kind,
            roles=list(change.roles),
            detected_at=reading.read_at,
        )
        for change in changes
    )
    session.flush()


def expire_accounts(session: Session, organization_id: uuid.UUID, *, now: datetime) -> int:
    """Erase the accounts last seen 24 months ago, with their changes; returns how many went.

    For the daily job. The database decides what may go: its `retention` policies hide a younger
    account and its changes from DELETE, so a wrong `now` deletes nothing sooner (ADR-012).
    """
    limit = datetime.combine(add_months(now.date(), -RETENTION_MONTHS), now.timetz())
    old = select(SystemAccount.id).where(
        SystemAccount.organization_id == organization_id, SystemAccount.last_seen_at < limit
    )
    session.execute(
        delete(AccountChange)
        .where(AccountChange.organization_id == organization_id, AccountChange.account_id.in_(old))
        .execution_options(synchronize_session=False)
    )
    gone = session.execute(
        delete(SystemAccount)
        .where(SystemAccount.organization_id == organization_id, SystemAccount.last_seen_at < limit)
        .execution_options(synchronize_session=False)
    )
    return cast(CursorResult[Any], gone).rowcount


# --- one account, for other records --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AccountPresence:
    """What the last whole reading of a system says of one account.

    `absent` only when that reading was whole and the account had been seen before. `unknown` is
    everything Grulla cannot tell: never read, never seen, or more than one account by that name.
    """

    state: Presence
    read_at: datetime | None = None
    reading_id: uuid.UUID | None = None


def account_presence(
    session: Session, organization_id: uuid.UUID, connection_id: uuid.UUID, account: str
) -> AccountPresence:
    """`account` is the email, the system's own id or, if neither is one, the person's name."""
    last = _last_whole(session, organization_id, connection_id)
    if last is None:
        return AccountPresence("unknown")
    wanted = collapse(account).lower()
    named: list[ColumnElement[bool]] = [
        or_(func.lower(SystemAccount.email) == wanted, SystemAccount.external_id == account),
        func.lower(SystemAccount.name) == wanted,
    ]
    for matches in named if wanted else []:
        found = session.scalars(
            select(SystemAccount)
            .where(
                SystemAccount.organization_id == organization_id,
                SystemAccount.connection_id == connection_id,
                matches,
            )
            .limit(2)
        ).all()
        if len(found) == 1:
            state: Presence = "seen"
            if found[0].gone_at is not None:
                state = "absent"
            elif found[0].enabled is False:
                state = "disabled"
            return AccountPresence(state, last.read_at, last.id)
        if found:
            break
    return AccountPresence("unknown", last.read_at, last.id)


# --- what people read ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _System:
    connection_id: uuid.UUID
    provider: str
    name: str  # the product's
    account: str  # which of the organization's accounts in it


def _systems(session: Session, org: uuid.UUID) -> dict[uuid.UUID, _System]:
    """The connections whose accounts still count, in the order they were made."""
    ended = ended_connection_ids(session, org)
    out = {}
    for c in list_connections(session):
        if c.id not in ended:
            name = provider_name(c.provider)
            out[c.id] = _System(
                c.id, c.provider, name, "" if c.display_name == name else c.display_name
            )
    return out


def _still_active(org: uuid.UUID, systems: dict[uuid.UUID, _System]) -> ColumnElement[bool]:
    """An account that works in an application while its person's account in the directory does
    not: gone or disabled there, and working in no other directory. Matched by email."""
    directories = [s.connection_id for s in systems.values() if s.provider in CONSENTED]
    there = aliased(SystemAccount)
    email = func.lower(there.email)
    # Worked out once, not once per account: a directory can hold thousands. As a plain IN, Postgres
    # turns it into a join and, with no statistics yet, works it out again for each account.
    stopped = (
        select(email)
        .where(
            there.organization_id == org, there.connection_id.in_(directories), there.email != ""
        )
        .group_by(email)
        .having(~func.bool_or(_live(there)))
    )
    return and_(
        _live(SystemAccount),
        SystemAccount.connection_id.not_in(directories),
        func.lower(SystemAccount.email).in_(stopped).is_(True),
    )


class AccountSystem(BaseModel):
    connection_id: uuid.UUID
    provider: str
    name: str
    account: str
    state: SystemState
    read_at: datetime | None  # the last whole reading: every figure below is from that day
    unread_at: datetime | None  # a later one that could not be read whole
    unread_reason: UnreadReason | None
    total: int
    disabled: int
    with_roles: int
    still_active: int
    pending: int


class SystemAccountOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    external_id: str
    state: AccountState
    state_known: bool  # false: the system does not say whether it is active
    opened_on: date | None
    roles: list[str]
    first_seen_at: datetime
    last_seen_at: datetime
    gone_at: datetime | None
    still_active: bool


class SystemAccounts(BaseModel):
    system: AccountSystem
    total: int
    accounts: list[SystemAccountOut]


class AccountChangeOut(BaseModel):
    id: uuid.UUID
    connection_id: uuid.UUID
    system: str
    kind: ChangeKind
    name: str
    email: str
    external_id: str
    roles: list[str]
    opened_on: date | None
    detected_at: datetime
    still_active_in: list[str]  # other systems where the same person can still enter
    outcome: Literal["confirmed", "unexpected"] | None
    happened_on: date | None
    reviewed_by: str | None  # their email; None once they left the organization
    reviewed_at: datetime | None


class AccountChanges(BaseModel):
    total: int
    changes: list[AccountChangeOut]


def _latest(session: Session, org: uuid.UUID, *, whole: bool) -> dict[uuid.UUID, AccountReading]:
    query = select(AccountReading).where(AccountReading.organization_id == org)
    if whole:
        query = query.where(AccountReading.reason.is_(None))
    rows = session.scalars(
        query.ext(distinct_on(AccountReading.connection_id)).order_by(
            AccountReading.connection_id, AccountReading.read_at.desc()
        )
    )
    return {row.connection_id: row for row in rows}


def account_systems(session: Session, org: uuid.UUID) -> list[AccountSystem]:
    systems = _systems(session, org)
    if not systems:
        return []
    whole, tried = _latest(session, org, whole=True), _latest(session, org, whole=False)
    present = SystemAccount.gone_at.is_(None)
    counts = {
        row[0]: row[1:]
        for row in session.execute(
            select(
                SystemAccount.connection_id,
                func.count().filter(present),
                func.count().filter(present, SystemAccount.enabled.is_(False)),
                func.count().filter(present, func.cardinality(SystemAccount.roles) > 0),
                func.count().filter(_still_active(org, systems)),
            )
            .where(SystemAccount.organization_id == org)
            .group_by(SystemAccount.connection_id)
        )
    }
    waiting = pending_changes(session, org)
    out = []
    for system in systems.values():
        last, attempt = whole.get(system.connection_id), tried.get(system.connection_id)
        unread = attempt if attempt is not None and attempt.reason is not None else None
        total, disabled, with_roles, still = counts.get(system.connection_id, (0, 0, 0, 0))
        state: SystemState = "read" if last is not None else "waiting"
        if last is None and not lists_accounts(system.provider):
            state = "not_listed"
        out.append(
            AccountSystem(
                connection_id=system.connection_id,
                provider=system.provider,
                name=system.name,
                account=system.account,
                state=state,
                read_at=last.read_at if last else None,
                unread_at=unread.read_at if unread else None,
                unread_reason=cast(UnreadReason, unread.reason) if unread else None,
                total=total,
                disabled=disabled,
                with_roles=with_roles,
                still_active=still,
                pending=waiting.get(system.connection_id, 0),
            )
        )
    return out


def pending_changes(session: Session, org: uuid.UUID) -> dict[uuid.UUID, int]:
    """Changes nobody has looked at, by connection, the ones that ended included."""
    rows = session.execute(
        select(AccountChange.connection_id, func.count())
        .where(AccountChange.organization_id == org, AccountChange.outcome.is_(None))
        .group_by(AccountChange.connection_id)
    )
    return {connection_id: count for connection_id, count in rows}


def systems_with_changes(session: Session, org: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    """The live connections that wait for a person, for the list of what needs attention."""
    waiting = pending_changes(session, org)
    if not waiting:
        return []
    systems = _systems(session, org).values()
    return [(s.connection_id, s.name) for s in systems if s.connection_id in waiting]


@router.get("/account-systems")
def list_account_systems(member: Person, session: DbSession) -> list[AccountSystem]:
    return account_systems(session, member.organization_id)


def _system(session: Session, org: uuid.UUID, connection_id: uuid.UUID) -> AccountSystem:
    for system in account_systems(session, org):
        if system.connection_id == connection_id:
            return system
    raise HTTPException(404, detail={"code": "compliance.account_system_not_found"})


def _matches(q: str) -> ColumnElement[bool]:
    words_ = collapse(q).lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    like = f"%{words_}%"
    return or_(
        func.lower(SystemAccount.name).like(like),
        func.lower(SystemAccount.email).like(like),
        func.lower(SystemAccount.external_id).like(like),
    )


def _state(row: SystemAccount) -> AccountState:
    if row.gone_at is not None:
        return "gone"
    return "disabled" if row.enabled is False else "active"


@router.get("/account-systems/{connection_id}/accounts")
def list_system_accounts(  # noqa: PLR0913 - one parameter per filter of the list
    connection_id: uuid.UUID,
    member: Person,
    session: DbSession,
    q: Annotated[str, Query(max_length=200)] = "",
    state: Shown | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=PAGE)] = PAGE,
) -> SystemAccounts:
    org = member.organization_id
    system = _system(session, org, connection_id)
    still = _still_active(org, _systems(session, org))
    present = SystemAccount.gone_at.is_(None)
    shown: dict[str | None, ColumnElement[bool]] = {
        None: present,
        "active": _live(SystemAccount),
        "disabled": and_(present, SystemAccount.enabled.is_(False)),
        "gone": SystemAccount.gone_at.is_not(None),
        "with_roles": and_(present, func.cardinality(SystemAccount.roles) > 0),
        "still_active": still,
    }
    wanted = [
        SystemAccount.organization_id == org,
        SystemAccount.connection_id == connection_id,
        shown[state],
        *([_matches(q)] if q.strip() else []),
    ]
    total = session.scalar(select(func.count()).select_from(SystemAccount).where(*wanted)) or 0
    rows = session.execute(
        select(SystemAccount, still)
        .where(*wanted)
        .order_by(func.lower(SystemAccount.name), SystemAccount.email, SystemAccount.id)
        .offset(offset)
        .limit(limit)
    )
    return SystemAccounts(
        system=system,
        total=total,
        accounts=[
            SystemAccountOut(
                id=row.id,
                name=row.name,
                email=row.email,
                external_id=row.external_id,
                state=_state(row),
                state_known=row.enabled is not None or row.gone_at is not None,
                opened_on=row.opened_on,
                roles=row.roles,
                first_seen_at=row.first_seen_at,
                last_seen_at=row.last_seen_at,
                gone_at=row.gone_at,
                still_active=active,
            )
            for row, active in rows
        ],
    )


def _elsewhere(
    session: Session,
    org: uuid.UUID,
    systems: dict[uuid.UUID, _System],
    people: Iterable[tuple[AccountChange, SystemAccount]],
) -> dict[uuid.UUID, list[str]]:
    """By account that no longer works in a directory: where else its person can still enter."""
    stopped = {
        account.id: account.email.lower()
        for change, account in people
        if change.kind in ("left", "disabled")
        and account.email
        and not (account.gone_at is None and account.enabled is not False)
        and systems[account.connection_id].provider in CONSENTED
    }
    if not stopped:
        return {}
    found: dict[str, list[str]] = {}
    for email, connection_id in session.execute(
        select(func.lower(SystemAccount.email), SystemAccount.connection_id)
        .where(
            SystemAccount.organization_id == org,
            func.lower(SystemAccount.email).in_(set(stopped.values())),
            SystemAccount.connection_id.in_(systems),
            _live(SystemAccount),
        )
        .distinct()
    ):
        found.setdefault(email, []).append(systems[connection_id].name)
    return {key: sorted(found.get(email, [])) for key, email in stopped.items()}


@router.get("/account-changes")
def list_account_changes(  # noqa: PLR0913 - one parameter per filter of the list
    member: Person,
    session: DbSession,
    connection_id: uuid.UUID | None = None,
    reviewed: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=PAGE)] = PAGE,
) -> AccountChanges:
    """The changes that wait for a person, or the ones already looked at, newest first."""
    org = member.organization_id
    systems = _systems(session, org)
    wanted = [
        AccountChange.organization_id == org,
        AccountChange.connection_id.in_(systems),
        AccountChange.outcome.is_not(None) if reviewed else AccountChange.outcome.is_(None),
        *([AccountChange.connection_id == connection_id] if connection_id else []),
    ]
    total = session.scalar(select(func.count()).select_from(AccountChange).where(*wanted)) or 0
    newest = AccountChange.reviewed_at if reviewed else AccountChange.detected_at
    rows = [
        (change, account)
        for change, account in session.execute(
            select(AccountChange, SystemAccount)
            .join(SystemAccount, SystemAccount.id == AccountChange.account_id)
            .where(*wanted)
            .order_by(newest.desc(), func.lower(SystemAccount.name), AccountChange.id)
            .offset(offset)
            .limit(limit)
        )
    ]
    elsewhere = _elsewhere(session, org, systems, rows)
    emails = current_emails(session, {c.reviewed_by for c, _ in rows if c.reviewed_by})
    return AccountChanges(
        total=total,
        changes=[
            AccountChangeOut(
                id=change.id,
                connection_id=change.connection_id,
                system=systems[change.connection_id].name,
                kind=cast(ChangeKind, change.kind),
                name=account.name,
                email=account.email,
                external_id=account.external_id,
                roles=change.roles,
                opened_on=account.opened_on,
                detected_at=change.detected_at,
                still_active_in=elsewhere.get(account.id, []),
                outcome=cast(Literal["confirmed", "unexpected"] | None, change.outcome),
                happened_on=change.happened_on,
                reviewed_by=emails.get(change.reviewed_by) if change.reviewed_by else None,
                reviewed_at=change.reviewed_at,
            )
            for change, account in rows
        ],
    )


# --- what a person says about a change -----------------------------------------------------


class ConfirmIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_BATCH)
    happened_on: date | None = None  # None: the day the system gives, or the day Grulla saw it


class UnexpectedIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    note: str = Field(min_length=1, max_length=2000)  # why it should not have happened
    owner_user_id: uuid.UUID
    due_on: date

    _filled = field_validator("title", "note")(filled)


class ReviewedOut(BaseModel):
    reviewed: int
    pending: int  # still waiting in the same systems


def _open_changes(
    session: Session,
    org: uuid.UUID,
    systems: dict[uuid.UUID, _System],
    ids: Iterable[uuid.UUID],
) -> list[AccountChange]:
    """The changes among `ids` that nobody has looked at, locked until this transaction ends.

    Whoever reviews the last one of a system leaves the evidence, so two people take turns.
    """
    wanted = [
        AccountChange.organization_id == org,
        AccountChange.id.in_(set(ids)),
        AccountChange.connection_id.in_(systems),  # one that ended waits for nobody
    ]
    for connection_id in sorted(
        session.scalars(select(AccountChange.connection_id).where(*wanted).distinct())
    ):
        _one_at_a_time(session, connection_id)
    rows = session.scalars(
        select(AccountChange)
        .where(*wanted)
        .order_by(AccountChange.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if not rows:
        raise HTTPException(404, detail={"code": "compliance.account_change_not_found"})
    waiting = [row for row in rows if row.outcome is None]
    if not waiting:
        raise HTTPException(409, detail={"code": "compliance.account_change_reviewed"})
    return waiting


def _happened(change: AccountChange, account: SystemAccount) -> date:
    seen = local_day(change.detected_at)
    if change.kind == "joined" and account.opened_on is not None:
        return min(account.opened_on, seen)
    return seen


@router.post("/account-changes/confirm")
def confirm_account_changes(body: ConfirmIn, member: Person, session: DbSession) -> ReviewedOut:
    """These changes are right. One that somebody looked at meanwhile keeps what they said."""
    if body.happened_on is not None and body.happened_on > local_today():
        raise HTTPException(422, detail={"code": "compliance.account_change_in_future"})
    org = member.organization_id
    systems = _systems(session, org)
    changes = _open_changes(session, org, systems, body.ids)
    accounts = {
        a.id: a
        for a in session.scalars(
            select(SystemAccount).where(
                SystemAccount.organization_id == org,
                SystemAccount.id.in_({c.account_id for c in changes}),
            )
        )
    }
    now = datetime.now(UTC)
    for change in changes:
        change.outcome, change.reviewed_by, change.reviewed_at = "confirmed", member.user_id, now
        change.happened_on = body.happened_on or _happened(change, accounts[change.account_id])
    session.flush()
    for connection_id, count in Counter(c.connection_id for c in changes).items():
        record(
            session,
            organization_id=org,
            action="account_changes.confirmed",
            target_type="connection",
            target_id=str(connection_id),
            actor_user_id=member.user_id,
            metadata={"changes": count},
        )
    return _reviewed(session, member, systems, changes)


@router.post("/account-changes/{change_id}/unexpected", status_code=201)
def report_account_change(
    change_id: uuid.UUID, body: UnexpectedIn, member: Person, session: DbSession
) -> ReviewedOut:
    """This should not have happened: a corrective action says who puts it right, in the system."""
    org = member.organization_id
    systems = _systems(session, org)
    [change] = _open_changes(session, org, systems, [change_id])
    plan = ActionPlanIn(owner_user_id=body.owner_user_id, due_on=body.due_on)
    action = add_action(session, member, Parent(), plan, title=body.title, detail=body.note)
    change.outcome, change.action_id = "unexpected", action.id
    change.reviewed_by, change.reviewed_at = member.user_id, datetime.now(UTC)
    change.happened_on = local_day(change.detected_at)
    session.flush()
    record(
        session,
        organization_id=org,
        action="account_change.unexpected",
        target_type="account_change",
        target_id=str(change.id),
        actor_user_id=member.user_id,
        metadata={"kind": change.kind, "action": str(action.id)},
    )
    return _reviewed(session, member, systems, [change])


def _reviewed(
    session: Session,
    member: Member,
    systems: dict[uuid.UUID, _System],
    changes: Sequence[AccountChange],
) -> ReviewedOut:
    touched = {c.connection_id for c in changes}
    waiting = pending_changes(session, member.organization_id)
    for connection_id in touched - waiting.keys():
        _settle(session, member, systems[connection_id])
    return ReviewedOut(reviewed=len(changes), pending=sum(waiting.get(key, 0) for key in touched))


def _settle(session: Session, member: Member, system: _System) -> None:
    """Nothing waits in this system: the evidence says how many changes there were, and no name."""
    org = member.organization_id
    now = datetime.now(UTC)
    counts: Counter[str] = Counter()
    for kind, outcome in session.execute(
        update(AccountChange)
        .where(
            AccountChange.organization_id == org,
            AccountChange.connection_id == system.connection_id,
            AccountChange.outcome.is_not(None),
            AccountChange.settled_at.is_(None),
        )
        .values(settled_at=now)
        .returning(AccountChange.kind, AccountChange.outcome)
        .execution_options(synchronize_session=False)
    ):
        counts[kind] += 1
        counts[str(outcome)] += 1
    who, lang = signer(session, org, member.user_id)
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=ACCESS_CONTROL,
        title=words(lang, "routines.account_changes_title").format(system=system.name),
        statement=words(lang, "routines.account_changes_reviewed").format(
            system=system.name,
            total=counts["confirmed"] + counts["unexpected"],
            joined=counts["joined"] + counts["returned"],
            left=counts["left"],
            disabled=counts["disabled"],
            enabled=counts["enabled"],
            roles=counts["role_gained"] + counts["role_lost"],
            unexpected=counts["unexpected"],
            date=local_day(now).isoformat(),
            who=who,
        ),
    )


# --- an access review from a reading -------------------------------------------------------


class ReadReviewIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_on: date | None = None
    only_with_roles: bool = False

    _filled = field_validator("title")(filled)


def _entry(row: SystemAccount) -> AccountIn:
    account = row.email or row.name or row.external_id
    said = [row.name if row.name != account else "", ", ".join(row.roles)]
    if row.enabled is False:
        said.append("Disabled")
    return AccountIn(account=account, detail=" · ".join(filter(None, said))[:200])


@router.post("/account-systems/{connection_id}/access-review", status_code=201)
def start_review_from_reading(
    connection_id: uuid.UUID,
    body: ReadReviewIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> AccessReviewOut:
    """An access review with the accounts of the last whole reading, ready to decide."""
    org = member.organization_id
    system = _system(session, org, connection_id)
    last = _last_whole(session, org, connection_id)
    rows = session.scalars(
        select(SystemAccount)
        .where(
            SystemAccount.organization_id == org,
            SystemAccount.connection_id == connection_id,
            SystemAccount.gone_at.is_(None),
            *([func.cardinality(SystemAccount.roles) > 0] if body.only_with_roles else []),
        )
        .order_by(func.lower(SystemAccount.email), SystemAccount.id)
        .limit(MAX_REVIEWED + 1)
    ).all()
    if last is None or not rows:
        raise HTTPException(409, detail={"code": "compliance.accounts_not_read"})
    if len(rows) > MAX_REVIEWED:
        raise HTTPException(409, detail={"code": "compliance.accounts_too_many"})
    name = f"{system.name} ({system.account})" if system.account else system.name
    return start_access_review(
        session,
        org,
        member.user_id,
        AccessReviewIn(
            title=body.title,
            system=name[:200],
            due_on=body.due_on,
            accounts=[_entry(row) for row in rows],
        ),
        reading=(connection_id, last.id),
    )
