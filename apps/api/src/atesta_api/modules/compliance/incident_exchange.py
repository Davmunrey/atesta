"""The yearly incident file of a framework's guide (status-report-exchange spec).

A pack declares the classes and impact levels, verbatim (rule 9); a person gives each incident
its own; atesta_core.incident_file writes the file. Titles and notes never reach it (rule 2).
"""

import uuid
from collections import defaultdict
from typing import Annotated

from atesta_core.incident_file import IncidentRow, detected_year, incident_file
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import require_framework
from atesta_api.modules.compliance.incidents import (
    IncidentOut,
    RatingOut,
    _error,
    _incident,
    _out,
    _updates,
    clock_defs,
)
from atesta_api.modules.compliance.models import Framework, Incident, IncidentUpdate
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.register import GuideRef
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.identity.api import (
    Member,
    Role,
    organization_profile,
    require_member,
    require_role,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

EXCHANGE_FIELDS = (
    "platform",
    "classification_guide",
    "classes",
    "impacts",
    "refused_names",
    "refs",
)
router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])


class ExchangeYear(BaseModel):
    year: int
    incidents: int
    rated: int


class ExchangeOut(BaseModel):
    framework_key: str
    framework_name: str
    platform: str
    classification_guide: str
    classes: list[str]
    impacts: list[str]
    refused_names: list[str]
    refs: list[GuideRef]
    years: list[ExchangeYear]  # latest first, by when each incident was detected


class RatingIn(BaseModel):
    framework_key: str = Field(max_length=100)
    incident_class: str = Field(max_length=200)
    impact: str = Field(max_length=200)


def _exchanges(session: Session) -> dict[str, Framework]:
    """The active frameworks whose pack declares an incident file."""
    keys = [f.key for f in active_frameworks(session)]
    rows = session.scalars(select(Framework).where(Framework.key.in_(keys)).order_by(Framework.key))
    return {f.key: f for f in rows if f.attributes.get("incident_exchange")}


def _rows(
    session: Session, org: uuid.UUID, framework_key: str
) -> dict[int, list[tuple[Incident, IncidentRow | None]]]:
    """Incidents by the year they were detected, with their file row once rated."""
    incidents = list(
        session.scalars(
            select(Incident)
            .where(Incident.organization_id == org)
            .order_by(Incident.aware_at, Incident.id)
        )
    )
    updates: dict[uuid.UUID, list[IncidentUpdate]] = defaultdict(list)
    for update in _updates(session, org, [i.id for i in incidents]):
        updates[update.incident_id].append(update)
    years: dict[int, list[tuple[Incident, IncidentRow | None]]] = defaultdict(list)
    for incident in incidents:
        own = updates[incident.id]
        closed = next((u.recorded_at for u in own if u.kind == "closed"), None)
        ratings = [u for u in own if u.kind == "rated" and u.framework_key == framework_key]
        row = None
        if ratings:
            rating = RatingOut.model_validate(ratings[-1], from_attributes=True)
            row = IncidentRow(
                recorded_at=incident.created_at,
                detected_at=incident.aware_at,
                resolved_at=closed,
                incident_class=rating.incident_class,
                impact=rating.impact,
            )
        years[detected_year(incident.aware_at)].append((incident, row))
    return years


@router.get("/incidents/exchanges")
def list_exchanges(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[ExchangeOut]:
    out = []
    for key, framework in _exchanges(session).items():
        years = _rows(session, member.organization_id, key)
        out.append(
            ExchangeOut(
                framework_key=key,
                framework_name=framework.name,
                years=[
                    ExchangeYear(
                        year=year,
                        incidents=len(rows),
                        rated=sum(row is not None for _, row in rows),
                    )
                    for year, rows in sorted(years.items(), reverse=True)
                ],
                **{k: framework.attributes["incident_exchange"][k] for k in EXCHANGE_FIELDS},
            )
        )
    return out


@router.post("/incidents/{incident_id}/ratings", status_code=201)
def rate_incident(
    incident_id: uuid.UUID,
    body: RatingIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> IncidentOut:
    """Allowed on a closed incident: the report is filed after the year ends."""
    org = member.organization_id
    incident = _incident(session, org, incident_id)
    framework = _exchanges(session).get(body.framework_key)
    if framework is None:
        raise _error(404, "compliance.not_found")
    require_framework(session, org, framework.key)
    exchange = framework.attributes["incident_exchange"]
    if body.incident_class not in exchange["classes"] or body.impact not in exchange["impacts"]:
        raise _error(422, "compliance.rating_invalid")
    session.add(
        IncidentUpdate(
            organization_id=org,
            incident_id=incident_id,
            kind="rated",
            framework_key=framework.key,
            incident_class=body.incident_class,
            impact=body.impact,
            recorded_by=member.user_id,
        )
    )
    session.flush()
    record(
        session,
        organization_id=org,
        action="incident.rated",
        target_type="incident",
        target_id=str(incident_id),
        actor_user_id=member.user_id,
        metadata={"framework": framework.key},
    )
    return _out(incident, _updates(session, org, [incident_id]), clock_defs(session))


@router.get(
    "/frameworks/{framework_key}/incidents.xml",
    response_class=Response,
    dependencies=[Depends(framework_in_plan)],
)
def export_incidents(
    framework_key: str,
    year: Annotated[int, Query(ge=2000, le=2100)],
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> Response:
    framework = _exchanges(session).get(framework_key)
    if framework is None:
        raise _error(404, "compliance.not_found")
    org = member.organization_id
    name = organization_profile(session, org).name
    refused = framework.attributes["incident_exchange"]["refused_names"]
    if any(word.casefold() in name.casefold() for word in refused):
        raise _error(422, "compliance.exchange_name_refused")
    found = _rows(session, org, framework_key).get(year, [])
    rows = [row for _, row in found if row is not None]
    if len(rows) != len(found):
        raise _error(409, "compliance.incidents_unrated")
    record(
        session,
        organization_id=org,
        action="incidents.exported",
        target_type="framework",
        target_id=framework_key,
        actor_user_id=member.user_id,
        metadata={"year": year, "incidents": len(rows)},
    )
    return Response(
        incident_file(name, year, rows),
        media_type="application/xml",
        headers={
            "content-disposition": f'attachment; filename="{framework_key}-incidents-{year}.xml"'
        },
    )
