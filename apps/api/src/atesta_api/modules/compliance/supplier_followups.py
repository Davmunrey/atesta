"""What is pending from a supplier (supplier-assessment spec, "Follow-up").

Like the corrective actions of a framework: a follow-up is fixed once written and each change
adds a row, so the history is the record. Titles, details and notes are customer content:
returned to members, never logged or copied into audit metadata.
"""

import uuid
from collections import defaultdict
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.corrective import (
    ActionCloseIn,
    ActionNoteIn,
    ActionStatus,
    ActionUpdateOut,
    OwnerAndDateIn,
    check_owner,
)
from atesta_api.modules.compliance.models import (
    SupplierAssessment,
    SupplierFollowup,
    SupplierFollowupUpdate,
    SupplierQuestionnaireVersion,
)
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.compliance.suppliers import _active_row, _row
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/suppliers/{supplier_id}/followups", tags=["compliance"]
)


class FollowupIn(OwnerAndDateIn):
    title: str
    detail: str = ""
    assessment_id: uuid.UUID | None = None
    question: int | None = Field(default=None, ge=1, le=100)

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _clean(value, 200, 1)

    @field_validator("detail")
    @classmethod
    def detail_text(cls, value: str) -> str:
        return _clean(value, 2000)

    @model_validator(mode="after")
    def question_of_an_assessment(self) -> "FollowupIn":
        if self.question is not None and self.assessment_id is None:
            raise ValueError("a question needs its assessment")
        return self


class FollowupOut(BaseModel):
    id: uuid.UUID
    title: str
    detail: str
    assessment_id: uuid.UUID | None
    question: int | None
    created_at: datetime
    status: ActionStatus
    owner_user_id: uuid.UUID | None
    due_on: date | None
    history: list[ActionUpdateOut]  # newest first; the first one is the current state


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def followups(session: Session, org: uuid.UUID, supplier_id: uuid.UUID) -> list[FollowupOut]:
    """Open ones first, soonest date first; then the closed ones, latest first."""
    rows = session.scalars(
        select(SupplierFollowup).where(
            SupplierFollowup.organization_id == org, SupplierFollowup.supplier_id == supplier_id
        )
    ).all()
    history: dict[uuid.UUID, list[ActionUpdateOut]] = defaultdict(list)
    for update in session.scalars(
        select(SupplierFollowupUpdate)
        .where(
            SupplierFollowupUpdate.organization_id == org,
            SupplierFollowupUpdate.followup_id.in_([r.id for r in rows]),
        )
        .order_by(SupplierFollowupUpdate.recorded_at.desc(), SupplierFollowupUpdate.id.desc())
    ):
        history[update.followup_id].append(
            ActionUpdateOut.model_validate(update, from_attributes=True)
        )
    out = [
        FollowupOut(
            id=r.id,
            title=r.title,
            detail=r.detail,
            assessment_id=r.assessment_id,
            question=r.question,
            created_at=r.created_at,
            status=history[r.id][0].status,
            owner_user_id=history[r.id][0].owner_user_id,
            due_on=history[r.id][0].due_on,
            history=history[r.id],
        )
        for r in rows
    ]
    still_open = [f for f in out if f.status == "open"]
    closed = [f for f in out if f.status != "open"]
    still_open.sort(key=lambda f: (f.due_on is None, f.due_on or date.max, f.created_at))
    closed.sort(key=lambda f: f.history[0].recorded_at, reverse=True)
    return still_open + closed


def _get(
    session: Session, org: uuid.UUID, supplier_id: uuid.UUID, followup_id: uuid.UUID
) -> FollowupOut:
    """A follow-up about to change. Changes to one run one at a time, each on the state the last
    one left: the lock is held until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"supplier_followup:{followup_id}"},
    )
    found = next((f for f in followups(session, org, supplier_id) if f.id == followup_id), None)
    if found is None:
        raise _error(404, "compliance.followup_not_found")
    return found


def _write(  # noqa: PLR0913 - one row: what changed, by whom, and its audit verb
    session: Session,
    member: Member,
    supplier_id: uuid.UUID,
    followup_id: uuid.UUID,
    verb: str,
    *,
    status: ActionStatus,
    plan: OwnerAndDateIn,
    note: str = "",
) -> list[FollowupOut]:
    session.add(
        SupplierFollowupUpdate(
            organization_id=member.organization_id,
            followup_id=followup_id,
            status=status,
            owner_user_id=plan.owner_user_id,
            due_on=plan.due_on,
            note=note,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
        )
    )
    session.flush()
    record(
        session,
        organization_id=member.organization_id,
        action=f"supplier_followup.{verb}",
        target_type="supplier_followup",
        target_id=str(followup_id),
        actor_user_id=member.user_id,
        metadata={
            "status": status,
            "has_owner": plan.owner_user_id is not None,
            "has_due": plan.due_on is not None,
        },
    )
    return followups(session, member.organization_id, supplier_id)


@router.get("")
def list_followups(
    supplier_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[FollowupOut]:
    _row(session, member.organization_id, supplier_id)
    return followups(session, member.organization_id, supplier_id)


def _check_origin(
    session: Session, org: uuid.UUID, supplier_id: uuid.UUID, body: FollowupIn
) -> None:
    if body.assessment_id is None:
        return
    questions = session.scalar(
        select(func.jsonb_array_length(SupplierQuestionnaireVersion.questions))
        .join(
            SupplierAssessment,
            (SupplierAssessment.organization_id == SupplierQuestionnaireVersion.organization_id)
            & (SupplierAssessment.version_id == SupplierQuestionnaireVersion.id),
        )
        .where(
            SupplierAssessment.organization_id == org,
            SupplierAssessment.id == body.assessment_id,
            SupplierAssessment.supplier_id == supplier_id,
        )
    )
    if questions is None or (body.question or 1) > questions:
        raise _error(404, "compliance.assessment_not_found")


@router.post("", status_code=201)
def create_followup(
    supplier_id: uuid.UUID,
    body: FollowupIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> list[FollowupOut]:
    org = member.organization_id
    _active_row(session, org, supplier_id)
    _check_origin(session, org, supplier_id, body)
    check_owner(session, org, body.owner_user_id)
    row = SupplierFollowup(
        organization_id=org,
        supplier_id=supplier_id,
        assessment_id=body.assessment_id,
        question=body.question,
        title=body.title,
        detail=body.detail,
        created_by=member.user_id,
    )
    session.add(row)
    session.flush()
    return _write(session, member, supplier_id, row.id, "created", status="open", plan=body)


@router.post("/{followup_id}/plan", status_code=201)
def plan_followup(
    supplier_id: uuid.UUID,
    followup_id: uuid.UUID,
    body: OwnerAndDateIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> list[FollowupOut]:
    """Who chases it and by when; None clears either."""
    now = _get(session, member.organization_id, supplier_id, followup_id)
    if now.status != "open":
        raise _error(409, "compliance.followup_closed")
    if body.owner_user_id != now.owner_user_id:  # someone who left may stay named
        check_owner(session, member.organization_id, body.owner_user_id)
    return _write(session, member, supplier_id, followup_id, "planned", status="open", plan=body)


@router.post("/{followup_id}/close", status_code=201)
def close_followup(
    supplier_id: uuid.UUID,
    followup_id: uuid.UUID,
    body: ActionCloseIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> list[FollowupOut]:
    """An admin closes any follow-up; its owner closes it as done, never as dropped."""
    now = _get(session, member.organization_id, supplier_id, followup_id)
    if member.role == Role.MEMBER and (
        now.owner_user_id != member.user_id or body.outcome != "done"
    ):
        raise _error(403, "compliance.followup_not_yours")
    if now.status != "open":
        raise _error(409, "compliance.followup_closed")
    plan = OwnerAndDateIn(owner_user_id=now.owner_user_id, due_on=now.due_on)
    return _write(
        session,
        member,
        supplier_id,
        followup_id,
        "closed",
        status=body.outcome,
        plan=plan,
        note=body.note,
    )


@router.post("/{followup_id}/reopen", status_code=201)
def reopen_followup(
    supplier_id: uuid.UUID,
    followup_id: uuid.UUID,
    body: ActionNoteIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> list[FollowupOut]:
    now = _get(session, member.organization_id, supplier_id, followup_id)
    if now.status == "open":
        raise _error(409, "compliance.followup_open")
    plan = OwnerAndDateIn(owner_user_id=now.owner_user_id, due_on=now.due_on)
    return _write(
        session,
        member,
        supplier_id,
        followup_id,
        "reopened",
        status="open",
        plan=plan,
        note=body.note,
    )
