"""The service's incidents (operator-portal spec, "Service status"; customer-experience spec, #721).

What is written here is public at once, on the status page and in the app. It is about Atesta and
no customer, so only the operator trail records it.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from atesta_api.modules.identity.api import OperatorError
from atesta_api.modules.notifications.api import (
    STATUS_MAX_BODY,
    Said,
    ServicePart,
    ServiceSeverity,
    ServiceUpdateState,
    StatusOut,
    open_service_incident,
    service_status,
    update_service_incident,
)
from atesta_api.platform.db import DbSession
from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from atesta_operator import trail
from atesta_operator.auth import CurrentStaff
from atesta_operator.errors import refusal

router = APIRouter(prefix="/api/v1/service-status", tags=["service-status"])
Body = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=STATUS_MAX_BODY)
]


class TextIn(BaseModel):
    body_es: Body
    body_en: Body


class IncidentIn(TextIn):
    part: ServicePart
    severity: ServiceSeverity


class UpdateIn(TextIn):
    state: ServiceUpdateState


@router.get("")
def read_service_status(
    staff: CurrentStaff, session: DbSession, request_id: trail.RequestId
) -> StatusOut:
    return service_status(session, now=datetime.now(UTC))


@router.post("/incidents", status_code=201)
def open_incident(
    body: IncidentIn, staff: CurrentStaff, session: DbSession, request_id: trail.RequestId
) -> StatusOut:
    try:
        incident = open_service_incident(
            session, body.part, body.severity, Said(es=body.body_es, en=body.body_en)
        )
    except OperatorError as error:
        raise refusal(error) from None
    _record(session, staff, request_id, "status.incident_opened", incident)
    return service_status(session, now=datetime.now(UTC))


@router.post("/incidents/{incident_id}/updates", status_code=201)
def update_incident(
    incident_id: uuid.UUID,
    body: UpdateIn,
    staff: CurrentStaff,
    session: DbSession,
    request_id: trail.RequestId,
) -> StatusOut:
    try:
        update_service_incident(
            session, incident_id, body.state, Said(es=body.body_es, en=body.body_en)
        )
    except OperatorError as error:
        raise refusal(error) from None
    _record(session, staff, request_id, "status.incident_updated", incident_id)
    return service_status(session, now=datetime.now(UTC))


def _record(
    session: DbSession, staff: CurrentStaff, request_id: str, action: str, incident: uuid.UUID
) -> None:
    trail.write(
        session,
        staff,
        request_id,
        action,
        organization_id=None,
        reason="Published on the status page",
        target_id=str(incident),
        customer_sees=False,
    )
