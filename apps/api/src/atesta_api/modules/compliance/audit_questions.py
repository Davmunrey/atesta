"""The external auditor's questions about a measure, and the organization's answers
(auditor-questions spec).

A question is a thread on one measure. Whoever wrote last says who it waits for: a question waits
for the organization, an answer waits for the auditor, and only an auditor marks it as resolved.
Nothing here changes a decision or a score (ADR-005) or names a framework (rule 9). What people
write is customer content: returned to members, never logged, emailed or copied into audit metadata.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import grants_framework, require_framework
from atesta_api.modules.compliance.models import (
    AuditQuestion,
    AuditQuestionMessage,
    Framework,
    Requirement,
)
from atesta_api.modules.compliance.register import _assignments, _clean, _framework, requirement_of
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.identity.api import (
    Member,
    Role,
    require_member,
    require_member_in_dialogue,
)
from atesta_api.modules.notifications.api import queue_event
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/audit-questions", tags=["compliance"])

type Turn = Literal["question", "answer", "accepted"]
type Conclusion = Literal["sufficient", "insufficient"]
type QuestionStatus = Literal["waiting_organization", "waiting_auditor", "resolved"]
STATUS: dict[Turn, QuestionStatus] = {
    "question": "waiting_organization",
    "answer": "waiting_auditor",
    "accepted": "resolved",
}
VERBS: dict[Turn, str] = {"question": "asked", "answer": "answered", "accepted": "accepted"}
WAITING_FIRST: dict[QuestionStatus, int] = {
    "waiting_organization": 0,
    "waiting_auditor": 1,
    "resolved": 2,
}


class MessageIn(BaseModel):
    body: str

    @field_validator("body")
    @classmethod
    def body_text(cls, value: str) -> str:
        return _clean(value, 4000, 1)


class QuestionIn(MessageIn):
    framework_key: str
    requirement_code: str


class AcceptIn(BaseModel):
    messages_read: int  # how many the auditor had in front of them; they are only ever added
    # What the auditor concludes about a measure of a sample, and why; both or none (issue 816).
    conclusion: Conclusion | None = None
    note: str = ""

    @field_validator("note")
    @classmethod
    def note_text(cls, value: str) -> str:
        return _clean(value, 4000, 0)

    @model_validator(mode="after")
    def both(self) -> Self:
        if (self.conclusion is None) != (self.note == ""):
            raise ValueError("a conclusion and its note go together")
        return self


class MessageOut(BaseModel):
    turn: Turn
    body: str
    conclusion: Conclusion | None  # only when an auditor closes a measure of a sample
    written_by: uuid.UUID
    written_at: datetime


class AuditQuestionOut(BaseModel):
    id: uuid.UUID
    framework_key: str
    framework_name: str
    requirement_code: str
    title_es: str | None  # None once the catalog no longer has the measure
    title_en: str | None
    sample_id: uuid.UUID | None  # the sample it belongs to, if any
    status: QuestionStatus
    can_reply: bool  # by the reader: an auditor, an admin, or whoever the measure is assigned to
    messages: list[MessageOut]  # oldest first


def _out(session: Session, member: Member, rows: Sequence[AuditQuestion]) -> list[AuditQuestionOut]:
    if not rows:
        return []
    org = member.organization_id
    messages: dict[uuid.UUID, list[MessageOut]] = defaultdict(list)
    for m in session.scalars(
        select(AuditQuestionMessage)
        .where(
            AuditQuestionMessage.organization_id == org,
            AuditQuestionMessage.question_id.in_([r.id for r in rows]),
        )
        .order_by(AuditQuestionMessage.written_at, AuditQuestionMessage.id)
    ):
        messages[m.question_id].append(MessageOut.model_validate(m, from_attributes=True))
    keys = {r.framework_key for r in rows}
    names = {
        key: name
        for key, name in session.execute(
            select(Framework.key, Framework.name).where(Framework.key.in_(keys))
        )
    }
    titles = {
        (key, code): (es, en)
        for key, code, es, en in session.execute(
            select(
                Requirement.framework_key,
                Requirement.code,
                Requirement.title_es,
                Requirement.title_en,
            ).where(Requirement.framework_key.in_(keys))
        )
    }
    mine = _owned(session, member, keys)
    return [
        AuditQuestionOut(
            id=r.id,
            framework_key=r.framework_key,
            framework_name=names.get(r.framework_key, r.framework_key),
            requirement_code=r.requirement_code,
            title_es=titles.get((r.framework_key, r.requirement_code), (None, None))[0],
            title_en=titles.get((r.framework_key, r.requirement_code), (None, None))[1],
            sample_id=r.sample_id,
            status=STATUS[messages[r.id][-1].turn],
            can_reply=member.role != Role.MEMBER or (r.framework_key, r.requirement_code) in mine,
            messages=messages[r.id],
        )
        for r in rows
    ]


def _owned(session: Session, member: Member, keys: set[str]) -> set[tuple[str, str]]:
    """The measures assigned to a contributor; the other roles do not need the list."""
    if member.role != Role.MEMBER:
        return set()
    return {
        (key, code)
        for key in keys
        for code, a in _assignments(session, member.organization_id, key).items()
        if a.owner_user_id == member.user_id
    }


def _write(
    session: Session,
    member: Member,
    question: AuditQuestion,
    turn: Turn,
    body: str,
    conclusion: Conclusion | None = None,
) -> None:
    """Add the turn and its audit event, without its text."""
    session.add(
        AuditQuestionMessage(
            organization_id=member.organization_id,
            question_id=question.id,
            turn=turn,
            body=body,
            conclusion=conclusion,
            written_by=member.user_id,
            written_at=func.clock_timestamp(),  # after the lock, so the last turn is the latest
        )
    )
    session.flush()
    action = f"audit_question.{VERBS[turn]}"
    event = record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="audit_question",
        target_id=str(question.id),
        actor_user_id=member.user_id,
        metadata={"framework": question.framework_key, "requirement": question.requirement_code},
    )
    queue_event(session, member.organization_id, event, action)


def _get(
    session: Session, member: Member, question_id: uuid.UUID
) -> tuple[AuditQuestion, AuditQuestionOut]:
    """A question about to get a turn. Turns on one question run one at a time, each on the state
    the last one left: the lock is held until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"audit_question:{question_id}"},
    )
    question = session.scalar(
        select(AuditQuestion).where(
            AuditQuestion.organization_id == member.organization_id,
            AuditQuestion.id == question_id,
        )
    )
    if question is None:
        raise HTTPException(404, detail={"code": "compliance.question_not_found"})
    _framework(session, question.framework_key)
    require_framework(session, member.organization_id, question.framework_key)
    return question, _out(session, member, [question])[0]


def _auditor(member: Member) -> None:
    if member.role != Role.AUDITOR:
        raise HTTPException(403, detail={"code": "identity.forbidden"})


@router.get("")
def list_audit_questions(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[AuditQuestionOut]:
    """Those that wait for the organization, then for the auditor, then the resolved ones; in each
    group, the one that has waited longest first, and the resolved ones latest first. Those about
    a framework the plan no longer has are kept but not listed, as the framework itself."""
    rows = session.scalars(
        select(AuditQuestion).where(AuditQuestion.organization_id == member.organization_id)
    ).all()
    active = {f.key for f in active_frameworks(session)}
    granted = {
        key
        for key in active & {r.framework_key for r in rows}
        if grants_framework(session, member.organization_id, key)
    }
    out = _out(session, member, [r for r in rows if r.framework_key in granted])
    out.sort(key=lambda q: q.messages[-1].written_at)
    resolved = [q for q in reversed(out) if q.status == "resolved"]
    waiting = [q for q in out if q.status != "resolved"]
    return sorted(waiting, key=lambda q: WAITING_FIRST[q.status]) + resolved


@router.post("", status_code=201)
def ask_audit_question(
    body: QuestionIn,
    member: Annotated[Member, Depends(require_member_in_dialogue)],
    session: DbSession,
) -> AuditQuestionOut:
    _auditor(member)
    _framework(session, body.framework_key)
    require_framework(session, member.organization_id, body.framework_key)
    requirement_of(session, body.framework_key, body.requirement_code)
    question = AuditQuestion(
        organization_id=member.organization_id,
        framework_key=body.framework_key,
        requirement_code=body.requirement_code,
        asked_by=member.user_id,
    )
    session.add(question)
    session.flush()
    _write(session, member, question, "question", body.body)
    return _out(session, member, [question])[0]


@router.post("/{question_id}/messages", status_code=201)
def reply_to_audit_question(
    question_id: uuid.UUID,
    body: MessageIn,
    member: Annotated[Member, Depends(require_member_in_dialogue)],
    session: DbSession,
) -> AuditQuestionOut:
    """An auditor asks again, also after resolving it; the organization answers or adds to its
    answer while the question is not resolved."""
    question, now = _get(session, member, question_id)
    if not now.can_reply:
        raise HTTPException(403, detail={"code": "compliance.not_owner"})
    if member.role != Role.AUDITOR and now.status == "resolved":
        raise HTTPException(409, detail={"code": "compliance.question_resolved"})
    turn: Turn = "question" if member.role == Role.AUDITOR else "answer"
    _write(session, member, question, turn, body.body)
    return _out(session, member, [question])[0]


@router.post("/{question_id}/accept", status_code=201)
def accept_audit_answer(
    question_id: uuid.UUID,
    body: AcceptIn,
    member: Annotated[Member, Depends(require_member_in_dialogue)],
    session: DbSession,
) -> AuditQuestionOut:
    """Any auditor of the organization: the one who asked may no longer have access. Only on what
    they have read: an answer added meanwhile is not accepted unseen. A measure of a sample is
    closed with a conclusion, and only that one (issue 816)."""
    _auditor(member)
    question, now = _get(session, member, question_id)
    if (question.sample_id is None) != (body.conclusion is None):
        raise HTTPException(422, detail={"code": "compliance.audit_conclusion_sample"})
    if now.status == "resolved":
        raise HTTPException(409, detail={"code": "compliance.question_resolved"})
    if len(now.messages) != body.messages_read:
        raise HTTPException(409, detail={"code": "compliance.question_changed"})
    _write(session, member, question, "accepted", body.note, body.conclusion)
    return _out(session, member, [question])[0]
