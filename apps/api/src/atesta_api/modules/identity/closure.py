"""Organization export, pause and closure request (organization-closure and customer-experience
specs). Owners only.

The export reads every tenant table under the organization's RLS context; erasure itself is an
operator command (erasure.py), never an API call.
"""

import base64
import json
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import Table, func, select, tuple_, update
from sqlalchemy.orm import Session

from atesta_api.modules.identity.deps import (
    CurrentCaller,
    Member,
    error,
    member_read,
    require_role,
)
from atesta_api.modules.identity.models import Membership, Role, User
from atesta_api.platform.audit import record
from atesta_api.platform.db import Base, DbSession
from atesta_api.platform.queue import defer
from atesta_api.platform.tables import TENANT
from atesta_api.platform.tenancy import Organization

router = APIRouter(prefix="/orgs/{org_id}")  # mounted under /v1 by routes.py

GRACE = timedelta(days=30)
CLOSURE_TASK = "atesta:email_closure"  # the worker's namespaced name; a worker test pins it
FORMAT = "grulla-organization-export/1"
BATCH = 1000  # rows of one table read at once
type Checked = AbstractContextManager[tuple[Session, Member]]
# Columns that only reference secrets, seal them or hash them. They never leave the database
# (CLAUDE.md rule 2).
EXCLUDED = {
    "invitations": {"token_sha256"},
    "api_tokens": {"token_sha256"},
    "training_campaigns": {"token_sha256"},
    "supplier_assessments": {"token_sha256"},
    "evidence_requests": {"token_sha256"},
    "chat_destinations": {"credential"},
    "connections": {"credential_ref", "verifier_credential_ref"},
}


def erase_after(requested_at: datetime | None) -> datetime | None:
    return None if requested_at is None else requested_at + GRACE


def _plain(value: object) -> str:
    """What JSON has no form for. The encoder asks only for those, inside arrays too."""
    if isinstance(value, uuid.UUID | Decimal):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, bytes):  # a small picture (consultancy-brand spec)
        return base64.b64encode(value).decode()
    raise TypeError(f"a column of type {type(value).__name__} has no form in the export")


@router.get("/export")
def export_organization(
    member: Annotated[Member, Depends(require_role(Role.OWNER))],
    caller: CurrentCaller,
    request: Request,
    session: DbSession,
) -> Response:
    """The whole organization as one JSON document, sent as it is read: five years of daily scans
    do not fit in the memory of the API (volume-performance spec)."""
    org_id = member.organization_id
    organization = session.get(Organization, org_id)
    if organization is None:
        raise error(404, "identity.not_found")
    members = session.execute(
        select(User.email, User.display_name)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == org_id)
        .order_by(User.email)
    ).all()
    tables = [Base.metadata.tables[name] for name in sorted(TENANT)]
    counted = select(
        *(
            select(func.count())
            .select_from(table)
            .where(table.c.organization_id == org_id)
            .scalar_subquery()
            .label(table.name)
            for table in tables
        )
    )
    rows = session.execute(counted).mappings().one()
    record(
        session,
        organization_id=org_id,
        action="organization.exported",
        target_type="organization",
        target_id=str(org_id),
        actor_user_id=member.user_id,
        metadata={f"rows.{name}": count for name, count in rows.items()},
    )
    head = {
        "format": FORMAT,
        "exported_at": datetime.now(UTC).isoformat(),
        "organization": {
            "id": str(organization.id),
            "name": organization.name,
            "created_at": organization.created_at.isoformat(),
        },
        "members": [{"email": e, "display_name": d} for e, d in members],
    }
    stamp = datetime.now(UTC).strftime("%Y%m%d")

    def checked() -> Checked:
        path = request.url.path
        return member_read(caller.sub, caller.user_id, org_id, path=path, minimum=Role.OWNER)

    return StreamingResponse(
        _document(checked, org_id, head, tables),
        media_type="application/json",
        headers={
            "content-disposition": f'attachment; filename="grulla-export-{org_id}-{stamp}.json"'
        },
    )


_ENCODER = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"), default=_plain)


def _json(value: object) -> str:
    return _ENCODER.encode(value)


def _document(
    checked: Callable[[], Checked], org_id: uuid.UUID, head: dict[str, Any], tables: list[Table]
) -> Iterator[str]:
    """One row per line. A download cut halfway is not valid JSON, so it never passes for whole."""
    yield "".join(
        f"{',' if n else '{'}\n{_json(k)}:{_json(v)}" for n, (k, v) in enumerate(head.items())
    )
    yield ',\n"tables":{'
    for n, table in enumerate(tables):
        yield f"{',' if n else ''}\n{_json(table.name)}:["
        first = True
        for rows in _batches(checked, org_id, table):
            yield ("" if first else ",") + ",".join(f"\n{_json(row)}" for row in rows)
            first = False
        yield "]"
    yield "\n}}\n"


def _batches(
    checked: Callable[[], Checked], org_id: uuid.UUID, table: Table
) -> Iterator[list[dict[str, Any]]]:
    """The organization's rows in primary key order. Each batch has a transaction of its own,
    which checks again that the person may export: whoever no longer may gets no further row."""
    hidden = EXCLUDED.get(table.name, set())
    key = [c for c in table.primary_key.columns if c.name != "organization_id"]
    query = select(table).where(table.c.organization_id == org_id).order_by(*key).limit(BATCH)
    after: tuple[Any, ...] | None = None
    while True:
        page = query if after is None else query.where(tuple_(*key) > after)
        with checked() as (session, _):
            rows = session.execute(page).mappings().all()
        if rows:
            yield [{k: v for k, v in row.items() if k not in hidden} for row in rows]
        if len(rows) < BATCH or not key:  # without another key column there is one row at most
            return
        after = tuple(rows[-1][c.name] for c in key)


class PauseOut(BaseModel):
    paused_at: datetime


@router.post("/pause")
def pause_organization(
    member: Annotated[Member, Depends(require_role(Role.OWNER))], session: DbSession
) -> PauseOut:
    """Read-only from now on: nothing is deleted, no scan runs and no notice is sent but those
    about the service. The trial and a closure under way keep their dates."""
    organization = session.get(Organization, member.organization_id, with_for_update=True)
    if organization is None:
        raise error(404, "identity.not_found")
    if organization.paused_at is None:
        organization.paused_at = datetime.now(UTC)
        session.flush()
        _record_pause(session, member, "organization.paused")
    return PauseOut(paused_at=organization.paused_at)


@router.delete("/pause", status_code=204)
def end_pause(
    member: Annotated[Member, Depends(require_role(Role.OWNER))], session: DbSession
) -> Response:
    ended = session.execute(
        update(Organization)
        .where(Organization.id == member.organization_id, Organization.paused_at.is_not(None))
        .values(paused_at=None)
        .returning(Organization.id)
    ).scalar()
    if ended is not None:  # a second click finds it ended already
        _record_pause(session, member, "organization.pause_ended")
    return Response(status_code=204)


def _record_pause(session: DbSession, member: Member, action: str) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="organization",
        target_id=str(member.organization_id),
        actor_user_id=member.user_id,
    )


def _email_owners(session: DbSession, org_id: uuid.UUID, event_id: uuid.UUID) -> None:
    """In this transaction: the owners read what this event says of the closure."""
    defer(
        session,
        CLOSURE_TASK,
        queue="notifications",
        organization_id=str(org_id),
        event_id=str(event_id),
    )


class ClosureIn(BaseModel):
    confirm_name: str = Field(max_length=300)


class ClosureOut(BaseModel):
    requested_at: datetime
    erase_after: datetime


@router.post("/closure", status_code=202)
def request_closure(
    body: ClosureIn,
    member: Annotated[Member, Depends(require_role(Role.OWNER))],
    session: DbSession,
) -> ClosureOut:
    organization = session.get(Organization, member.organization_id, with_for_update=True)
    if organization is None:
        raise error(404, "identity.not_found")
    if body.confirm_name != organization.name:
        raise error(422, "identity.closure_name_mismatch")
    if organization.closure_requested_at is None:
        organization.closure_requested_at = datetime.now(UTC)
        organization.closure_requested_by = member.user_id
        session.flush()
        event_id = record(
            session,
            organization_id=organization.id,
            action="organization.closure_requested",
            target_type="organization",
            target_id=str(organization.id),
            actor_user_id=member.user_id,
        )
        _email_owners(session, organization.id, event_id)
    requested = organization.closure_requested_at
    return ClosureOut(requested_at=requested, erase_after=requested + GRACE)


@router.delete("/closure", status_code=204)
def cancel_closure(
    member: Annotated[Member, Depends(require_role(Role.OWNER))], session: DbSession
) -> Response:
    closing = session.execute(
        select(Organization.closure_origin, Organization.closure_requested_at)
        .where(Organization.id == member.organization_id)
        .with_for_update()
    ).one()
    if closing.closure_origin == "operator":  # only an operator admin cancels it (owner answer 8)
        raise error(409, "identity.closure_by_operator")
    if closing.closure_requested_at is None:
        raise error(404, "identity.not_found")
    session.execute(
        update(Organization)
        .where(Organization.id == member.organization_id)
        .values(closure_requested_at=None, closure_requested_by=None)
    )
    event_id = record(
        session,
        organization_id=member.organization_id,
        action="organization.closure_cancelled",
        target_type="organization",
        target_id=str(member.organization_id),
        actor_user_id=member.user_id,
    )
    _email_owners(session, member.organization_id, event_id)
    return Response(status_code=204)
