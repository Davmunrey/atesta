"""Questionnaires an organization writes for its suppliers (supplier-assessment spec).

A questionnaire is content the organization owns: no framework is named here (rule 9). Each
change is a new version, and an assessment keeps the version it was sent with.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import (
    SupplierQuestionnaire,
    SupplierQuestionnaireVersion,
)
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/supplier-questionnaires", tags=["compliance"])

MAX_QUESTIONS = 100
MAX_QUESTIONNAIRES = 100


class Question(BaseModel):
    """Its number is its place in the questionnaire, from 1."""

    kind: Literal["control", "open"]
    text: str
    help: str = ""
    topic: str = ""
    weight: Literal[1, 2, 3] = 1  # normal, important, essential; an open question has no weight

    @field_validator("text")
    @classmethod
    def text_text(cls, value: str) -> str:
        return _clean(value, 500, 1)

    @field_validator("help")
    @classmethod
    def help_text(cls, value: str) -> str:
        return _clean(value, 1000)

    @field_validator("topic")
    @classmethod
    def topic_text(cls, value: str) -> str:
        return _clean(value, 100)

    @model_validator(mode="after")
    def open_has_no_weight(self) -> "Question":
        if self.kind == "open" and self.weight != 1:
            raise ValueError("only a control question has a weight")
        return self


class QuestionnaireIn(BaseModel):
    title: str
    intro: str = ""
    questions: list[Question] = Field(min_length=1, max_length=MAX_QUESTIONS)
    retired: bool = False

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _clean(value, 200, 1)

    @field_validator("intro")
    @classmethod
    def intro_text(cls, value: str) -> str:
        return _clean(value, 2000)

    @model_validator(mode="after")
    def something_to_score(self) -> "QuestionnaireIn":
        if all(q.kind == "open" for q in self.questions):
            raise ValueError("at least one question must be a control question")
        return self


class QuestionnaireChangeIn(QuestionnaireIn):
    version: int  # how many versions it had when the change was typed


class QuestionnaireOut(BaseModel):
    id: uuid.UUID
    title: str
    intro: str
    questions: list[Question]
    retired: bool
    recorded_at: datetime
    versions: int


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def current_versions(
    session: Session, org: uuid.UUID, only: uuid.UUID | None = None
) -> list[SupplierQuestionnaireVersion]:
    query = (
        select(SupplierQuestionnaireVersion)
        .where(SupplierQuestionnaireVersion.organization_id == org)
        .ext(distinct_on(SupplierQuestionnaireVersion.questionnaire_id))
        .order_by(
            SupplierQuestionnaireVersion.questionnaire_id,
            SupplierQuestionnaireVersion.recorded_at.desc(),
            SupplierQuestionnaireVersion.id.desc(),
        )
    )
    if only is not None:
        query = query.where(SupplierQuestionnaireVersion.questionnaire_id == only)
    return list(session.scalars(query))


def current_version(
    session: Session, org: uuid.UUID, questionnaire_id: uuid.UUID
) -> SupplierQuestionnaireVersion:
    found = current_versions(session, org, questionnaire_id)
    if not found:
        raise _error(404, "compliance.questionnaire_not_found")
    return found[0]


def _out(version: SupplierQuestionnaireVersion, count: int) -> QuestionnaireOut:
    return QuestionnaireOut(
        id=version.questionnaire_id,
        title=version.title,
        intro=version.intro,
        questions=[Question.model_validate(q) for q in version.questions],
        retired=version.retired,
        recorded_at=version.recorded_at,
        versions=count,
    )


def _count(session: Session, org: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = session.execute(
        select(SupplierQuestionnaireVersion.questionnaire_id, func.count())
        .where(SupplierQuestionnaireVersion.organization_id == org)
        .group_by(SupplierQuestionnaireVersion.questionnaire_id)
    )
    return {key: count for key, count in rows}


def _write(
    session: Session, member: Member, questionnaire_id: uuid.UUID, body: QuestionnaireIn, verb: str
) -> QuestionnaireOut:
    org = member.organization_id
    version = SupplierQuestionnaireVersion(
        organization_id=org,
        questionnaire_id=questionnaire_id,
        title=body.title,
        intro=body.intro,
        questions=[q.model_dump() for q in body.questions],
        retired=body.retired,
        recorded_by=member.user_id,
    )
    session.add(version)
    session.flush()
    session.refresh(version)
    record(
        session,
        organization_id=org,
        action=f"supplier_questionnaire.{verb}",
        target_type="supplier_questionnaire",
        target_id=str(questionnaire_id),
        actor_user_id=member.user_id,
        metadata={"questions": len(body.questions), "retired": body.retired},
    )
    return _out(version, _count(session, org)[questionnaire_id])


@router.get("")
def list_questionnaires(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[QuestionnaireOut]:
    """The ones in use first, by title."""
    org = member.organization_id
    counts = _count(session, org)
    # Counted first, as below; a questionnaire made in between has its first version.
    rows = [_out(v, counts.get(v.questionnaire_id, 1)) for v in current_versions(session, org)]
    return sorted(rows, key=lambda q: (q.retired, q.title.casefold(), q.id))


@router.get("/{questionnaire_id}")
def read_questionnaire(
    questionnaire_id: uuid.UUID,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> QuestionnaireOut:
    org = member.organization_id
    # Counted before the text is read: a save in between then makes this one's count too low, which
    # refuses the next save, and never too high, which would let it undo that change.
    count = _count(session, org).get(questionnaire_id, 0)
    return _out(current_version(session, org, questionnaire_id), count)


@router.post("", status_code=201)
def create_questionnaire(
    body: QuestionnaireIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> QuestionnaireOut:
    org = member.organization_id
    if len(_count(session, org)) >= MAX_QUESTIONNAIRES:
        raise _error(409, "compliance.questionnaire_limit")
    row = SupplierQuestionnaire(organization_id=org, created_by=member.user_id)
    session.add(row)
    session.flush()
    return _write(session, member, row.id, body, "created")


@router.put("/{questionnaire_id}")
def update_questionnaire(
    questionnaire_id: uuid.UUID,
    body: QuestionnaireChangeIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> QuestionnaireOut:
    """The whole questionnaire, as a new version; saving without a change records nothing."""
    org = member.organization_id
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"questionnaire:{questionnaire_id}"},
    )
    now = _out(
        current_version(session, org, questionnaire_id), _count(session, org)[questionnaire_id]
    )
    if all(getattr(now, k) == getattr(body, k) for k in QuestionnaireIn.model_fields):
        return now
    if body.version != now.versions:
        raise _error(409, "compliance.questionnaire_changed")
    return _write(session, member, questionnaire_id, body, "updated")
