"""Supplier assessments (supplier-assessment spec): a questionnaire sent by link, the supplier's
answers, and the review a person records after checking them.

The public endpoints follow the training link's rules (training.py): the token travels in the
URL fragment and the request body, the API keeps only its SHA-256, and it opens one row through
the policy assessment_token_read (ADR-012 amendment 15). What the supplier writes is untrusted
data (rule 5): stored once, returned to members, never logged or copied into audit metadata.
Atesta contacts nobody and decides nothing: the level is arithmetic over checked answers.
"""

import secrets
import uuid
from collections.abc import Callable, Coroutine, Iterable
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal, cast

from atesta_core.supplier_risk import (
    METHOD_VERSION,
    Answered,
    AnswerValue,
    NothingAppliesError,
    SupplierRisk,
    SupplierRiskLevel,
    assess,
)
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import (
    SupplierAssessment,
    SupplierEvaluation,
    SupplierQuestionnaireVersion,
    SupplierResponse,
)
from atesta_api.modules.compliance.questionnaires import Question, current_version
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.compliance.supplier_followups import FollowupOut, followups
from atesta_api.modules.compliance.supplier_state import AssessmentState, assessment_states
from atesta_api.modules.compliance.suppliers import (
    Criticality,
    SupplierReviewIn,
    _active_row,
    _Row,
    _row,
    author,
    record_review,
)
from atesta_api.modules.evidence.api import refuse_credential_link
from atesta_api.modules.identity.api import (
    ContextReason,
    Member,
    QueryFreeRoute,
    Role,
    enter_assessment_link_context,
    enter_org_context,
    is_suspended,
    normalize_email,
    organization_profile,
    require_member,
    require_role,
    token_hash,
)
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import message

MAX_BODY_BYTES = 512 * 1024
MAX_DAYS = 90
MAX_UNANSWERED = 20
_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

type AssessmentStatus = Literal["waiting", "late", "cancelled", "answered", "evaluated"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class BoundedRoute(QueryFreeRoute):
    """Refuses a body with no declared length (411) or a large one (413) before reading it.
    The server never passes on more bytes than the length declared."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def bounded(request: Request) -> Response:
            declared = request.headers.get("content-length", "")
            if not declared.isdigit():
                raise _error(411, "compliance.assessment_length_required")
            if int(declared) > MAX_BODY_BYTES:
                raise _error(413, "compliance.assessment_too_large")
            return await handler(request)

        return bounded


router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])
public_router = APIRouter(
    prefix="/api/v1/supplier-assessment", tags=["compliance"], route_class=BoundedRoute
)


class LinkDateIn(BaseModel):
    answer_by: date

    @field_validator("answer_by")
    @classmethod
    def within_reach(cls, value: date) -> date:
        if not 1 <= (value - local_today()).days <= MAX_DAYS:
            raise ValueError(f"the answer date is 1 to {MAX_DAYS} days ahead")
        return value


class SupplierAssessmentIn(LinkDateIn):
    questionnaire_id: uuid.UUID


class SupplierCorrectionIn(BaseModel):
    question: int = Field(ge=1, le=100)
    value: AnswerValue
    reason: str

    @field_validator("reason")
    @classmethod
    def reason_text(cls, value: str) -> str:
        return _clean(value, 1000, 1)


class CorrectedValue(BaseModel):
    question: int = Field(ge=1, le=100)
    value: AnswerValue


class SupplierRiskPreviewIn(BaseModel):
    corrections: list[CorrectedValue] = Field(default_factory=list, max_length=100)


class SupplierEvaluationIn(SupplierReviewIn):
    corrections: list[SupplierCorrectionIn] = Field(default_factory=list, max_length=100)


class RiskContribution(BaseModel):
    question: int
    percent: float


class SupplierRiskOut(BaseModel):
    """Both factors and everything behind them (method 1, supplier-assessment spec)."""

    criticality: Criticality
    personal_data: bool
    exposure: int
    gap_percent: float
    gap_level: int
    raised_by_essential: bool
    score: int
    level: SupplierRiskLevel
    contributions: list[RiskContribution]  # largest first


class SupplierEvaluationOut(SupplierRiskOut):
    id: uuid.UUID
    corrections: list[SupplierCorrectionIn]
    outdated: bool
    recorded_at: datetime


class AnswerOut(BaseModel):
    question: int
    value: AnswerValue | None  # None for an open question
    comment: str
    document_url: str | None


class SupplierResponseOut(BaseModel):
    full_name: str
    email: str
    submitted_at: datetime
    answers: list[AnswerOut]


class AssessmentSummary(BaseModel):
    id: uuid.UUID
    supplier_id: uuid.UUID
    questionnaire_title: str
    status: AssessmentStatus
    answer_by: date
    created_at: datetime
    submitted_at: datetime | None
    level: SupplierRiskLevel | None


class SupplierAssessmentOut(AssessmentSummary):
    supplier_name: str
    supplier_active: bool
    intro: str
    questions: list[Question]
    response: SupplierResponseOut | None
    evaluation: SupplierEvaluationOut | None
    followups: list[FollowupOut]


class CreatedAssessment(AssessmentSummary):
    link: str  # shown once; the API keeps only the SHA-256 of the token


def _status(state: AssessmentState) -> AssessmentStatus:
    if state.evaluation is not None:
        return "evaluated"
    if state.response is not None:
        return "answered"
    if state.assessment.cancelled_at is not None:
        return "cancelled"
    return "late" if state.assessment.answer_by < local_today() else "waiting"


def _summary(state: AssessmentState) -> AssessmentSummary:
    a = state.assessment
    return AssessmentSummary(
        id=a.id,
        supplier_id=a.supplier_id,
        questionnaire_title=state.version.title,
        status=_status(state),
        answer_by=a.answer_by,
        created_at=a.created_at,
        submitted_at=state.response.submitted_at if state.response else None,
        level=cast(SupplierRiskLevel, state.evaluation.level) if state.evaluation else None,
    )


def _state(
    session: Session, org: uuid.UUID, assessment_id: uuid.UUID, *, lock: bool = False
) -> AssessmentState:
    """One assessment. With `lock`, changes to it wait for each other until this one commits."""
    query = select(SupplierAssessment).where(
        SupplierAssessment.organization_id == org, SupplierAssessment.id == assessment_id
    )
    found = session.scalar(query.with_for_update() if lock else query)
    if found is None:
        raise _error(404, "compliance.assessment_not_found")
    states = assessment_states(session, org, found.supplier_id)
    return next(s for s in states if s.assessment.id == assessment_id)


def _out(session: Session, org: uuid.UUID, state: AssessmentState) -> SupplierAssessmentOut:
    row = _row(session, org, state.assessment.supplier_id)
    response, found = state.response, state.evaluation
    return SupplierAssessmentOut(
        **_summary(state).model_dump(),
        supplier_name=row.profile.name,
        supplier_active=row.profile.ended_on is None,
        intro=state.version.intro,
        questions=_questions(state.version),
        response=SupplierResponseOut.model_validate(response, from_attributes=True)
        if response
        else None,
        evaluation=SupplierEvaluationOut(
            **{
                k: getattr(found, k)
                for k in SupplierRiskOut.model_fields
                if k not in ("contributions", "outdated")
            },
            contributions=[RiskContribution(**c) for c in found.contributions],
            id=found.id,
            corrections=[SupplierCorrectionIn(**c) for c in found.corrections],
            outdated=found.exposure != row.exposure,
            recorded_at=found.recorded_at,
        )
        if found
        else None,
        followups=[
            f
            for f in followups(session, org, state.assessment.supplier_id)
            if f.assessment_id == state.assessment.id
        ],
    )


def _questions(version: SupplierQuestionnaireVersion) -> list[Question]:
    return [Question.model_validate(q) for q in version.questions]


def _link(request: Request, token: str) -> str:
    base = request.app.state.web_base_url
    return f"{base}/supplier-questionnaire#token={token}"  # fragment: never logged


def _audit(
    session: Session, org: uuid.UUID, verb: str, assessment_id: uuid.UUID, by: uuid.UUID | None
) -> None:
    record(
        session,
        organization_id=org,
        action=f"supplier_assessment.{verb}",
        target_type="supplier_assessment",
        target_id=str(assessment_id),
        actor_user_id=by,
    )


@router.get("/suppliers/{supplier_id}/assessments")
def list_assessments(
    supplier_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[AssessmentSummary]:
    org = member.organization_id
    _row(session, org, supplier_id)
    return [_summary(s) for s in assessment_states(session, org, supplier_id)]


@router.post("/suppliers/{supplier_id}/assessments", status_code=201)
def create_assessment(
    supplier_id: uuid.UUID,
    body: SupplierAssessmentIn,
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CreatedAssessment:
    org = member.organization_id
    _active_row(session, org, supplier_id)
    version = current_version(session, org, body.questionnaire_id)
    if version.retired:
        raise _error(409, "compliance.questionnaire_retired")
    states = assessment_states(session, org, supplier_id)
    if sum(s.unanswered for s in states) >= MAX_UNANSWERED:
        raise _error(409, "compliance.assessment_limit")
    token = secrets.token_urlsafe(32)
    row = SupplierAssessment(
        organization_id=org,
        supplier_id=supplier_id,
        version_id=version.id,
        token_sha256=token_hash(token),
        answer_by=body.answer_by,
        created_by=member.user_id,
    )
    session.add(row)
    session.flush()
    session.refresh(row)
    _audit(session, org, "created", row.id, member.user_id)
    summary = _summary(AssessmentState(row, version, None, None))
    return CreatedAssessment(**summary.model_dump(), link=_link(request, token))


@router.get("/supplier-assessments/{assessment_id}")
def read_assessment(
    assessment_id: uuid.UUID,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> SupplierAssessmentOut:
    org = member.organization_id
    return _out(session, org, _state(session, org, assessment_id))


def _still_unanswered(
    session: Session, org: uuid.UUID, assessment_id: uuid.UUID
) -> AssessmentState:
    state = _state(session, org, assessment_id, lock=True)
    if state.response is not None:
        raise _error(409, "compliance.assessment_answered")
    if state.assessment.cancelled_at is not None:
        raise _error(409, "compliance.assessment_cancelled")
    return state


@router.post("/supplier-assessments/{assessment_id}/link", status_code=201)
def replace_link(
    assessment_id: uuid.UUID,
    body: LinkDateIn,
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CreatedAssessment:
    """A new link with a new date; the earlier one stops working at once."""
    org = member.organization_id
    state = _still_unanswered(session, org, assessment_id)
    _active_row(session, org, state.assessment.supplier_id)
    token = secrets.token_urlsafe(32)
    state.assessment.token_sha256 = token_hash(token)
    state.assessment.answer_by = body.answer_by
    session.flush()
    _audit(session, org, "link_replaced", assessment_id, member.user_id)
    return CreatedAssessment(**_summary(state).model_dump(), link=_link(request, token))


@router.post("/supplier-assessments/{assessment_id}/cancel")
def cancel_assessment(
    assessment_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> SupplierAssessmentOut:
    org = member.organization_id
    state = _still_unanswered(session, org, assessment_id)
    state.assessment.cancelled_at = datetime.now(UTC)
    state.assessment.cancelled_by = member.user_id
    session.flush()
    _audit(session, org, "cancelled", assessment_id, member.user_id)
    return _out(session, org, state)


# --- risk and evaluation -------------------------------------------------------------------


def _risk(
    row: _Row, state: AssessmentState, corrections: Iterable[SupplierCorrectionIn | CorrectedValue]
) -> SupplierRisk:
    """The declared answers, with the values a person accepts instead."""
    if state.response is None:
        raise _error(409, "compliance.assessment_unanswered")
    questions = _questions(state.version)
    accepted: dict[int, AnswerValue] = {
        a["question"]: a["value"] for a in state.response.answers if a["value"] is not None
    }
    corrected: set[int] = set()
    for c in corrections:
        if c.question in corrected or accepted.get(c.question, c.value) == c.value:
            raise _error(422, "compliance.assessment_correction_invalid")
        corrected.add(c.question)
        accepted[c.question] = c.value
    try:
        return assess(
            row.exposure,
            [Answered(n, questions[n - 1].weight, value) for n, value in sorted(accepted.items())],
        )
    except NothingAppliesError:
        raise _error(422, "compliance.assessment_nothing_applies") from None


def _risk_fields(row: _Row, risk: SupplierRisk) -> dict[str, Any]:
    return {
        "criticality": row.profile.criticality,
        "personal_data": row.profile.personal_data,
        "exposure": risk.exposure,
        "gap_percent": risk.gap_percent,
        "gap_level": risk.gap_level,
        "raised_by_essential": risk.raised_by_essential,
        "score": risk.score,
        "level": risk.level,
        "contributions": [{"question": c.number, "percent": c.percent} for c in risk.contributions],
    }


@router.post("/supplier-assessments/{assessment_id}/risk")
def preview_risk(
    assessment_id: uuid.UUID,
    body: SupplierRiskPreviewIn,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> SupplierRiskOut:
    """The risk with these corrections, before anyone decides. Nothing is recorded."""
    org = member.organization_id
    state = _state(session, org, assessment_id)
    row = _row(session, org, state.assessment.supplier_id)
    return SupplierRiskOut(**_risk_fields(row, _risk(row, state, body.corrections)))


@router.post("/supplier-assessments/{assessment_id}/evaluations", status_code=201)
def evaluate_assessment(
    assessment_id: uuid.UUID,
    body: SupplierEvaluationIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> SupplierAssessmentOut:
    """A supplier review that keeps the risk computed from the answers it checked."""
    org = member.organization_id
    state = _state(session, org, assessment_id, lock=True)
    row = _active_row(session, org, state.assessment.supplier_id)
    risk = _risk(row, state, body.corrections)
    _, lang = author(session, member)
    text = message(lang, "suppliers.risk").format(
        questionnaire=state.version.title,
        level=message(lang, f"suppliers.risk_level.{risk.level}"),
        score=risk.score,
        exposure=risk.exposure,
        gap_level=risk.gap_level,
        gap=f"{risk.gap_percent:g}".replace(".", "," if lang == "es" else "."),
        corrections=len(body.corrections),
    )
    review = record_review(session, member, row, body, text)
    session.add(
        SupplierEvaluation(
            organization_id=org,
            assessment_id=assessment_id,
            review_id=review.id,
            corrections=[c.model_dump() for c in body.corrections],
            method_version=METHOD_VERSION,
            recorded_by=member.user_id,
            recorded_at=datetime.now(UTC),  # after the lock, so the last one is the latest
            **_risk_fields(row, risk),
        )
    )
    session.flush()
    _audit(session, org, "evaluated", assessment_id, member.user_id)
    return _out(session, org, _state(session, org, assessment_id))


# --- the supplier's link -------------------------------------------------------------------


class AssessmentLinkIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class AnswerIn(BaseModel):
    question: int = Field(ge=1, le=100)
    value: AnswerValue | None = None
    comment: str = ""
    document_url: str | None = Field(
        default=None, min_length=9, max_length=2000, pattern=r"^https://[^\s\\@/?#]+([/?#]\S*)?$"
    )

    @field_validator("comment")
    @classmethod
    def comment_text(cls, value: str) -> str:
        return _clean(value, 2000)

    @field_validator("document_url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        return None if value is None else refuse_credential_link(value)


class SubmitIn(AssessmentLinkIn):
    full_name: str
    email: str = Field(min_length=3, max_length=320, pattern=_EMAIL)
    answers: list[AnswerIn] = Field(min_length=1, max_length=100)

    @field_validator("full_name")
    @classmethod
    def name_text(cls, value: str) -> str:
        return _clean(value, 200, 1)

    @field_validator("email")
    @classmethod
    def fold(cls, value: str) -> str:
        return normalize_email(value)


class PublicQuestion(BaseModel):
    """No weight: a supplier is not told which answers cost more."""

    kind: Literal["control", "open"]
    text: str
    help: str
    topic: str


class PublicAssessment(BaseModel):
    organization_name: str
    title: str
    intro: str
    answer_by: date
    questions: list[PublicQuestion]


class Submitted(BaseModel):
    submitted: Literal[True] = True


def _open_by_token(session: Session, token: str, *, lock: bool) -> AssessmentState:
    digest = token_hash(token)
    enter_assessment_link_context(session, digest)
    found = session.execute(
        select(SupplierAssessment.organization_id, SupplierAssessment.id).where(
            SupplierAssessment.token_sha256 == digest
        )
    ).first()
    if found is None:
        raise _error(404, "compliance.assessment_link_invalid")
    org, assessment_id = found
    enter_org_context(session, org, ContextReason.ASSESSMENT_LINK)
    state = _state(session, org, assessment_id, lock=lock)
    row = state.assessment
    if row.token_sha256 != digest:  # replaced while this request waited for the lock
        raise _error(404, "compliance.assessment_link_invalid")
    ended = _row(session, org, row.supplier_id).profile.ended_on is not None
    if is_suspended(session, org) or row.cancelled_at is not None or ended:
        raise _error(410, "compliance.assessment_closed")
    if state.response is not None:
        raise _error(410, "compliance.assessment_answered")
    if row.answer_by < local_today():
        raise _error(410, "compliance.assessment_closed")
    return state


@public_router.post("/link")
def read_assessment_link(body: AssessmentLinkIn, session: DbSession) -> PublicAssessment:
    state = _open_by_token(session, body.token, lock=False)
    return PublicAssessment(
        organization_name=organization_profile(session, state.assessment.organization_id).name,
        title=state.version.title,
        intro=state.version.intro,
        answer_by=state.assessment.answer_by,
        questions=[
            PublicQuestion.model_validate(q, from_attributes=True)
            for q in _questions(state.version)
        ],
    )


def _checked(questions: list[Question], answers: list[AnswerIn]) -> list[dict[str, Any]]:
    """One answer per question, in order, each complete for its kind."""
    ordered = sorted(answers, key=lambda a: a.question)
    if [a.question for a in ordered] != list(range(1, len(questions) + 1)):
        raise _error(422, "compliance.assessment_answers_invalid")
    for question, answer in zip(questions, ordered, strict=True):
        explained = question.kind == "open" or answer.value in ("partial", "not_applicable")
        if (answer.value is None) != (question.kind == "open") or (
            explained and not answer.comment
        ):
            raise _error(422, "compliance.assessment_answers_invalid")
    return [a.model_dump() for a in ordered]


@public_router.post("/answers", status_code=201)
def submit_answers(body: SubmitIn, session: DbSession) -> Submitted:
    state = _open_by_token(session, body.token, lock=True)
    org, assessment_id = state.assessment.organization_id, state.assessment.id
    session.add(
        SupplierResponse(
            organization_id=org,
            assessment_id=assessment_id,
            full_name=body.full_name,
            email=body.email,
            answers=_checked(_questions(state.version), body.answers),
        )
    )
    session.flush()
    _audit(session, org, "answered", assessment_id, None)
    return Submitted()
