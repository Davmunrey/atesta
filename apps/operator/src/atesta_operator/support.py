"""Customers' messages to the team (operator-portal spec, "Messages"; ADR-017 amendment 1).

The one customer content staff read, because it was written to them. The list has no text; opening
a conversation is recorded against its organization, as every read is. Billing staff have neither.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from atesta_api.modules.identity.api import organization_metadata
from atesta_api.modules.notifications.api import (
    SUPPORT_MAX_BODY,
    SupportConversation,
    answer_support,
    support_conversation,
    support_inbox,
)
from atesta_api.platform.db import DbSession
from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from atesta_operator import trail
from atesta_operator.auth import CurrentStaff
from atesta_operator.errors import operator_error

router = APIRouter(prefix="/api/v1/support", tags=["support"])
SHOWN = 200  # everything that waits, and the latest of the rest
Body = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SUPPORT_MAX_BODY)
]
type Status = Literal["waiting", "answered", "solved"]


class SupportRow(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    status: Status
    answer_by: date | None  # while it waits for the team
    last_at: datetime


class SupportTurnOut(BaseModel):
    turn: Literal["question", "answer", "solved"]
    body: str
    written_at: datetime


class SupportDetail(SupportRow):
    page: str | None
    error_code: str | None
    messages: list[SupportTurnOut]


class AnswerIn(BaseModel):
    body: Body


def _row(session: DbSession, found: SupportConversation) -> SupportRow:
    org = organization_metadata(session, found.organization_id)
    return SupportRow(
        id=found.id,
        organization_id=found.organization_id,
        organization_name=org.name if org else "",
        status=found.status,
        answer_by=found.answer_by,
        last_at=found.last_at,
    )


def _open(session: DbSession, thread_id: uuid.UUID) -> SupportConversation:
    found = support_conversation(session, thread_id)
    if found is None:
        raise operator_error("operator.not_found")
    return found


def _detail(session: DbSession, found: SupportConversation) -> SupportDetail:
    return SupportDetail(
        **_row(session, found).model_dump(),
        page=found.page,
        error_code=found.error_code,
        messages=[
            SupportTurnOut(turn=m.turn, body=m.body, written_at=m.written_at)
            for m in found.messages
        ],
    )


@router.get("")
def list_support(
    staff: CurrentStaff, session: DbSession, request_id: trail.RequestId
) -> list[SupportRow]:
    trail.read(session, staff, request_id, "support.listed")
    found = support_inbox(session)
    waiting = sum(1 for s in found if s.status == "waiting")
    return [_row(session, s) for s in found[: max(SHOWN, waiting)]]


@router.get("/{thread_id}")
def read_support(
    thread_id: uuid.UUID, staff: CurrentStaff, session: DbSession, request_id: trail.RequestId
) -> SupportDetail:
    found = _open(session, thread_id)
    trail.read(session, staff, request_id, "support.read", organization_id=found.organization_id)
    return _detail(session, found)


@router.post("/{thread_id}/answers", status_code=201)
def post_answer(
    thread_id: uuid.UUID,
    body: AnswerIn,
    staff: CurrentStaff,
    session: DbSession,
    request_id: trail.RequestId,
) -> SupportDetail:
    """The answer, and in the same transaction the notice to whoever asked."""
    found = _open(session, thread_id)
    answer_support(session, found, body.body)
    trail.write(
        session,
        staff,
        request_id,
        "operator.support_answered",
        organization_id=found.organization_id,
        reason="Answer to the customer's message",
        target_id=str(thread_id),
    )
    return _detail(session, _open(session, thread_id))
