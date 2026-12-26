"""The guided start: a few answers propose the frameworks to follow (guided-start spec, #631).

The proposal is computed when it is read, so a corrected rule reaches everyone. It never says that
a law applies (ADR-005), and following a framework stays a person's decision.
"""

import uuid
from collections.abc import Mapping
from datetime import date
from typing import Annotated, Self

from atesta_core.start import UNKNOWN, Rule, propose, to_find_out
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.catalog_shape import framework_shapes
from atesta_api.modules.compliance.goals import (
    GoalIn,
    check_audit_date,
    followed_frameworks,
    goals,
    lock_audit_dates,
    record_goal,
)
from atesta_api.modules.compliance.models import (
    FrameworkGoal,
    FrameworkScope,
    RequirementAssessment,
    ScoreSnapshot,
    StartAnswer,
)
from atesta_api.modules.compliance.records import any_record
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.compliance.start_content import Question, start_content
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/start", tags=["compliance"])


class QuestionOut(Question):
    answer: list[str]  # option ids, or "unknown"; empty while nobody has answered


class Reason(BaseModel):
    question: str
    option: str
    reason_es: str
    reason_en: str
    source: str
    locator_es: str
    locator_en: str


class FrameworkProposalOut(BaseModel):
    framework_key: str
    name: str
    status: str  # `draft`: not validated
    measures: int
    reasons: list[Reason]


class StartOut(BaseModel):
    pending: bool  # no work of any kind recorded yet: the home opens with the questions
    following: list[str]  # the frameworks followed today; empty while nobody has chosen
    reviewed: bool  # a qualified person signed the questions and rules
    questions: list[QuestionOut]
    proposals: list[FrameworkProposalOut]
    to_find_out: list[str]


class StartAnswerIn(BaseModel):
    question: str
    options: list[str] = Field(max_length=20)


class ChoiceIn(BaseModel):
    followed: list[str] = Field(min_length=1, max_length=100)
    audit_on: date | None = None
    audit_framework: str | None = None

    @model_validator(mode="after")
    def dated(self) -> Self:
        if (self.audit_on is None) != (self.audit_framework is None):
            raise ValueError("a date names its framework")
        if self.audit_framework is not None and self.audit_framework not in self.followed:
            raise ValueError("the date is for a framework that is followed")
        return self


def _answers(session: Session, org: uuid.UUID) -> dict[str, list[str]]:
    rows = session.execute(
        select(StartAnswer.question, StartAnswer.options)
        .where(StartAnswer.organization_id == org)
        .ext(distinct_on(StartAnswer.question))
        .order_by(StartAnswer.question, StartAnswer.answered_at.desc(), StartAnswer.id.desc())
    )
    return {question: options for question, options in rows}


def _pending(session: Session, org: uuid.UUID) -> bool:
    if any_record(session, org):
        return False
    return not session.scalar(
        select(
            exists().where(FrameworkGoal.organization_id == org)
            | exists().where(FrameworkScope.organization_id == org)
            | exists().where(RequirementAssessment.organization_id == org)
            | exists().where(ScoreSnapshot.organization_id == org)
        )
    )


def _proposals(session: Session, answers: Mapping[str, list[str]]) -> list[FrameworkProposalOut]:
    rules = {
        Rule(r.question, r.option, r.framework): Reason(**r.model_dump(exclude={"framework"}))
        for r in start_content().rules
    }
    visible = {s.key: s for s in framework_shapes(session, active_frameworks(session))}
    return [
        FrameworkProposalOut(
            framework_key=p.framework,
            name=visible[p.framework].name,
            status=visible[p.framework].status,
            measures=len(visible[p.framework].codes),
            reasons=[rules[rule] for rule in p.rules],
        )
        for p in propose(rules, answers)
        if p.framework in visible
    ]


def _start(session: Session, org: uuid.UUID) -> StartOut:
    content = start_content()
    known = {q.id: {UNKNOWN, *(o.id for o in q.options)} for q in content.questions}
    # An answer to a question or an option that the content no longer has counts for nothing.
    answers = {
        question: [o for o in options if o in known[question]]
        for question, options in _answers(session, org).items()
        if question in known
    }
    chosen = goals(session, org)
    return StartOut(
        pending=_pending(session, org),
        # Nothing to tick until something is chosen; then, what is followed everywhere else.
        following=[f.key for f in followed_frameworks(session, org)] if chosen else [],
        reviewed=content.reviewed_by is not None,
        questions=[
            QuestionOut(**q.model_dump(), answer=answers.get(q.id, [])) for q in content.questions
        ],
        proposals=_proposals(session, answers),
        to_find_out=to_find_out(answers),
    )


@router.get("")
def read_start(member: Annotated[Member, Depends(require_member)], session: DbSession) -> StartOut:
    return _start(session, member.organization_id)


@router.post("/answers", status_code=201)
def record_answer(
    body: StartAnswerIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> StartOut:
    question = next((q for q in start_content().questions if q.id == body.question), None)
    if question is None:
        raise HTTPException(404, detail={"code": "compliance.start_question_not_found"})
    options = list(dict.fromkeys(body.options))
    single = {UNKNOWN, *(o.id for o in question.options if o.alone)}
    alone = not question.several or not single.isdisjoint(options)
    if not set(options) <= {UNKNOWN, *(o.id for o in question.options)} or (
        alone and len(options) > 1
    ):
        raise HTTPException(422, detail={"code": "compliance.start_answer_invalid"})
    session.add(
        StartAnswer(
            organization_id=member.organization_id,
            question=question.id,
            options=options,
            answered_by=member.user_id,
        )
    )
    session.flush()
    record(
        session,
        organization_id=member.organization_id,
        action="start.answered",
        target_type="start_question",
        target_id=question.id,
        actor_user_id=member.user_id,
    )
    return _start(session, member.organization_id)


# Outside the plan gate, like a single goal: choosing what to follow never needs a plan.
@router.post("/frameworks", status_code=201)
def choose_frameworks(
    body: ChoiceIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> StartOut:
    """Follow exactly these frameworks, all or nothing; dates already recorded stay."""
    known = [f.key for f in active_frameworks(session)]
    if not set(body.followed) <= set(known):
        raise HTTPException(404, detail={"code": "compliance.not_found"})
    lock_audit_dates(session, member.organization_id)  # before reading: the dates are written back
    current = goals(session, member.organization_id)
    chose = any(g.offered is not None for g in current.values())
    for key in known:
        before = current.get(key)
        audit_on = before.audit_on if before else None
        if key == body.audit_framework:
            audit_on = body.audit_on
            check_audit_date(session, member.organization_id, key, audit_on)
        goal = GoalIn(followed=key in body.followed, audit_on=audit_on)
        same = before and (before.followed, before.audit_on) == (goal.followed, audit_on)
        if not same or not chose:
            record_goal(session, member, key, goal, chosen=True)
    return _start(session, member.organization_id)
