"""The personal data breach of an incident (privacy-register spec, #611).

It extends the incident register: what happened, who is affected, the risk as a person assessed it
and whether people were told. incidents.py reads the latest record to know which clocks apply.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.incidents import _known_and_past, incident_state, refresh_notices
from atesta_api.modules.compliance.privacy_models import IncidentBreach
from atesta_api.modules.compliance.privacy_rules import find, privacy_rules
from atesta_api.modules.compliance.suppliers import _not_future
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/incidents/{incident_id}/breach", tags=["compliance"]
)

NATURES = ("confidentiality", "integrity", "availability")
type Nature = Literal["confidentiality", "integrity", "availability"]
type BreachRisk = Literal["unlikely", "likely", "high"]
type BreachRole = Literal["controller", "processor"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class BreachIn(BaseModel):
    aware_at: datetime | None = None  # when it knew of the breach; None: with the incident
    role: BreachRole
    nature: list[Nature] = Field(min_length=1, max_length=len(NATURES))
    facts: str = Field(min_length=1, max_length=2000)
    people: str = Field(default="", max_length=1000)
    people_count: int | None = Field(default=None, ge=0, le=2_000_000_000)
    data: str = Field(default="", max_length=1000)
    records_count: int | None = Field(default=None, ge=0, le=2_000_000_000)
    consequences: str = Field(default="", max_length=2000)
    measures: str = Field(default="", max_length=2000)
    risk: BreachRisk | None = None  # None while nobody has assessed it
    risk_reasoning: str = Field(default="", max_length=2000)
    controller_told_on: date | None = None
    people_told_on: date | None = None
    not_told_reason: str | None = Field(default=None, max_length=50)

    _required = field_validator("facts")(filled)
    _optional = field_validator("people", "data", "consequences", "measures", "risk_reasoning")(
        collapse
    )
    _past = field_validator("controller_told_on", "people_told_on")(_not_future)

    _known = field_validator("aware_at")(_known_and_past)

    @field_validator("nature")
    @classmethod
    def in_order(cls, value: list[Nature]) -> list[Nature]:
        return sorted(set(value), key=NATURES.index)

    @model_validator(mode="after")
    def coherent(self) -> "BreachIn":
        if self.risk is not None and not self.risk_reasoning:
            raise ValueError("the assessment of the risk needs its reasons")
        if self.controller_told_on is not None and self.role != "processor":
            raise ValueError("only a processor tells the controller")
        if self.role == "processor" and (self.people_told_on or self.not_told_reason):
            raise ValueError("the controller tells the people")
        if self.people_told_on is not None and self.not_told_reason is not None:
            raise ValueError("people were told, or an exception applies")
        exceptions = privacy_rules().breach_exceptions
        if self.not_told_reason is not None and find(exceptions, self.not_told_reason) is None:
            raise ValueError("unknown exception")
        return self


class BreachVersionOut(BaseModel):
    aware_at: datetime | None
    role: BreachRole
    nature: list[Nature]
    facts: str
    people: str
    people_count: int | None
    data: str
    records_count: int | None
    consequences: str
    measures: str
    risk: BreachRisk | None
    risk_reasoning: str
    controller_told_on: date | None
    people_told_on: date | None
    not_told_reason: str | None
    recorded_at: datetime


class BreachOut(BaseModel):
    versions: list[BreachVersionOut]  # latest first; empty while nothing is recorded


def _out(session: Session, org: uuid.UUID, incident_id: uuid.UUID) -> BreachOut:
    rows = session.scalars(
        select(IncidentBreach)
        .where(IncidentBreach.organization_id == org, IncidentBreach.incident_id == incident_id)
        .order_by(IncidentBreach.recorded_at.desc(), IncidentBreach.id.desc())
    )
    return BreachOut(
        versions=[BreachVersionOut.model_validate(r, from_attributes=True) for r in rows]
    )


@router.get("")
def read_incident_breach(
    incident_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> BreachOut:
    incident_state(session, member.organization_id, incident_id)  # 404 when it is not theirs
    return _out(session, member.organization_id, incident_id)


@router.put("")
def save_incident_breach(
    incident_id: uuid.UUID,
    body: BreachIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> BreachOut:
    """The whole record, as a new version; saving without a change records nothing."""
    org = member.organization_id
    incident = incident_state(session, org, incident_id)
    if incident.closed_at is not None:
        raise _error(409, "compliance.incident_closed")
    if body.aware_at is not None and body.aware_at < incident.aware_at:
        raise _error(422, "compliance.breach_before_aware")
    versions = _out(session, org, incident_id).versions
    values = body.model_dump()
    if versions and versions[0].model_dump(exclude={"recorded_at"}) == values:
        return _out(session, org, incident_id)
    session.add(
        IncidentBreach(
            organization_id=org, incident_id=incident_id, recorded_by=member.user_id, **values
        )
    )
    session.flush()
    record(
        session,
        organization_id=org,
        action="incident.breach_saved",
        target_type="incident",
        target_id=str(incident_id),
        actor_user_id=member.user_id,
        metadata={"role": body.role, "risk": body.risk or "not_assessed"},
    )
    refresh_notices(session, org, incident_id)  # a clock that starts now sends its notices
    return _out(session, org, incident_id)
