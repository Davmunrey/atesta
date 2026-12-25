"""Audit rehearsals (audit-rehearsal spec): a sample the organization does not choose, what an
auditor would not accept in its records, what the official guide lists, and a task for each gap.

Fixed rules, no AI, no score and no statement that an audit would be passed (ADR-005). It shows
where the organization is weak, so an external auditor never reads it. Titles are customer
content: returned to members, never logged or copied into audit metadata.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal, cast

from atesta_core.dates import local_day
from atesta_core.rehearsal import (
    ControlFacts,
    Implementation,
    MeasureFacts,
    Picked,
    PickReason,
    Piece,
    draw,
    raised,
    some,
)
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.catalog_schema import ExpectedEvidenceItem
from atesta_api.modules.compliance.catalog_shape import FrameworkShape, framework_shapes
from atesta_api.modules.compliance.corrective import (
    ActionIn,
    ActionStatus,
    actions_by_id,
    open_actions,
    open_corrective_action,
    usable_frameworks,
)
from atesta_api.modules.compliance.detail import framework_detail
from atesta_api.modules.compliance.detail_schema import RequirementDetail
from atesta_api.modules.compliance.goals import followed_frameworks
from atesta_api.modules.compliance.models import AuditRehearsal, AuditRehearsalQuestion
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.record_owners import RecordKind
from atesta_api.modules.compliance.register import (
    AssessmentOut,
    _assessments,
    _assignments,
    _framework,
    _scope,
    official_order,
)
from atesta_api.modules.compliance.rehearsal_threads import follow
from atesta_api.modules.evidence.api import PieceView, pieces_by_control, pieces_by_id
from atesta_api.modules.identity.api import Member, Role, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/audit-rehearsals", tags=["compliance"])

GUIDE_ITEMS = 3  # requests of the guide per measure: enough to find a gap, few enough to answer
ONE_PERSON_FROM = 3  # measures, before it says something about how the work is shared

type RehearsalQuestionKind = Literal[
    "unanswered",
    "gap_without_plan",
    "no_evidence",
    "only_words",
    "old_evidence",
    "review_says_no",
    "review_expired",
    "check_fails",
    "accounts_to_remove",
    "training_reach",
    "policy_unapproved",
    "policy_review_due",
    "supplier_unreviewed",
    "supplier_review_due",
    "supplier_not_acceptable",
    "supplier_no_contract",
    "supplier_document_expired",
    "continuity_unapproved",
    "continuity_untested",
    "continuity_test_failed",
    "risk_unaccepted",
    "risk_review_due",
    "incident_notice_late",
    "audit_unanswered",
    "one_person",
    "expected",
]
type RehearsalAnswer = Literal["shown", "missing"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# --- what goes in and out ------------------------------------------------------------------


class RehearsalIn(BaseModel):
    """How many measures of a framework, or an earlier rehearsal whose sample is asked again."""

    framework_key: str | None = Field(default=None, max_length=100)
    size: int = Field(default=10, ge=5, le=500)
    repeats_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def one_of_both(self) -> "RehearsalIn":
        if (self.framework_key is None) == (self.repeats_id is None):
            raise ValueError("name a framework or a rehearsal to repeat")
        return self


class RehearsalAnswerIn(BaseModel):
    answer: RehearsalAnswer


class QuestionAbout(BaseModel):
    """What the question is about, as it stood that day. Only what its kind needs is set."""

    title: str | None = None  # the record's
    count: int | None = None
    on: date | None = None
    record_kind: RecordKind | None = None
    record_id: uuid.UUID | None = None
    control_key: str | None = None
    item: ExpectedEvidenceItem | None = None  # what the guide lists, with its reference


class RehearsalAction(BaseModel):
    id: uuid.UUID
    status: ActionStatus
    owner_user_id: uuid.UUID | None
    due_on: date | None


class RaisedQuestion(BaseModel):
    requirement_code: str | None  # None: about the whole sample
    kind: RehearsalQuestionKind
    detail: QuestionAbout


class RehearsalQuestion(RaisedQuestion):
    id: uuid.UUID
    answer: RehearsalAnswer | None
    answered_at: datetime | None
    action: RehearsalAction | None


class SampledMeasure(BaseModel):
    code: str
    title_es: str | None
    title_en: str | None
    reason: PickReason
    implementation: Implementation | None  # as declared today


class RehearsalSummary(BaseModel):
    """Counts only: never a percentage or a verdict."""

    id: uuid.UUID
    framework_key: str
    framework_name: str
    started_at: datetime
    repeats_id: uuid.UUID | None
    measures: int
    raised: int  # by the records
    requests: int  # of the guide
    unanswered: int
    missing: int
    actions_open: int
    actions_closed: int


class RehearsalOut(RehearsalSummary):
    sample: list[SampledMeasure]
    questions: list[RehearsalQuestion]
    no_longer_raised: list[RaisedQuestion]  # by the records, in the rehearsal it repeats
    not_checked_again: int  # raised then, by a measure or a register this one did not look at


class RehearsableFramework(BaseModel):
    key: str
    name: str
    measures: int  # that may be picked today
    rehearsed: int  # of those, picked at least once


class Rehearsals(BaseModel):
    frameworks: list[RehearsableFramework]  # the one with most measures assessed first
    rehearsals: list[RehearsalSummary]  # newest first


# --- the questions -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Question:
    code: str | None
    kind: str
    detail: QuestionAbout


@dataclass(frozen=True, slots=True)
class _Records:
    """What the organization has recorded about the framework, read once."""

    assessments: dict[str, AssessmentOut]
    planned: set[str]
    measures: dict[str, RequirementDetail]
    by_control: dict[str, dict[uuid.UUID, PieceView]]
    cited: dict[uuid.UUID, PieceView]

    def pieces(self, code: str) -> list[PieceView]:
        found: dict[uuid.UUID, PieceView] = {}
        for control in self.measures[code].controls:
            found |= self.by_control.get(control.key, {})
        if code in self.assessments:
            ids = self.assessments[code].evidence_statement_ids
            found |= {i: self.cited[i] for i in ids if i in self.cited}
        return list(found.values())

    def facts(self, code: str) -> MeasureFacts:
        assessment = self.assessments.get(code)
        return MeasureFacts(
            implementation=assessment.implementation if assessment else None,
            planned=code in self.planned,
            pieces=[Piece(local_day(p.collected_at), p.opens) for p in self.pieces(code)],
            controls=[
                ControlFacts(
                    c.key,
                    check_failed=c.observed_status == "fail",
                    review_passed=c.review.status == "pass" if c.review else None,
                    review_until=c.review.valid_until if c.review else None,
                )
                for c in self.measures[code].controls
            ],
        )

    def one_person(self, code: str) -> bool:
        """The same person declared the measure, reviewed its controls and wrote its evidence."""
        assessment = self.assessments.get(code)
        reviewers = {c.review.reviewed_by for c in self.measures[code].controls if c.review}
        authors = {p.author for p in self.pieces(code)}
        return bool(
            assessment
            and assessment.implementation == "implemented"
            and reviewers == authors == {assessment.recorded_by}
        )


def _read(session: Session, member: Member, framework_key: str, codes: Collection[str]) -> _Records:
    org = member.organization_id
    detail = framework_detail(framework_key, member, session)
    measures = {r.code: r for r in detail.requirements if r.code in codes}
    assessments = _assessments(session, org, framework_key)
    actions = {
        a.requirement_code
        for a, _ in open_actions(session, org)
        if a.framework_key == framework_key and a.requirement_code
    }
    dated = {c for c, a in _assignments(session, org, framework_key).items() if a.due_on}
    return _Records(
        assessments=assessments,
        planned=actions | dated,
        measures=measures,
        by_control=pieces_by_control(
            session, org, {c.key for r in measures.values() for c in r.controls}
        ),
        cited=pieces_by_id(
            session,
            org,
            {i for c, a in assessments.items() if c in codes for i in a.evidence_statement_ids},
        ),
    )


def _declared(assessments: dict[str, AssessmentOut], codes: Collection[str]) -> set[str]:
    """Said to be done, wholly or partly: what an auditor asks to see and follows further."""
    return {
        c for c in codes if c in assessments and assessments[c].implementation != "not_implemented"
    }


def _requests(measure: RequirementDetail, seed: str) -> Iterator[_Question]:
    expected = measure.guidance.expected_evidence if measure.guidance else None
    if expected:
        for i in some(GUIDE_ITEMS, len(expected.items), seed, measure.code):
            yield _Question(measure.code, "expected", QuestionAbout(item=expected.items[i]))


def _questions(  # noqa: PLR0913 - one rehearsal: whose, of what, when, and the draw it follows
    session: Session,
    member: Member,
    framework_key: str,
    codes: Sequence[str],
    seed: str,
    before: Sequence[AuditRehearsalQuestion],
) -> list[_Question]:
    """In the sample's order. `before` are those of the rehearsal repeated: its requests of the
    guide are asked again as they were."""
    today = local_today()
    records = _read(session, member, framework_key, codes)
    declared = _declared(records.assessments, codes)
    threads = follow(
        session,
        member,
        framework_key,
        {c.key for code in declared for c in records.measures[code].controls},
        today,
        seed,
        {uuid.UUID(q.detail["record_id"]) for q in before if q.detail.get("record_id")},
    )
    asked_before: dict[str | None, list[_Question]] = defaultdict(list)
    for q in before:
        if q.kind == "expected":
            asked_before[q.requirement_code].append(
                _Question(q.requirement_code, q.kind, QuestionAbout.model_validate(q.detail))
            )
    out: list[_Question] = []
    for code in codes:
        out += [
            _Question(code, r.kind, QuestionAbout(on=r.on, control_key=r.control_key))
            for r in raised(records.facts(code), today)
        ]
        if code not in declared:
            continue
        for control in records.measures[code].controls:
            out += [  # once: the first measure that leads to the register asks for it
                _Question(
                    code,
                    a.kind,
                    QuestionAbout(
                        title=a.title,
                        count=a.count,
                        on=a.on,
                        record_kind=a.record_kind,
                        record_id=a.record_id,
                    ),
                )
                for a in threads.pop(control.key, [])
            ]
        out += asked_before[code] or _requests(records.measures[code], seed)
    alone = sum(records.one_person(code) for code in codes)
    if alone >= ONE_PERSON_FROM:
        out.append(_Question(None, "one_person", QuestionAbout(count=alone)))
    return out


def _population(session: Session, org: uuid.UUID, shape: FrameworkShape) -> set[str]:
    """What may be picked: what neither a person nor the recorded scope leaves out."""
    assessments = _assessments(session, org, shape.key)
    scope = _scope(session, org, shape.key)
    out = shape.excluded(scope.axis_values if scope else None) - assessments.keys()
    out |= {c for c, a in assessments.items() if a.applicability == "not_applicable"}
    return set(shape.codes - out)


def _group(code: str) -> str:
    return code.rpartition(".")[0] or code


# --- reading -------------------------------------------------------------------------------


def _rows(session: Session, org: uuid.UUID) -> list[AuditRehearsal]:
    return list(
        session.scalars(
            select(AuditRehearsal)
            .where(AuditRehearsal.organization_id == org)
            .order_by(AuditRehearsal.started_at.desc(), AuditRehearsal.id.desc())
        )
    )


def _row(session: Session, org: uuid.UUID, rehearsal_id: uuid.UUID) -> AuditRehearsal:
    found = session.scalar(
        select(AuditRehearsal).where(
            AuditRehearsal.organization_id == org, AuditRehearsal.id == rehearsal_id
        )
    )
    if found is None:
        raise _error(404, "compliance.rehearsal_not_found")
    return found


def _asked(
    session: Session, org: uuid.UUID, ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[AuditRehearsalQuestion]]:
    out: dict[uuid.UUID, list[AuditRehearsalQuestion]] = defaultdict(list)
    for q in session.scalars(
        select(AuditRehearsalQuestion)
        .where(
            AuditRehearsalQuestion.organization_id == org,
            AuditRehearsalQuestion.rehearsal_id.in_(ids),
        )
        .order_by(AuditRehearsalQuestion.position)
    ):
        out[q.rehearsal_id].append(q)
    return out


def _actions(
    session: Session, org: uuid.UUID, questions: Sequence[AuditRehearsalQuestion]
) -> dict[uuid.UUID, RehearsalAction]:
    found = actions_by_id(session, org, [q.action_id for q in questions if q.action_id])
    return {
        key: RehearsalAction(
            **state.model_dump(include={"id", "status", "owner_user_id", "due_on"})
        )
        for key, (_, state) in found.items()
    }


def _summary(
    row: AuditRehearsal,
    name: str,
    questions: Sequence[AuditRehearsalQuestion],
    actions: dict[uuid.UUID, RehearsalAction],
) -> RehearsalSummary:
    states = Counter(actions[q.action_id].status == "open" for q in questions if q.action_id)
    pending = [q for q in questions if q.action_id is None]
    requests = sum(q.kind == "expected" for q in questions)
    return RehearsalSummary(
        id=row.id,
        framework_key=row.framework_key,
        framework_name=name,
        started_at=row.started_at,
        repeats_id=row.repeats_id,
        measures=len(row.sample),
        raised=len(questions) - requests,
        requests=requests,
        unanswered=sum(q.answer is None for q in pending),
        missing=sum(q.answer == "missing" for q in pending),
        actions_open=states[True],
        actions_closed=states[False],
    )


def _raised(q: AuditRehearsalQuestion) -> RaisedQuestion:
    return RaisedQuestion(
        requirement_code=q.requirement_code,
        kind=cast(RehearsalQuestionKind, q.kind),
        detail=QuestionAbout.model_validate(q.detail),
    )


def _same(q: AuditRehearsalQuestion) -> tuple[Any, ...]:
    """What makes two questions the same one on two days: not the date or the count they state."""
    about = q.detail.get("record_id") or q.detail.get("control_key")
    return (None if q.detail.get("record_id") else q.requirement_code, q.kind, about)


def _checked_again(q: AuditRehearsalQuestion, before: AuditRehearsal, now: AuditRehearsal) -> bool:
    """Whether the repeat looked at what raised the question. A register is read only through a
    measure declared done, and evidence and reviews only of one declared done in full; when it no
    longer is, nothing is claimed about them."""
    sample = {s["code"]: s["implementation"] for s in now.sample}
    if q.requirement_code is None:
        return all(s["code"] in sample for s in before.sample)
    if q.detail.get("record_id"):
        return sample.get(q.requirement_code) in ("implemented", "partially_implemented")
    if q.kind in ("unanswered", "gap_without_plan"):
        return q.requirement_code in sample
    return sample.get(q.requirement_code) == "implemented"


def _out(session: Session, member: Member, rehearsal_id: uuid.UUID) -> RehearsalOut:
    org = member.organization_id
    row = _row(session, org, rehearsal_id)
    ids = [row.id, *([row.repeats_id] if row.repeats_id else [])]
    asked = _asked(session, org, ids)
    questions = asked[row.id]
    actions = _actions(session, org, questions)
    detail = framework_detail(row.framework_key, member, session)
    titles = {r.code: r for r in detail.requirements}
    assessments = _assessments(session, org, row.framework_key)
    now = {_same(q) for q in questions}
    gone = [
        q
        for q in (asked[row.repeats_id] if row.repeats_id else [])
        if q.kind != "expected" and _same(q) not in now
    ]
    before = _row(session, org, row.repeats_id) if row.repeats_id else row
    settled = [q for q in gone if _checked_again(q, before, row)]
    return RehearsalOut(
        **_summary(row, detail.name, questions, actions).model_dump(),
        sample=[
            SampledMeasure(
                code=s["code"],
                title_es=titles[s["code"]].title_es if s["code"] in titles else None,
                title_en=titles[s["code"]].title_en if s["code"] in titles else None,
                reason=cast(PickReason, s["reason"]),
                implementation=assessments[s["code"]].implementation
                if s["code"] in assessments
                else None,
            )
            for s in row.sample
        ],
        questions=[
            RehearsalQuestion(
                **_raised(q).model_dump(),
                id=q.id,
                answer=cast(RehearsalAnswer | None, q.answer),
                answered_at=q.answered_at,
                action=actions[q.action_id] if q.action_id else None,
            )
            for q in questions
        ],
        no_longer_raised=[_raised(q) for q in settled],
        not_checked_again=len(gone) - len(settled),
    )


# --- routes: contributors only, never an external auditor ------------------------------------

Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]
Admin = Annotated[Member, Depends(require_role(Role.ADMIN))]


@router.get("")
def list_rehearsals(member: Contributor, session: DbSession) -> Rehearsals:
    org = member.organization_id
    rows = _rows(session, org)
    followed = followed_frameworks(session, org)
    keys: set[str | None] = {r.framework_key for r in rows}
    names = usable_frameworks(session, org, keys | {f.key for f in followed})
    rows = [r for r in rows if r.framework_key in names]
    asked = _asked(session, org, [r.id for r in rows])
    actions = _actions(session, org, [q for qs in asked.values() for q in qs])
    picked: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        picked[r.framework_key] |= {s["code"] for s in r.sample}
    frameworks = []
    assessed: dict[str, int] = {}
    for shape in framework_shapes(session, [f for f in followed if f.key in names]):
        population = _population(session, org, shape)
        assessed[shape.key] = len(population & _assessments(session, org, shape.key).keys())
        frameworks.append(
            RehearsableFramework(
                key=shape.key,
                name=shape.name,
                measures=len(population),
                rehearsed=len(population & picked[shape.key]),
            )
        )
    frameworks.sort(key=lambda f: -assessed[f.key])
    return Rehearsals(
        frameworks=frameworks,
        rehearsals=[_summary(r, names[r.framework_key], asked[r.id], actions) for r in rows],
    )


@router.get("/{rehearsal_id}")
def read_rehearsal(
    rehearsal_id: uuid.UUID, member: Contributor, session: DbSession
) -> RehearsalOut:
    row = _row(session, member.organization_id, rehearsal_id)
    framework_in_plan(row.framework_key, member, session)
    return _out(session, member, rehearsal_id)


@router.post("", status_code=201)
def start_rehearsal(body: RehearsalIn, member: Contributor, session: DbSession) -> RehearsalOut:
    org = member.organization_id
    source = _row(session, org, body.repeats_id) if body.repeats_id else None
    key = source.framework_key if source else str(body.framework_key)
    framework_in_plan(key, member, session)
    followed = {f.key: f for f in followed_frameworks(session, org)}
    shapes = framework_shapes(session, [followed[key]] if key in followed else [])
    population = _population(session, org, shapes[0]) if shapes else set()
    framework = _framework(session, key)
    row_id = uuid.uuid4()
    if source:
        sample = [
            Picked(s["code"], cast(PickReason, s["reason"]))
            for s in source.sample
            if s["code"] in population
        ]
    else:
        seen = {s["code"] for r in _rows(session, org) if r.framework_key == key for s in r.sample}
        groups = {code: _group(code) for code in population}
        reasons = {p.code: p for p in draw(groups, body.size, str(row_id), frozenset(seen))}
        sample = [reasons[c] for c in official_order(framework, reasons)]
    if not sample:
        raise _error(409, "compliance.rehearsal_nothing_to_ask")
    seed = source.seed if source else row_id
    before = _asked(session, org, [source.id])[source.id] if source else []
    questions = _questions(session, member, key, [p.code for p in sample], str(seed), before)
    assessments = _assessments(session, org, key)
    session.add(
        AuditRehearsal(
            id=row_id,
            organization_id=org,
            framework_key=key,
            framework_version=framework.version,
            seed=seed,
            repeats_id=source.id if source else None,
            sample=[
                {
                    "code": p.code,
                    "reason": p.reason,
                    "implementation": assessments[p.code].implementation
                    if p.code in assessments
                    else None,
                }
                for p in sample
            ],
            started_by=member.user_id,
        )
    )
    session.flush()
    session.add_all(
        AuditRehearsalQuestion(
            organization_id=org,
            rehearsal_id=row_id,
            position=i,
            requirement_code=q.code,
            kind=q.kind,
            detail=q.detail.model_dump(mode="json", exclude_none=True),
        )
        for i, q in enumerate(questions)
    )
    session.flush()
    _record(session, member, row_id, "started", measures=str(len(sample)))
    return _out(session, member, row_id)


def _record(
    session: Session, member: Member, rehearsal_id: uuid.UUID, verb: str, **metadata: str
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"audit_rehearsal.{verb}",
        target_type="audit_rehearsal",
        target_id=str(rehearsal_id),
        actor_user_id=member.user_id,
        metadata=dict(metadata),
    )


def _open_question(
    session: Session, member: Member, rehearsal_id: uuid.UUID, question_id: uuid.UUID
) -> tuple[AuditRehearsal, AuditRehearsalQuestion]:
    """A question about to change, locked until this transaction ends: one action, never two."""
    org = member.organization_id
    row = _row(session, org, rehearsal_id)
    framework_in_plan(row.framework_key, member, session)
    question = session.scalar(
        select(AuditRehearsalQuestion)
        .where(
            AuditRehearsalQuestion.organization_id == org,
            AuditRehearsalQuestion.rehearsal_id == rehearsal_id,
            AuditRehearsalQuestion.id == question_id,
        )
        .with_for_update()
    )
    if question is None:
        raise _error(404, "compliance.rehearsal_question_not_found")
    if question.action_id is not None:
        raise _error(409, "compliance.rehearsal_question_has_action")
    return row, question


@router.post("/{rehearsal_id}/questions/{question_id}/answer")
def answer_question(
    rehearsal_id: uuid.UUID,
    question_id: uuid.UUID,
    body: RehearsalAnswerIn,
    member: Contributor,
    session: DbSession,
) -> RehearsalOut:
    _, question = _open_question(session, member, rehearsal_id, question_id)
    question.answer = body.answer
    question.answered_by = member.user_id
    question.answered_at = datetime.now(UTC)
    session.flush()
    _record(
        session, member, rehearsal_id, "answered", question=str(question_id), answer=body.answer
    )
    return _out(session, member, rehearsal_id)


@router.post("/{rehearsal_id}/questions/{question_id}/action", status_code=201)
def open_question_action(
    rehearsal_id: uuid.UUID,
    question_id: uuid.UUID,
    body: ActionIn,
    member: Admin,
    session: DbSession,
) -> RehearsalOut:
    """The caller words the action; the measure is the question's, whatever the body says."""
    row, question = _open_question(session, member, rehearsal_id, question_id)
    action = open_corrective_action(
        session,
        member,
        row.framework_key,
        body.model_copy(update={"requirement_code": question.requirement_code}),
    )
    question.action_id = action.id
    session.flush()
    _record(
        session,
        member,
        rehearsal_id,
        "actioned",
        question=str(question_id),
        corrective_action=str(action.id),
    )
    return _out(session, member, rehearsal_id)
