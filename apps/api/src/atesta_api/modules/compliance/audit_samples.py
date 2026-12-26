"""The external auditor's samples (auditor-questions spec, issue 816).

A sample is one request about several measures of a framework, chosen by the auditor or drawn. Each
measure is a question of the usual kind, so the organization answers it where it answers the rest,
and the auditor closes it with a conclusion. The company never picks what is in it. A conclusion is
the auditor's own: it changes no assessment, review or score (ADR-005).
"""

import uuid
from collections import defaultdict
from datetime import datetime
from typing import Annotated, Literal, Self, cast

from atesta_core.rehearsal import draw
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import grants_framework, require_framework
from atesta_api.modules.compliance.audit_questions import MessageIn, _auditor, _write
from atesta_api.modules.compliance.catalog_shape import framework_shapes
from atesta_api.modules.compliance.measure_records import applicable_codes
from atesta_api.modules.compliance.models import (
    AuditQuestion,
    AuditQuestionMessage,
    AuditSample,
    Framework,
)
from atesta_api.modules.compliance.register import (
    _clean,
    _framework,
    official_order,
    requirement_of,
)
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.identity.api import Member, require_member, require_member_in_dialogue
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/audit-questions/samples", tags=["compliance"])

LARGEST = 100  # one request; a longer list is another sample
MOST = 50  # of a framework: they are kept for good, and every one is in each dossier and copy

type Method = Literal["chosen", "drawn"]


class SampleIn(MessageIn):
    """`body` is the request that every measure gets. The measures are named, or drawn: how many."""

    framework_key: str
    title: str
    reason: str
    requirement_codes: list[str] | None = Field(default=None, min_length=1, max_length=LARGEST)
    size: int | None = Field(default=None, ge=1, le=LARGEST)

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _clean(value, 200, 1)

    @field_validator("reason")
    @classmethod
    def reason_text(cls, value: str) -> str:
        return _clean(value, 2000, 1)

    @model_validator(mode="after")
    def one_way(self) -> Self:
        if (self.requirement_codes is None) == (self.size is None):
            raise ValueError("name the measures or say how many to draw")
        return self


class SampleOut(BaseModel):
    id: uuid.UUID
    framework_key: str
    framework_name: str
    title: str
    reason: str
    method: Method
    seed: str | None  # of a drawn one: with `population`, anyone can repeat the draw
    population: list[str]  # the measures that applied that day, in the official order
    created_at: datetime
    question_ids: list[uuid.UUID]  # one for each measure, in the official order


type SampledState = Literal["open", "sufficient", "insufficient"]


class SampledMeasure(BaseModel):
    code: str
    state: SampledState


class DossierSample(BaseModel):
    """A sample as the dossier tells it (issue 825), without the notes or the conversation."""

    id: uuid.UUID
    title: str
    created_at: datetime
    method: Method
    seed: str | None
    population: list[str]
    measures: list[SampledMeasure]


def _group(code: str) -> str:
    return code.rpartition(".")[0] or code


def sample_views(session: Session, org: uuid.UUID, rows: list[AuditSample]) -> list[SampleOut]:
    if not rows:
        return []
    questions: dict[uuid.UUID, dict[str, uuid.UUID]] = defaultdict(dict)
    for sample_id, code, question_id in session.execute(
        select(AuditQuestion.sample_id, AuditQuestion.requirement_code, AuditQuestion.id).where(
            AuditQuestion.organization_id == org,
            AuditQuestion.sample_id.in_([r.id for r in rows]),
        )
    ):
        if sample_id:
            questions[sample_id][code] = question_id
    frameworks = {
        f.key: f
        for f in session.scalars(
            select(Framework).where(Framework.key.in_({r.framework_key for r in rows}))
        )
    }
    out = []
    for r in rows:
        framework = frameworks.get(r.framework_key)
        asked = questions[r.id]
        out.append(
            SampleOut(
                id=r.id,
                framework_key=r.framework_key,
                framework_name=framework.name if framework else r.framework_key,
                title=r.title,
                reason=r.reason,
                method="drawn" if r.drawn else "chosen",
                seed=str(r.id) if r.drawn else None,
                population=r.population,
                created_at=r.created_at,
                question_ids=[asked[code] for code in official_order(framework, asked)],
            )
        )
    return out


def dossier_samples(session: Session, org: uuid.UUID, framework_key: str) -> list[DossierSample]:
    """Every sample of the framework, the oldest first. None is left out: the organization reads
    them and does not choose."""
    rows = session.scalars(
        select(AuditSample)
        .where(AuditSample.organization_id == org, AuditSample.framework_key == framework_key)
        .order_by(AuditSample.created_at, AuditSample.id)
    ).all()
    if not rows:
        return []
    latest = (
        select(AuditQuestion.id, AuditQuestion.requirement_code, AuditQuestionMessage.conclusion)
        .join(
            AuditQuestionMessage,
            (AuditQuestionMessage.organization_id == AuditQuestion.organization_id)
            & (AuditQuestionMessage.question_id == AuditQuestion.id),
        )
        .where(
            AuditQuestion.organization_id == org,
            AuditQuestion.sample_id.in_([r.id for r in rows]),
        )
        .ext(distinct_on(AuditQuestion.id))
        .order_by(
            AuditQuestion.id,
            AuditQuestionMessage.written_at.desc(),
            AuditQuestionMessage.id.desc(),
        )
    )
    # The last turn decides: asking again after a conclusion opens the measure.
    said = {
        question_id: SampledMeasure(code=code, state=cast(SampledState, conclusion or "open"))
        for question_id, code, conclusion in session.execute(latest)
    }
    return [
        DossierSample(
            id=view.id,
            title=view.title,
            created_at=view.created_at,
            method=view.method,
            seed=view.seed,
            population=view.population,
            measures=[said[q] for q in view.question_ids],
        )
        for view in sample_views(session, org, list(rows))
    ]


def _made(session: Session, org: uuid.UUID, framework_key: str) -> int:
    count = select(func.count()).where(
        AuditSample.organization_id == org, AuditSample.framework_key == framework_key
    )
    return session.scalar(count) or 0


@router.get("")
def list_audit_samples(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[SampleOut]:
    """The latest first. Those of a framework the plan no longer has are kept but not listed, as
    its questions."""
    org = member.organization_id
    rows = session.scalars(
        select(AuditSample)
        .where(AuditSample.organization_id == org)
        .order_by(AuditSample.created_at.desc(), AuditSample.id)
    ).all()
    granted = {
        key
        for key in {f.key for f in active_frameworks(session)} & {r.framework_key for r in rows}
        if grants_framework(session, org, key)
    }
    return sample_views(session, org, [r for r in rows if r.framework_key in granted])


@router.post("", status_code=201)
def request_audit_sample(
    body: SampleIn,
    member: Annotated[Member, Depends(require_member_in_dialogue)],
    session: DbSession,
) -> SampleOut:
    _auditor(member)
    org, key = member.organization_id, body.framework_key
    framework = _framework(session, key)
    require_framework(session, org, key)
    session.execute(  # one at a time, so two at once do not pass the limit
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"audit_samples:{org}:{key}"},
    )
    if _made(session, org, key) >= MOST:
        raise HTTPException(409, detail={"code": "compliance.audit_sample_limit", "limit": MOST})
    shapes = framework_shapes(session, [f for f in active_frameworks(session) if f.key == key])
    applicable = applicable_codes(session, org, shapes[0]) if shapes else set()
    row_id = uuid.uuid4()
    if body.requirement_codes is not None:
        # Any measure, also one the company says does not apply: that may be the doubt.
        codes = set(body.requirement_codes)
        for code in codes:
            requirement_of(session, key, code)
    else:
        codes = {
            p.code for p in draw({c: _group(c) for c in applicable}, body.size or 0, str(row_id))
        }
    if not codes:
        raise HTTPException(409, detail={"code": "compliance.audit_sample_nothing_to_draw"})
    row = AuditSample(
        id=row_id,
        organization_id=org,
        framework_key=key,
        title=body.title,
        reason=body.reason,
        drawn=body.requirement_codes is None,
        population=official_order(framework, applicable),
        created_by=member.user_id,
    )
    session.add(row)
    session.flush()
    record(
        session,
        organization_id=org,
        action="audit_sample.requested",
        target_type="audit_sample",
        target_id=str(row_id),
        actor_user_id=member.user_id,
        metadata={"framework": key, "measures": len(codes), "drawn": row.drawn},
    )
    for code in official_order(framework, codes):
        question = AuditQuestion(
            organization_id=org,
            framework_key=key,
            requirement_code=code,
            asked_by=member.user_id,
            sample_id=row_id,
        )
        session.add(question)
        session.flush()
        _write(session, member, question, "question", body.body)
    session.refresh(row)
    return sample_views(session, org, [row])[0]
