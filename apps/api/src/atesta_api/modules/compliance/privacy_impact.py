"""Data protection impact assessments of a processing activity (privacy-register spec, #609).

A person marks the official criteria, writes the assessment and decides; Atesta quotes the texts
and never concludes that an assessment is needed or enough (ADR-005).
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.privacy import PRIVACY_CONTROL, ActivityRow, activity_row
from atesta_api.modules.compliance.privacy_models import (
    ImpactAssessment,
    ImpactDecision,
    ImpactScreening,
)
from atesta_api.modules.compliance.privacy_rules import known, privacy_rules
from atesta_api.modules.compliance.suppliers import _not_future
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, person, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/privacy/activities/{activity_id}/impact", tags=["compliance"]
)

type RiskLevel = Literal["low", "medium", "high"]
type ImpactOutcome = Literal["proceed", "consult", "stop"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class ImpactScreeningIn(BaseModel):
    criteria: list[str] = Field(default_factory=list, max_length=50)
    needed: bool
    reasoning: str = Field(min_length=1, max_length=2000)

    _required = field_validator("reasoning")(filled)

    @field_validator("criteria")
    @classmethod
    def official(cls, value: list[str]) -> list[str]:
        options = privacy_rules().impact_criteria
        if not known(options, value):
            raise ValueError("unknown criterion")
        return [r.key for r in options if r.key in value]


class ImpactScreeningOut(BaseModel):
    criteria: list[str]
    needed: bool
    reasoning: str
    recorded_at: datetime


class ImpactRisk(BaseModel):
    risk: str = Field(min_length=1, max_length=500)
    likelihood: RiskLevel
    severity: RiskLevel
    measures: str = Field(default="", max_length=1000)
    remaining: RiskLevel

    _required = field_validator("risk")(filled)
    _optional = field_validator("measures")(collapse)


class ImpactAssessmentIn(BaseModel):
    description: str = Field(min_length=1, max_length=5000)
    necessity: str = Field(min_length=1, max_length=5000)
    risks: list[ImpactRisk] = Field(min_length=1, max_length=50)
    officer_advice: str = Field(default="", max_length=2000)
    people_views: str = Field(default="", max_length=2000)

    _required = field_validator("description", "necessity")(filled)
    _optional = field_validator("officer_advice", "people_views")(collapse)


class ImpactDecisionIn(BaseModel):
    assessment_id: uuid.UUID  # the text the person has read
    outcome: ImpactOutcome
    reasoning: str = Field(min_length=1, max_length=2000)
    decided_on: date
    next_review_on: date | None = None

    _past = field_validator("decided_on")(_not_future)
    _required = field_validator("reasoning")(filled)

    @model_validator(mode="after")
    def dates_in_order(self) -> "ImpactDecisionIn":
        if self.next_review_on is not None and self.next_review_on <= self.decided_on:
            raise ValueError("the next review comes after the decision")
        return self


class ImpactDecisionOut(BaseModel):
    assessment_id: uuid.UUID
    outcome: ImpactOutcome
    reasoning: str
    decided_on: date
    next_review_on: date | None
    recorded_at: datetime


class ImpactAssessmentOut(BaseModel):
    id: uuid.UUID
    description: str
    necessity: str
    risks: list[ImpactRisk]
    officer_advice: str
    people_views: str
    recorded_at: datetime


class ImpactOut(BaseModel):
    screenings: list[ImpactScreeningOut]  # latest first
    assessments: list[ImpactAssessmentOut]  # latest first
    decisions: list[ImpactDecisionOut]  # latest first


def _out(session: Session, org: uuid.UUID, activity_id: uuid.UUID) -> ImpactOut:
    screenings = session.scalars(
        select(ImpactScreening)
        .where(ImpactScreening.organization_id == org, ImpactScreening.activity_id == activity_id)
        .order_by(ImpactScreening.recorded_at.desc(), ImpactScreening.id.desc())
    )
    assessments = session.scalars(
        select(ImpactAssessment)
        .where(ImpactAssessment.organization_id == org, ImpactAssessment.activity_id == activity_id)
        .order_by(ImpactAssessment.recorded_at.desc(), ImpactAssessment.id.desc())
    ).all()
    decisions = session.scalars(
        select(ImpactDecision)
        .where(
            ImpactDecision.organization_id == org,
            ImpactDecision.assessment_id.in_([a.id for a in assessments]),
        )
        .order_by(ImpactDecision.recorded_at.desc(), ImpactDecision.id.desc())
    )
    return ImpactOut(
        screenings=[ImpactScreeningOut.model_validate(s, from_attributes=True) for s in screenings],
        assessments=[
            ImpactAssessmentOut.model_validate(a, from_attributes=True) for a in assessments
        ],
        decisions=[ImpactDecisionOut.model_validate(d, from_attributes=True) for d in decisions],
    )


def _current(session: Session, org: uuid.UUID, activity_id: uuid.UUID) -> ActivityRow:
    row = activity_row(session, org, activity_id)
    if not row.current:
        raise _error(409, "compliance.activity_ended")
    return row


def _record(
    session: Session, member: Member, activity_id: uuid.UUID, action: str, **metadata: str | int
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="processing_activity",
        target_id=str(activity_id),
        actor_user_id=member.user_id,
        metadata=metadata,
    )


@router.get("")
def read_impact(
    activity_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> ImpactOut:
    activity_row(session, member.organization_id, activity_id)  # 404 when it is not theirs
    return _out(session, member.organization_id, activity_id)


@router.post("/screenings", status_code=201)
def screen_activity(
    activity_id: uuid.UUID,
    body: ImpactScreeningIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ImpactOut:
    org = member.organization_id
    _current(session, org, activity_id)
    session.add(
        ImpactScreening(
            organization_id=org,
            activity_id=activity_id,
            recorded_by=member.user_id,
            **body.model_dump(),
        )
    )
    session.flush()
    _record(
        session,
        member,
        activity_id,
        "impact.screened",
        needed=int(body.needed),
        criteria=len(body.criteria),
    )
    return _out(session, org, activity_id)


@router.post("/assessments", status_code=201)
def save_impact_assessment(
    activity_id: uuid.UUID,
    body: ImpactAssessmentIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ImpactOut:
    """The whole assessment, as a new text; saving without a change records nothing."""
    org = member.organization_id
    latest = _current(session, org, activity_id).assessment
    values = body.model_dump()
    if latest is None or any(getattr(latest, k) != v for k, v in values.items()):
        session.add(
            ImpactAssessment(
                organization_id=org, activity_id=activity_id, recorded_by=member.user_id, **values
            )
        )
        session.flush()
        _record(session, member, activity_id, "impact.assessed", risks=len(body.risks))
    return _out(session, org, activity_id)


@router.post("/decisions", status_code=201)
def decide_impact(
    activity_id: uuid.UUID,
    body: ImpactDecisionIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ImpactOut:
    org = member.organization_id
    row = _current(session, org, activity_id)
    if row.assessment is None or row.assessment.id != body.assessment_id:
        raise _error(409, "compliance.impact_assessment_stale")
    session.add(
        ImpactDecision(organization_id=org, recorded_by=member.user_id, **body.model_dump())
    )
    session.flush()
    email, locale = person(session, member.user_id)
    lang: Locale = "en" if locale == "en" else "es"

    def say(key: str, **values: object) -> str:
        return message(lang, f"privacy.{key}").format(**values)

    remaining = [r["remaining"] for r in row.assessment.risks]
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=PRIVACY_CONTROL,
        title=say("impact_title", name=row.version.name),
        statement=" ".join(
            [
                say(
                    "impact_decided",
                    name=row.version.name,
                    outcome=say(f"impact_outcome.{body.outcome}"),
                    date=body.decided_on.isoformat(),
                    email=email,
                ),
                say("impact_risks", total=len(remaining), high=remaining.count("high")),
                say("reasons", text=body.reasoning),
            ]
        ),
    )
    _record(session, member, activity_id, "impact.decided", outcome=body.outcome)
    return _out(session, org, activity_id)
