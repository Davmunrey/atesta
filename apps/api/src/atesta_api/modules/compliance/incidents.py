"""Incident register with reporting clocks (recorded-routines spec, part B).

Clocks are framework-pack content (`reporting_clocks`, rule 9), read from the active catalog;
atesta_core.clocks computes their states. Atesta shows due times; whether a notification is owed,
and to whom, is the organization's decision (ADR-005).
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, cast

from atesta_core.clocks import ClockRule, ClockState, clock_states
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.goals import NotFollowed, not_followed_history
from atesta_api.modules.compliance.models import Framework, Incident, IncidentUpdate, Requirement
from atesta_api.modules.compliance.privacy_models import IncidentBreach
from atesta_api.modules.compliance.privacy_rules import find, privacy_rules
from atesta_api.modules.compliance.record_owners import record_owners
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.compliance.text import filled
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, require_member, require_role, signer
from atesta_api.modules.notifications.api import (
    ClockTiming,
    IncidentClocks,
    schedule_clock_notices,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language, words

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

INCIDENT_CONTROL = "ctl.incident_response"
CLOCK_SKEW = timedelta(minutes=5)

type UpdateKind = Literal["note", "clock", "closed", "classified", "situation"]
type RecordedKind = UpdateKind | Literal["rated"]  # rated: see incident_exchange.py


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


@dataclass(frozen=True, slots=True)
class ClockDef:
    rule: ClockRule
    framework_key: str
    framework_name: str
    requirement: str
    title_es: str
    title_en: str


def _own(key: str, name: str) -> str:
    """A name the clocks share, or the ref of a situation of this pack."""
    shared = name in ("significant", "personal_data", "aware", "classified")
    return name if shared else f"{key}:{name}"


def clock_defs(session: Session) -> list[ClockDef]:
    """Reporting clocks of the active packs, keyed `<framework>:<clock>`."""
    keys = [f.key for f in active_frameworks(session)]
    rows = session.execute(
        select(Framework.key, Framework.name, Framework.attributes)
        .where(Framework.key.in_(keys))
        .order_by(Framework.key)
    )
    out: list[ClockDef] = []
    for key, name, attributes in rows:
        for clock in attributes.get("reporting_clocks", []):
            after = clock.get("after")
            rule = ClockRule(
                ref=f"{key}:{clock['key']}",
                hours=clock.get("hours"),
                months=clock.get("months"),
                after=f"{key}:{after}" if after else None,
                needs=_own(key, clock["needs"]),
                starts=_own(key, clock.get("starts", "aware")),
                outer_limit_hours=clock.get("outer_limit_hours"),
                unless=tuple(f"{key}:{s}" for s in clock.get("unless", [])),
            )
            out.append(
                ClockDef(
                    rule, key, name, clock["requirement"], clock["title_es"], clock["title_en"]
                )
            )
    return out


class SituationOut(BaseModel):
    """A case with deadlines of its own that a framework names, with its official text. Only those
    of a framework the organization follows can be recorded."""

    ref: str
    framework_key: str
    framework_name: str
    title_es: str
    title_en: str
    after: str | None  # offered once this other one is recorded
    section: str
    text_es: str
    text_en: str | None
    source: str
    followed: bool


def situations(session: Session, hidden: Collection[str] = ()) -> list[SituationOut]:
    """The situations of the active packs, keyed `<framework>:<situation>`, in the pack's order."""
    keys = [f.key for f in active_frameworks(session)]
    rows = session.execute(
        select(Framework.key, Framework.name, Framework.attributes)
        .where(Framework.key.in_(keys))
        .order_by(Framework.key)
    )
    return [
        SituationOut(
            ref=f"{key}:{found['key']}",
            framework_key=key,
            framework_name=name,
            title_es=found["title_es"],
            title_en=found["title_en"],
            after=f"{key}:{found['after']}" if found.get("after") else None,
            section=found["text"]["title_en"] or found["text"]["title_es"],
            text_es=found["text"]["official_text_es"],
            text_en=found["text"].get("official_text_en"),
            source=found["text"]["source"],
            followed=key not in hidden,
        )
        for key, name, attributes in rows
        for found in attributes.get("incident_situations", [])
    ]


class CriterionOut(BaseModel):
    needs: Literal["significant", "personal_data"]
    framework_key: str
    framework_name: str
    requirement: str
    title_es: str
    title_en: str | None
    text_es: str
    text_en: str | None
    source: str


def _known_and_past(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError("the time needs a time zone")
    if value > datetime.now(UTC) + CLOCK_SKEW:
        raise ValueError("the time is in the future")
    return value


class IncidentIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    aware_at: datetime
    significant: bool
    personal_data: bool
    classified_at: datetime | None = None  # classification as significant (#224)
    # Refs of the situations known from the start; a later one is an update with its time.
    situations: list[Annotated[str, Field(max_length=100)]] = Field(
        default_factory=list, max_length=20
    )

    @field_validator("title")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)

    _times = field_validator("aware_at", "classified_at")(_known_and_past)

    @model_validator(mode="after")
    def classified_when_significant(self) -> "IncidentIn":
        if self.classified_at is not None and not self.significant:
            raise ValueError("only a significant incident has a classification time")
        if self.classified_at is not None and self.classified_at < self.aware_at:
            raise ValueError("an incident is classified after the organization became aware")
        if len(set(self.situations)) != len(self.situations):
            raise ValueError("each situation is given once")
        return self


class UpdateIn(BaseModel):
    kind: UpdateKind
    clock: str | None = Field(default=None, max_length=100)
    note: str = Field(default="", max_length=2000)
    classified_at: datetime | None = None
    situation: str | None = Field(default=None, max_length=100)
    known_at: datetime | None = None

    _time = field_validator("classified_at", "known_at")(_known_and_past)

    @model_validator(mode="after")
    def clock_for_clocks(self) -> "UpdateIn":
        if (self.kind == "clock") != (self.clock is not None):
            raise ValueError("a clock update names its clock, and only it does")
        if (self.kind == "classified") != (self.classified_at is not None):
            raise ValueError("a classification gives its time, and only it does")
        given = (self.situation is not None, self.known_at is not None)
        if given != ((True, True) if self.kind == "situation" else (False, False)):
            raise ValueError("a situation gives its name and its time, and only it does")
        if self.kind == "note" and not self.note.strip():
            raise ValueError("a note needs text")
        return self


class ClockOut(BaseModel):
    ref: str
    framework_key: str
    framework_name: str
    requirement: str
    title_es: str
    title_en: str
    state: Literal["met", "running", "overdue", "waiting"]
    due_at: datetime | None
    met_at: datetime | None
    late: bool
    waits_for: str | None = None  # the situation that starts it, while it is not recorded


class RatingOut(BaseModel):
    """Class and impact in the words of a framework's incident file."""

    framework_key: str
    incident_class: str
    impact: str


class UpdateOut(BaseModel):
    kind: RecordedKind
    clock: str | None
    note: str
    recorded_at: datetime
    classified_at: datetime | None = None
    situation: str | None = None
    known_at: datetime | None = None
    rating: RatingOut | None = None


class UnfollowedFramework(BaseModel):
    key: str
    name: str


class IncidentSummary(BaseModel):
    id: uuid.UUID
    title: str
    aware_at: datetime
    classified_at: datetime | None  # when it was classified as significant, if recorded
    significant: bool
    personal_data: bool  # flagged, or a personal data breach was recorded later
    breach_recorded: bool  # what the breach was is documented (privacy-register spec)
    created_at: datetime
    closed_at: datetime | None
    next_due_at: datetime | None
    overdue: int
    # Frameworks the organization does not follow that also set deadlines for this incident.
    unfollowed: list[UnfollowedFramework]


class IncidentOut(IncidentSummary):
    clocks: list[ClockOut]
    updates: list[UpdateOut]


def _updates(session: Session, org: uuid.UUID, ids: Sequence[uuid.UUID]) -> list[IncidentUpdate]:
    return list(
        session.scalars(
            select(IncidentUpdate)
            .where(IncidentUpdate.organization_id == org, IncidentUpdate.incident_id.in_(ids))
            .order_by(IncidentUpdate.recorded_at, IncidentUpdate.id)
        )
    )


def _updates_by_incident(
    session: Session, org: uuid.UUID, incidents: Sequence[Incident]
) -> dict[uuid.UUID, list[IncidentUpdate]]:
    found: dict[uuid.UUID, list[IncidentUpdate]] = defaultdict(list)
    for update in _updates(session, org, [i.id for i in incidents]):
        found[update.incident_id].append(update)
    return found


def current_breaches(
    session: Session, org: uuid.UUID, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, IncidentBreach]:
    """The latest record of each incident's personal data breach (breaches.py writes them)."""
    rows = session.scalars(
        select(IncidentBreach)
        .where(IncidentBreach.organization_id == org, IncidentBreach.incident_id.in_(ids))
        .ext(distinct_on(IncidentBreach.incident_id))
        .order_by(
            IncidentBreach.incident_id,
            IncidentBreach.recorded_at.desc(),
            IncidentBreach.id.desc(),
        )
    )
    return {b.incident_id: b for b in rows}


def _classification(updates: list[IncidentUpdate]) -> IncidentUpdate | None:
    return next((u for u in updates if u.kind == "classified"), None)


def _clocks(
    incident: Incident,
    updates: list[IncidentUpdate],
    defs: list[ClockDef],
    breach: IncidentBreach | None,
) -> list[ClockOut]:
    """A person who records that a risk is unlikely, or that the organization is only the
    processor, stops the clocks that need personal data; one already met stays. Those clocks count
    from when it knew of the breach, if that came after the incident (#611)."""
    stopped = breach is not None and (breach.risk == "unlikely" or breach.role == "processor")
    met = {u.clock_ref: u.recorded_at for u in updates if u.clock_ref is not None}
    classified = _classification(updates)
    known_situations = {
        u.situation_ref: u.known_at for u in updates if u.situation_ref and u.known_at
    }
    known = breach.aware_at if breach is not None and breach.aware_at else incident.aware_at
    states: dict[str, ClockState] = {
        s.ref: s
        for personal in (False, True)
        for s in clock_states(
            [d.rule for d in defs if (d.rule.needs == "personal_data") is personal],
            aware_at=known if personal else incident.aware_at,
            significant=incident.significant or classified is not None,
            personal_data=incident.personal_data or breach is not None,
            met=met,
            now=datetime.now(UTC),
            classified_at=classified.classified_at if classified else None,
            situations=known_situations,
        )
    }
    return [
        ClockOut(
            ref=d.rule.ref,
            framework_key=d.framework_key,
            framework_name=d.framework_name,
            requirement=d.requirement,
            title_es=d.title_es,
            title_en=d.title_en,
            state=s.state,
            due_at=s.due_at,
            met_at=s.met_at,
            late=s.late,
            waits_for=d.rule.starts if s.state == "waiting" and d.rule.after is None else None,
        )
        for d in defs
        if (s := states.get(d.rule.ref)) is not None
        and not (stopped and d.rule.needs == "personal_data" and s.state != "met")
    ]


def _followed(
    clocks: list[ClockOut], defs: list[ClockDef], hidden: Collection[str]
) -> tuple[list[ClockOut], list[UnfollowedFramework]]:
    """The clocks to show and the frameworks left out. The clocks of a significant incident,
    or of a situation, are those of the frameworks the organization follows. A personal data breach
    keeps its clock: that duty does not depend on choosing a framework. One
    already met is a record and stays."""
    chosen = {d.rule.ref for d in defs if d.rule.needs != "personal_data"}
    left_out = [
        c for c in clocks if c.framework_key in hidden and c.ref in chosen and c.state != "met"
    ]
    refs = {c.ref for c in left_out}
    names = {c.framework_key: c.framework_name for c in left_out}
    return (
        [c for c in clocks if c.ref not in refs],
        [UnfollowedFramework(key=key, name=name) for key, name in names.items()],
    )


def _rating(update: IncidentUpdate) -> RatingOut | None:
    if update.kind != "rated":
        return None
    return RatingOut.model_validate(update, from_attributes=True)


def _out(
    incident: Incident,
    updates: list[IncidentUpdate],
    defs: list[ClockDef],
    breach: IncidentBreach | None,
    dropped: NotFollowed = lambda _: set(),
) -> IncidentOut:
    """`dropped` says which frameworks the organization chose not to follow (home-goals spec). A
    closed incident keeps the choice of the day it was closed, as its evidence does."""
    closed = next((u.recorded_at for u in updates if u.kind == "closed"), None)
    clocks, unfollowed = _followed(_clocks(incident, updates, defs, breach), defs, dropped(closed))
    pending = [c.due_at for c in clocks if c.state in ("running", "overdue") and c.due_at]
    classified = _classification(updates)
    return IncidentOut(
        id=incident.id,
        title=incident.title,
        aware_at=incident.aware_at,
        classified_at=classified.classified_at if classified else None,
        significant=incident.significant or classified is not None,
        personal_data=incident.personal_data or breach is not None,
        breach_recorded=breach is not None,
        created_at=incident.created_at,
        closed_at=closed,
        next_due_at=None if closed else min(pending, default=None),
        overdue=0 if closed else sum(c.state == "overdue" for c in clocks),
        clocks=clocks,
        unfollowed=unfollowed,
        updates=[
            UpdateOut(
                kind=cast(RecordedKind, u.kind),
                clock=u.clock_ref,
                note=u.note,
                recorded_at=u.recorded_at,
                classified_at=u.classified_at,
                situation=u.situation_ref,
                known_at=u.known_at,
                rating=_rating(u),
            )
            for u in updates
        ],
    )


def _incident(session: Session, org: uuid.UUID, incident_id: uuid.UUID) -> Incident:
    row = session.scalar(
        select(Incident).where(Incident.organization_id == org, Incident.id == incident_id)
    )
    if row is None:
        raise _error(404, "compliance.incident_not_found")
    return row


def incident_state(session: Session, org: uuid.UUID, incident_id: uuid.UUID) -> IncidentOut:
    """One incident as it stands: its entries, its breach record and its clocks."""
    incident = _incident(session, org, incident_id)
    return _out(
        incident,
        _updates(session, org, [incident_id]),
        clock_defs(session),
        current_breaches(session, org, [incident_id]).get(incident_id),
        not_followed_history(session, org),
    )


def classified_at(session: Session, org: uuid.UUID, incident_id: uuid.UUID) -> datetime | None:
    """When the organization classified the incident as significant, if it recorded it."""
    found = _classification(_updates(session, org, [incident_id]))
    return found.classified_at if found else None


def open_incidents(
    session: Session,
    org: uuid.UUID,
    defs: list[ClockDef] | None = None,
    framework_key: str | None = None,
) -> list[IncidentOut]:
    """Open incidents with their clocks, for "Ahora". Closed ones are never read: they pile up
    with the years. `defs` are the catalog's clocks, when the caller already holds them. The
    clocks of `framework_key` count even when the organization does not follow it."""
    closed = select(IncidentUpdate.id).where(
        IncidentUpdate.organization_id == org,
        IncidentUpdate.incident_id == Incident.id,
        IncidentUpdate.kind == "closed",
    )
    incidents = session.scalars(
        select(Incident).where(Incident.organization_id == org, ~closed.exists())
    ).all()
    updates = _updates_by_incident(session, org, incidents)
    breaches = current_breaches(session, org, [i.id for i in incidents])
    if defs is None:
        defs = clock_defs(session)
    if not incidents:
        return []
    hidden = not_followed_history(session, org)(None) - {framework_key}
    return [_out(i, updates[i.id], defs, breaches.get(i.id), lambda _: hidden) for i in incidents]


def late_notices(
    session: Session,
    org: uuid.UUID,
    framework_key: str,
    since: date,
    also: Collection[uuid.UUID] = (),
) -> list[tuple[IncidentOut, int]]:
    """Incidents known since then, open or closed, and those in `also`, with the notices of this
    framework sent late or never sent in time (audit-rehearsal spec). Closing an
    incident does not undo a late notice."""
    defs = [d for d in clock_defs(session) if d.framework_key == framework_key]
    if not defs:
        return []
    incidents = session.scalars(
        select(Incident)
        .where(
            Incident.organization_id == org,
            or_(Incident.aware_at >= since, Incident.id.in_(also)),
        )
        .order_by(Incident.aware_at.desc(), Incident.id)
    ).all()
    updates = _updates_by_incident(session, org, incidents)
    breaches = current_breaches(session, org, [i.id for i in incidents])
    found = [_out(i, updates[i.id], defs, breaches.get(i.id)) for i in incidents]
    counted = [(i, sum(c.late or c.state == "overdue" for c in i.clocks)) for i in found]
    return [(i, late) for i, late in counted if late]


type Via = Mapping[str, str] | None  # an API key's audit metadata (api-keys-v2 spec)


def _timings(out: IncidentOut, defs: list[ClockDef]) -> list[ClockTiming]:
    hours = {d.rule.ref: d.rule.hours for d in defs}
    return [ClockTiming(ref=c.ref, due_at=c.due_at, hours=hours.get(c.ref)) for c in out.clocks]


def _schedule_notices(
    session: Session,
    incident: Incident,
    updates: list[IncidentUpdate],
    defs: list[ClockDef],
    breach: IncidentBreach | None,
) -> None:
    """Email owners and admins at each clock's milestones (notifications spec PR 2). The clocks of
    frameworks not followed are scheduled too: their job finds them hidden and sends nothing,
    unless the organization follows the framework again by then."""
    every = _out(incident, updates, defs, breach)
    if every.closed_at is None:
        schedule_clock_notices(
            session,
            incident.organization_id,
            incident.id,
            _timings(every, defs),
            now=datetime.now(UTC),
        )


def refresh_notices(session: Session, org: uuid.UUID, incident_id: uuid.UUID) -> None:
    """After a change that may start a clock; stopped clocks are dropped when their job runs."""
    _schedule_notices(
        session,
        _incident(session, org, incident_id),
        _updates(session, org, [incident_id]),
        clock_defs(session),
        current_breaches(session, org, [incident_id]).get(incident_id),
    )


def incident_clocks(
    session: Session, org: uuid.UUID, incident_id: uuid.UUID
) -> IncidentClocks | None:
    """One incident's clocks for the notify_clock job, recomputed at run time."""
    incident = session.scalar(
        select(Incident).where(Incident.organization_id == org, Incident.id == incident_id)
    )
    if incident is None:
        return None
    defs = clock_defs(session)
    out = incident_state(session, org, incident_id)
    timings = {t.ref: t for t in _timings(out, defs)}
    return IncidentClocks(
        incident_id=incident.id,
        title=incident.title,
        closed=out.closed_at is not None,
        owner_user_id=record_owners(session, org).get(("incident", incident_id)),
        clocks=[
            IncidentClocks.Clock(
                timing=timings[c.ref],
                state=c.state,
                title_es=c.title_es,
                title_en=c.title_en,
                framework_name=c.framework_name,
            )
            for c in out.clocks
        ],
    )


@router.post("/incidents", status_code=201)
def create_incident(
    body: IncidentIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> IncidentOut:
    return record_incident(session, member.organization_id, member.user_id, body)


def record_incident(
    session: Session,
    org: uuid.UUID,
    author: uuid.UUID,
    body: IncidentIn,
    via: Via = None,
    *,
    incident_id: uuid.UUID | None = None,
) -> IncidentOut:
    """With an id, sending the same form twice records one incident and answers the same."""
    if incident_id is not None:
        # The second waits for the first to finish.
        session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"{incident_id}"))))
        already = session.scalar(
            select(Incident.id).where(Incident.organization_id == org, Incident.id == incident_id)
        )
        if already is not None:
            return incident_state(session, org, already)
    incident = Incident(
        id=incident_id or uuid.uuid4(),
        organization_id=org,
        title=body.title,
        aware_at=body.aware_at,
        significant=body.significant,
        personal_data=body.personal_data,
        created_by=author,
    )
    session.add(incident)
    session.flush()
    session.refresh(incident)
    updates: list[IncidentUpdate] = []
    if body.classified_at is not None:
        updates.append(_classify(session, incident, author, body.classified_at))
    for ref in _in_order(session, org, body.situations):
        updates.append(_situation(session, incident, author, ref, body.aware_at))
    record(
        session,
        organization_id=org,
        action="incident.created",
        target_type="incident",
        target_id=str(incident.id),
        actor_user_id=author,
        metadata={
            "significant": body.significant,
            "personal_data": body.personal_data,
            "classified": body.classified_at is not None,
            **({"situations": ", ".join(body.situations)} if body.situations else {}),
            **(via or {}),
        },
    )
    defs = clock_defs(session)
    _schedule_notices(session, incident, updates, defs, None)
    return _out(incident, updates, defs, None, not_followed_history(session, org))


def _in_order(
    session: Session, org: uuid.UUID, refs: Collection[str], recorded: Collection[str] = ()
) -> list[str]:
    """The situations as the packs list them. Each must belong to a framework the organization
    follows, and one that follows another needs it recorded too."""
    if not refs:
        return []
    hidden = not_followed_history(session, org)(None)
    offered = {s.ref: s.after for s in situations(session, hidden) if s.followed}
    if any(ref not in offered for ref in refs):
        raise _error(422, "compliance.situation_unknown")
    if any(offered[ref] is not None and offered[ref] not in {*refs, *recorded} for ref in refs):
        raise _error(422, "compliance.situation_too_early")
    return [ref for ref in offered if ref in refs]


def _situation(
    session: Session, incident: Incident, author: uuid.UUID, ref: str, at: datetime, note: str = ""
) -> IncidentUpdate:
    """A situation of a framework pack and when it was known; once each per incident."""
    if at < incident.aware_at:
        raise _error(422, "compliance.situation_before_aware")
    update = IncidentUpdate(
        organization_id=incident.organization_id,
        incident_id=incident.id,
        kind="situation",
        situation_ref=ref,
        known_at=at,
        note=note.strip(),
        recorded_by=author,
    )
    session.add(update)
    session.flush()
    session.refresh(update)
    return update


def _classify(
    session: Session, incident: Incident, author: uuid.UUID, at: datetime, note: str = ""
) -> IncidentUpdate:
    """The time the organization classified the incident as significant; once per incident."""
    if at < incident.aware_at:
        raise _error(422, "compliance.classified_before_aware")
    update = IncidentUpdate(
        organization_id=incident.organization_id,
        incident_id=incident.id,
        kind="classified",
        classified_at=at,
        note=note.strip(),
        recorded_by=author,
    )
    session.add(update)
    session.flush()
    session.refresh(update)
    return update


@router.get("/incidents")
def list_incidents(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[IncidentSummary]:
    org = member.organization_id
    incidents = list(
        session.scalars(
            select(Incident)
            .where(Incident.organization_id == org)
            .order_by(Incident.aware_at.desc(), Incident.id)
        )
    )
    updates = _updates_by_incident(session, org, incidents)
    breaches = current_breaches(session, org, [i.id for i in incidents])
    defs = clock_defs(session)
    dropped = not_followed_history(session, org)
    return [
        IncidentSummary(
            **_out(i, updates[i.id], defs, breaches.get(i.id), dropped).model_dump(
                exclude={"clocks", "updates"}
            )
        )
        for i in incidents
    ]


@router.get("/incidents/criteria")
def incident_criteria(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[CriterionOut]:
    """The official text that explains each incident flag, from the active packs. Atesta shows the
    text; whether an incident meets it is the organization's decision (ADR-005)."""
    del member  # any member may read the catalog text
    keys = [f.key for f in active_frameworks(session)]
    rows = session.execute(
        select(Framework.key, Framework.name, Framework.attributes)
        .where(Framework.key.in_(keys))
        .order_by(Framework.key)
    )
    out: list[CriterionOut] = []
    for key, name, attributes in rows:
        for criterion in attributes.get("incident_criteria", []):
            if criterion.get("text"):
                inline = criterion["text"]
                out.append(
                    CriterionOut(
                        needs=criterion["needs"],
                        framework_key=key,
                        framework_name=name,
                        requirement=inline["section"],
                        title_es=inline["title_es"],
                        title_en=inline.get("title_en"),
                        text_es=inline["official_text_es"],
                        text_en=inline.get("official_text_en"),
                        source=inline["source"],
                    )
                )
                continue
            requirement = session.scalar(
                select(Requirement).where(
                    Requirement.framework_key == key,
                    Requirement.code == criterion["requirement"],
                    Requirement.retired_at.is_(None),
                )
            )
            if requirement is None:
                continue
            out.append(
                CriterionOut(
                    needs=criterion["needs"],
                    framework_key=key,
                    framework_name=name,
                    requirement=requirement.code,
                    title_es=requirement.title_es,
                    title_en=requirement.title_en,
                    text_es=requirement.attributes.get("official_text_es", ""),
                    text_en=requirement.attributes.get("official_text_en"),
                    source=requirement.source,
                )
            )
    return out


@router.get("/incidents/situations")
def incident_situations(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[SituationOut]:
    """Cases with deadlines of their own in the active frameworks, and which can be recorded."""
    return situations(session, not_followed_history(session, member.organization_id)(None))


@router.get("/incidents/{incident_id}")
def read_incident(
    incident_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> IncidentOut:
    return incident_state(session, member.organization_id, incident_id)


def _breach_sentence(lang: Language, breach: IncidentBreach) -> str:
    def say(key: str, **values: object) -> str:
        return words(lang, f"privacy.breach.{key}").format(**values)

    excepted = find(privacy_rules().breach_exceptions, breach.not_told_reason)
    told = (
        say("people_told", date=breach.people_told_on.isoformat())
        if breach.people_told_on
        else say("controller_told", date=breach.controller_told_on.isoformat())
        if breach.controller_told_on
        else say(
            "excepted",
            title=excepted.title_en if lang == "en" else excepted.title_es,
            cite=excepted.cite_en if lang == "en" else excepted.cite_es,
        )
        if excepted
        else say("nobody_told")
    )
    return say(
        "closed",
        role=say(f"role.{breach.role}"),
        nature=", ".join(say(f"nature.{n}") for n in breach.nature),
        risk=say(f"risk.{breach.risk or 'not_assessed'}"),
        told=told,
    )


def _closing_statement(
    lang: Language,
    incident: Incident,
    state: IncidentOut,
    at: datetime,
    email: str,
    breach: IncidentBreach | None,
    named: Mapping[str, SituationOut],
) -> str:
    parts = [
        words(lang, "routines.incident_closed").format(
            title=incident.title,
            aware=incident.aware_at.isoformat(timespec="minutes"),
            date=at.isoformat(timespec="minutes"),
            email=email,
        )
    ]
    for update in state.updates:
        if update.situation is not None and update.known_at is not None:
            found = named.get(update.situation)
            title = (found.title_en if lang == "en" else found.title_es) if found else ""
            parts.append(
                words(lang, "routines.incident_situation").format(
                    situation=title or update.situation,
                    framework=found.framework_name if found else "—",
                    at=update.known_at.isoformat(timespec="minutes"),
                )
            )
    for clock in state.clocks:
        title = clock.title_en if lang == "en" else clock.title_es
        if clock.met_at is None:
            parts.append(
                words(lang, "routines.incident_clock_open").format(
                    clock=title, framework=clock.framework_name
                )
            )
            continue
        timing = words(
            lang, "routines.incident_late" if clock.late else "routines.incident_on_time"
        )
        parts.append(
            words(lang, "routines.incident_clock_met").format(
                clock=title,
                framework=clock.framework_name,
                at=clock.met_at.isoformat(timespec="minutes"),
                timing=timing,
            )
        )
    if state.unfollowed:
        parts.append(
            words(lang, "routines.incident_unfollowed").format(
                frameworks=", ".join(f.name for f in state.unfollowed)
            )
        )
    if breach is not None:
        parts.append(_breach_sentence(lang, breach))
    return " ".join(parts)


@router.post("/incidents/{incident_id}/updates", status_code=201)
def add_update(
    incident_id: uuid.UUID,
    body: UpdateIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> IncidentOut:
    return add_incident_update(session, member.organization_id, member.user_id, incident_id, body)


def add_incident_update(
    session: Session,
    org: uuid.UUID,
    author: uuid.UUID,
    incident_id: uuid.UUID,
    body: UpdateIn,
    via: Via = None,
) -> IncidentOut:
    incident = _incident(session, org, incident_id)
    defs = clock_defs(session)
    breach = current_breaches(session, org, [incident_id]).get(incident_id)
    dropped = not_followed_history(session, org)
    before = _out(incident, _updates(session, org, [incident_id]), defs, breach, dropped)
    if before.closed_at is not None:
        raise _error(409, "compliance.incident_closed")
    if body.kind == "clock":
        clock = next((c for c in before.clocks if c.ref == body.clock), None)
        if clock is None:
            raise _error(422, "compliance.clock_unknown")
        if clock.state == "met":
            raise _error(409, "compliance.clock_met")
        if clock.state == "waiting":
            raise _error(409, "compliance.clock_waiting")
    if body.kind == "classified":
        if before.classified_at is not None:
            raise _error(409, "compliance.incident_classified")
        at = cast(datetime, body.classified_at)  # UpdateIn requires it for this kind
        update = _classify(session, incident, author, at, body.note)
    elif body.kind == "situation":
        ref, known = cast(str, body.situation), cast(datetime, body.known_at)
        recorded = [u.situation for u in before.updates if u.situation is not None]
        if ref in recorded:
            raise _error(409, "compliance.situation_recorded")
        _in_order(session, org, [ref], recorded)
        update = _situation(session, incident, author, ref, known, body.note)
    else:
        update = IncidentUpdate(
            organization_id=org,
            incident_id=incident_id,
            kind=body.kind,
            clock_ref=body.clock,
            note=body.note.strip(),
            recorded_by=author,
        )
        session.add(update)
        session.flush()
        session.refresh(update)
    updates = _updates(session, org, [incident_id])
    after = _out(incident, updates, defs, breach, dropped)
    if body.kind == "closed":
        named = {s.ref: s for s in situations(session)}
        email, lang = signer(session, org, author)
        record_attestation(
            session,
            organization_id=org,
            author=author,
            control_key=INCIDENT_CONTROL,
            title=words(lang, "routines.incident_title").format(title=incident.title),
            statement=_closing_statement(
                lang, incident, after, update.recorded_at, email, breach, named
            ),
        )
    record(
        session,
        organization_id=org,
        action=f"incident.{'clock_met' if body.kind == 'clock' else body.kind}",
        target_type="incident",
        target_id=str(incident_id),
        actor_user_id=author,
        metadata={
            **({"clock": body.clock} if body.clock else {}),
            **({"situation": body.situation} if body.situation else {}),
            **(via or {}),
        },
    )
    _schedule_notices(session, incident, updates, defs, breach)
    return after
