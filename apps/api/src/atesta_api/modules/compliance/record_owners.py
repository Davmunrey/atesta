"""Who is in charge of a record: a policy, a supplier, an audit (work-plan spec).

What falls due on a record used to reach everybody or nobody. With a person in charge it is
theirs, in Mi trabajo, the digest and the plan. It decides nothing about the record (ADR-005).
"""

import uuid
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.ai_system_models import AiSystem
from atesta_api.modules.compliance.corrective import check_owner, handed_on
from atesta_api.modules.compliance.models import (
    AccessReview,
    ClientQuestionnaire,
    ContinuityService,
    Incident,
    InternalAudit,
    Meeting,
    Policy,
    RecordOwner,
    RiskAnalysis,
    Supplier,
    TrainingCampaign,
)
from atesta_api.modules.compliance.privacy_models import PrivacyRequest, ProcessingActivity
from atesta_api.modules.identity.api import Member, Role, contributors, require_role
from atesta_api.modules.notifications.api import queue_event
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

RecordKind = Literal[
    "policy",
    "access_review",
    "training",
    "supplier",
    "internal_audit",
    "continuity",
    "risk_analysis",
    "incident",
    "meeting",
    "privacy_request",
    "processing_activity",
    "client_questionnaire",
    "ai_system",
]
type RecordRef = tuple[RecordKind, uuid.UUID]

# A new kind adds one line here, one in RECORD_KIND_SQL and a migration.
_TABLES: dict[RecordKind, Any] = {
    "policy": Policy,
    "access_review": AccessReview,
    "training": TrainingCampaign,
    "supplier": Supplier,
    "internal_audit": InternalAudit,
    "continuity": ContinuityService,
    "risk_analysis": RiskAnalysis,
    "incident": Incident,
    "meeting": Meeting,
    "privacy_request": PrivacyRequest,
    "processing_activity": ProcessingActivity,
    "client_questionnaire": ClientQuestionnaire,
    "ai_system": AiSystem,
}


class RecordOwnerIn(BaseModel):
    kind: RecordKind
    record_id: uuid.UUID
    owner_user_id: uuid.UUID | None  # None: nobody is in charge


def _in_charge(session: Session, organization_id: uuid.UUID) -> dict[RecordRef, RecordOwner]:
    """The current row of each record that has a person in charge who can still do the work."""
    rows = session.scalars(
        select(RecordOwner)
        .where(RecordOwner.organization_id == organization_id)
        .ext(distinct_on(RecordOwner.record_kind, RecordOwner.record_id))
        .order_by(
            RecordOwner.record_kind,
            RecordOwner.record_id,
            RecordOwner.set_at.desc(),
            RecordOwner.id.desc(),
        )
    ).all()
    here = contributors(
        session, organization_id, {r.owner_user_id for r in rows if r.owner_user_id}
    )
    # The CHECK on record_kind keeps the column to RecordKind.
    return {
        (cast(RecordKind, r.record_kind), r.record_id): r for r in rows if r.owner_user_id in here
    }


def record_owners(session: Session, organization_id: uuid.UUID) -> dict[RecordRef, uuid.UUID]:
    """The person in charge of each record that has one."""
    rows = _in_charge(session, organization_id)
    return {ref: r.owner_user_id for ref, r in rows.items() if r.owner_user_id}


def record_givers(session: Session, organization_id: uuid.UUID) -> dict[RecordRef, uuid.UUID]:
    """Who put the person in charge of each record that has one."""
    return {ref: r.set_by for ref, r in _in_charge(session, organization_id).items()}


@router.post("/record-owners", status_code=201)
def set_record_owner(
    body: RecordOwnerIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> RecordOwnerIn:
    """An admin puts anyone who contributes in charge; whoever is in charge hands it on."""
    org = member.organization_id
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"record_owner:{body.kind}:{body.record_id}"},
    )
    table = _TABLES[body.kind]
    if not session.scalar(
        select(table.id).where(table.organization_id == org, table.id == body.record_id)
    ):
        raise HTTPException(404, detail={"code": "compliance.record_not_found"})
    before = record_owners(session, org).get((body.kind, body.record_id))
    if member.role == Role.MEMBER and (
        before != member.user_id or not handed_on(member, body, body)
    ):
        raise HTTPException(403, detail={"code": "compliance.record_not_yours"})
    check_owner(session, org, body.owner_user_id)
    session.add(
        RecordOwner(
            organization_id=org,
            record_kind=body.kind,
            record_id=body.record_id,
            owner_user_id=body.owner_user_id,
            set_by=member.user_id,
            set_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
        )
    )
    session.flush()
    told = body.owner_user_id not in (None, before, member.user_id)
    event = record(
        session,
        organization_id=org,
        action="record.owner_set",
        target_type=body.kind,
        target_id=str(body.record_id),
        actor_user_id=member.user_id,
        metadata={
            "has_owner": body.owner_user_id is not None,
            **({"assigned_to": str(body.owner_user_id)} if told else {}),
        },
    )
    if told:
        queue_event(session, org, event, "record.owner_set")
    if body.kind == "incident" and body.owner_user_id not in (None, before):
        # Lazy: incidents reads who is in charge from here. Its clocks may already be running, and
        # the delivery log keeps the others from being told twice.
        from atesta_api.modules.compliance.incidents import refresh_notices  # noqa: PLC0415 - import cycle

        refresh_notices(session, org, body.record_id)
    return body
