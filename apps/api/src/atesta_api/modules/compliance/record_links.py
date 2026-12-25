"""Which record names which (linked-records spec, #736): what a service depends on, what an incident
is about, and so which services would stop if a supplier or an asset fails.

Grulla shows what depends on what, as people recorded it; it never says that a service has stopped
(ADR-005). Names are customer content: returned to members, never logged or copied into audit
metadata.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Literal, cast

from atesta_core.links import dependents
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.asset_inventory import current_assets
from atesta_api.modules.compliance.continuity import (
    ContinuitySummary,
    ContinuityTestOutcome,
    continuity_summaries,
)
from atesta_api.modules.compliance.models import (
    RECORD_LINKS,
    Incident,
    IncidentUpdate,
    RecordLink,
    RiskVersion,
    SupplierVersion,
)
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/record-links", tags=["compliance"])

type LinkedKind = Literal["supplier", "asset", "continuity", "incident", "risk"]
type _Ref = tuple[LinkedKind, uuid.UUID]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class RecordLinkIn(BaseModel):
    from_kind: LinkedKind
    from_id: uuid.UUID
    to_kind: LinkedKind
    to_id: uuid.UUID
    linked: bool  # False takes the link away


class LinkedRecord(BaseModel):
    kind: LinkedKind
    id: uuid.UUID
    name: str
    ended: bool  # out of use, or closed


class StoppedService(BaseModel):
    id: uuid.UUID
    name: str
    tolerated_minutes: int
    rto_minutes: int
    approved: bool  # its analysis and plan, as they are now
    last_test: ContinuityTestOutcome | None
    through: list[str]  # what the failure passes through, from the supplier or asset to the service


class RecordLinks(BaseModel):
    links: list[LinkedRecord]  # what this record names
    linked_from: list[LinkedRecord]  # what names this record
    choices: list[LinkedRecord]  # what it can still name; empty for who only reads
    stops: list[StoppedService]  # the soonest tolerated downtime first


@dataclass(frozen=True, slots=True)
class _Named:
    name: str
    ended: bool


type _Records = dict[_Ref, _Named]


def _records(session: Session, org: uuid.UUID, services: Iterable[ContinuitySummary]) -> _Records:
    """Every record that can name another or be named, with the name it has now."""
    suppliers = (
        select(SupplierVersion)
        .where(SupplierVersion.organization_id == org)
        .ext(distinct_on(SupplierVersion.supplier_id))
        .order_by(
            SupplierVersion.supplier_id,
            SupplierVersion.recorded_at.desc(),
            SupplierVersion.id.desc(),
        )
    )
    risks = (
        select(RiskVersion)
        .where(RiskVersion.organization_id == org)
        .ext(distinct_on(RiskVersion.risk_id))
        .order_by(RiskVersion.risk_id, RiskVersion.recorded_at.desc(), RiskVersion.id.desc())
    )
    closed = select(IncidentUpdate.incident_id).where(
        IncidentUpdate.organization_id == org, IncidentUpdate.kind == "closed"
    )
    incidents = select(Incident).where(Incident.organization_id == org)
    out: _Records = {}
    for s in session.scalars(suppliers):
        out["supplier", s.supplier_id] = _Named(s.name, s.ended_on is not None)
    for i, asset in current_assets(session, org).items():
        out["asset", i] = _Named(asset.name, asset.ended_on is not None)
    for service in services:
        out["continuity", service.id] = _Named(service.name, service.ended_on is not None)
    for r in session.scalars(risks):
        out["risk", r.risk_id] = _Named(r.title, r.status == "closed")
    done = set(session.scalars(closed))
    for incident in session.scalars(incidents):
        out["incident", incident.id] = _Named(incident.title, incident.id in done)
    return out


def current_links(session: Session, org: uuid.UUID) -> dict[_Ref, list[_Ref]]:
    """What each record names today."""
    rows = session.scalars(
        select(RecordLink)
        .where(RecordLink.organization_id == org)
        .ext(
            distinct_on(
                RecordLink.from_kind, RecordLink.from_id, RecordLink.to_kind, RecordLink.to_id
            )
        )
        .order_by(
            RecordLink.from_kind,
            RecordLink.from_id,
            RecordLink.to_kind,
            RecordLink.to_id,
            RecordLink.recorded_at.desc(),
            RecordLink.id.desc(),
        )
    )
    out: dict[_Ref, list[_Ref]] = defaultdict(list)
    for r in rows:
        if not r.removed:  # the CHECK on the kinds keeps both columns to LinkedKind
            source, target = cast(LinkedKind, r.from_kind), cast(LinkedKind, r.to_kind)
            out[source, r.from_id].append((target, r.to_id))
    return out


def _stops(
    ref: _Ref,
    names: dict[_Ref, list[_Ref]],
    records: _Records,
    services: Iterable[ContinuitySummary],
) -> list[StoppedService]:
    """The services in use that depend on the record or, for an incident, on what it names."""
    if ref[0] in ("supplier", "asset"):
        failed = [ref]
    elif ref[0] == "incident":
        failed = [r for r in names.get(ref, []) if r[0] in ("supplier", "asset")]
    else:
        return []
    depends_on = {
        source: targets
        for source, targets in names.items()
        if source[0] in ("asset", "continuity") and not records[source].ended
    }
    reached = dependents(depends_on, failed)
    named = set(names.get(ref, []))
    stopped = [
        StoppedService(
            id=s.id,
            name=s.name,
            tolerated_minutes=s.tolerated_minutes,
            rto_minutes=s.rto_minutes,
            approved=s.approval is not None,
            last_test=s.last_test.outcome if s.last_test else None,
            through=[records[r].name for r in reached["continuity", s.id]],
        )
        for s in services
        if ("continuity", s.id) in reached and ("continuity", s.id) not in named
    ]
    return sorted(stopped, key=lambda s: s.tolerated_minutes)  # by name within the same time


def _listed(refs: Iterable[_Ref], records: _Records) -> list[LinkedRecord]:
    found = [
        LinkedRecord(kind=ref[0], id=ref[1], name=records[ref].name, ended=records[ref].ended)
        for ref in refs
    ]
    return sorted(found, key=lambda r: (r.kind, r.name.casefold(), str(r.id)))


def _read(session: Session, member: Member, ref: _Ref) -> RecordLinks:
    org = member.organization_id
    services = continuity_summaries(session, org)
    records = _records(session, org, services)
    if ref not in records:
        raise _error(404, "compliance.record_not_found")
    names = current_links(session, org)
    mine = names.get(ref, [])
    choices: list[_Ref] = []
    if member.role != Role.AUDITOR:
        above = dependents(names, [ref])  # what depends on this cannot be what it depends on
        choices = [
            r
            for r, found in records.items()
            if r[0] in RECORD_LINKS.get(ref[0], ())
            and not found.ended
            and r != ref
            and r not in mine
            and r not in above
        ]
    return RecordLinks(
        links=_listed(mine, records),
        linked_from=_listed((r for r, to in names.items() if ref in to), records),
        choices=_listed(choices, records),
        stops=_stops(ref, names, records, services),
    )


@router.get("/{kind}/{record_id}")
def read_record_links(
    kind: LinkedKind,
    record_id: uuid.UUID,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> RecordLinks:
    return _read(session, member, (kind, record_id))


@router.post("", status_code=201)
def set_record_link(
    body: RecordLinkIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> RecordLinks:
    """Adds the link or takes it away; asking for what already is records nothing. A closed
    incident can still change: its cause is often known later."""
    org = member.organization_id
    source, target = (body.from_kind, body.from_id), (body.to_kind, body.to_id)
    if body.to_kind not in RECORD_LINKS.get(body.from_kind, ()) or source == target:
        raise _error(422, "compliance.link_invalid")
    # One change at a time in the organization: two links could close a circle between them.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"record_links:{org}"},
    )
    records = _records(session, org, continuity_summaries(session, org))
    if source not in records or target not in records:
        raise _error(404, "compliance.record_not_found")
    names = current_links(session, org)
    if (target in names.get(source, [])) != body.linked:
        if body.linked and records[target].ended:
            raise _error(409, "compliance.link_ended")
        if body.linked and target in dependents(names, [source]):
            raise _error(422, "compliance.link_circle")
        session.add(
            RecordLink(
                organization_id=org,
                **body.model_dump(exclude={"linked"}),
                removed=not body.linked,
                recorded_by=member.user_id,
                recorded_at=func.clock_timestamp(),  # after the lock: the last change is the latest
            )
        )
        session.flush()
        record(
            session,
            organization_id=org,
            action="record_link.added" if body.linked else "record_link.removed",
            target_type=body.from_kind,
            target_id=str(body.from_id),
            actor_user_id=member.user_id,
            metadata={"to_kind": body.to_kind, "to_id": str(body.to_id)},
        )
    return _read(session, member, source)
