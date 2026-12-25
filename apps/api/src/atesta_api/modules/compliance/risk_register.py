"""Risk register (risk-register spec): the organization's risks of any kind, who owns them, how a
person judges them before and after the controls, and how much risk management accepts.

Levels are read from the table of the risk method, the scale of the risk analyses, and nobody but
a person enters a judgement (ADR-005). Accepted analyses are read live, never copied. Titles,
descriptions and notes are customer content: never logged or put into audit metadata.
"""

import csv
import io
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal, cast

from atesta_core.dates import MADRID, add_months
from atesta_core.supplier_risk import SupplierRiskLevel
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.control_access import control_is_visible
from atesta_api.modules.compliance.corrective import (
    ActionChangeIn,
    ActionCloseIn,
    ActionNoteIn,
    ActionPlanIn,
    CorrectiveActionOut,
    Parent,
    add_action,
    check_owner,
    close_action,
    corrective_actions,
    open_actions,
    plan_action,
    reopen_action,
)
from atesta_api.modules.compliance.models import (
    RISK_CATEGORIES,
    Risk,
    RiskAppetite,
    RiskEvaluation,
    RiskVersion,
    Supplier,
    SupplierVersion,
)
from atesta_api.modules.compliance.register import _cell, _clean
from atesta_api.modules.compliance.risk import AnalysisSummary, analyses, replaced
from atesta_api.modules.compliance.risk_method import (
    ScaleTerm,
    Treatment,
    current_method,
    keys,
    methods,
)
from atesta_api.modules.compliance.suppliers import supplier_risks
from atesta_api.modules.compliance.text import filled
from atesta_api.modules.identity.api import (
    Member,
    Role,
    contributors,
    current_emails,
    require_member,
    require_role,
)
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

MAX_RISKS = 1000
MAX_REVIEW_MONTHS = 12
ANALYSIS_CATEGORY = "technology"  # what a system's risk analysis is about
COLUMNS = (
    "title",
    "description",
    "category",
    "status",
    "owner",
    "supplier",
    "controls",
    "impact",
    "likelihood",
    "level",
    "residual_impact",
    "residual_likelihood",
    "residual_level",
    "limit",
    "above_appetite",
    "treatment",
    "rationale",
    "accepted_by",
    "evaluated_on",
    "review_on",
)

type Category = Literal["legal", "financial", "operational", "technology"]
type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]
type Admin = Annotated[Member, Depends(require_role(Role.ADMIN))]
type Reader = Annotated[Member, Depends(require_member)]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# --- what goes in and out --------------------------------------------------------------------


class RiskFields(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    category: Category
    owner_user_id: uuid.UUID | None = None
    control_keys: list[str] = Field(default_factory=list, max_length=50)

    _title = field_validator("title")(filled)

    @field_validator("description")
    @classmethod
    def description_text(cls, value: str) -> str:
        return _clean(value, 2000)


class RiskChange(RiskFields):
    version_id: uuid.UUID  # the one the form was opened on


class RiskIn(RiskFields):
    supplier_id: uuid.UUID | None = None


class EvaluationIn(BaseModel):
    impact: str = Field(max_length=20)
    likelihood: str = Field(max_length=20)
    residual_impact: str = Field(max_length=20)
    residual_likelihood: str = Field(max_length=20)
    treatment: Treatment
    rationale: str = ""
    accepted_by: str | None = Field(default=None, max_length=200)
    limit: str | None = None  # the one on screen: an acceptance is a decision about it
    evaluated_on: date
    review_on: date

    @field_validator("rationale")
    @classmethod
    def rationale_text(cls, value: str) -> str:
        return _clean(value, 2000)

    @field_validator("accepted_by")
    @classmethod
    def accepted_by_text(cls, value: str | None) -> str | None:
        return None if value is None else filled(value)

    @model_validator(mode="after")
    def coherent(self) -> "EvaluationIn":
        if (self.treatment == "accept") != (self.accepted_by is not None):
            raise ValueError("an accepted risk, and only that, names who accepts it")
        if self.evaluated_on > local_today():
            raise ValueError("the evaluation is in the future")
        latest = add_months(self.evaluated_on, MAX_REVIEW_MONTHS)
        if not self.evaluated_on < self.review_on <= latest:
            raise ValueError("the next review is within 12 months of the evaluation")
        return self


class TaskIn(ActionPlanIn):
    title: str
    detail: str = ""

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _clean(value, 200, 1)

    @field_validator("detail")
    @classmethod
    def detail_text(cls, value: str) -> str:
        return _clean(value, 2000)


class AppetiteIn(BaseModel):
    limits: dict[Category, str]  # a category left out has no limit
    statement: str = ""
    approver_name: str = Field(min_length=1, max_length=200)
    approved_on: date

    _name = field_validator("approver_name")(filled)

    @field_validator("statement")
    @classmethod
    def statement_text(cls, value: str) -> str:
        return _clean(value, 2000)

    @field_validator("approved_on")
    @classmethod
    def not_future(cls, value: date) -> date:
        if value > local_today():
            raise ValueError("the approval is in the future")
        return value


class EvaluationOut(BaseModel):
    impact: str
    likelihood: str
    level: str
    residual_impact: str
    residual_likelihood: str
    residual_level: str
    treatment: Treatment
    rationale: str
    accepted_by: str | None
    evaluated_on: date
    review_on: date
    recorded_by: uuid.UUID
    recorded_at: datetime


class RiskVersionOut(BaseModel):
    title: str
    description: str
    category: Category
    owner_user_id: uuid.UUID | None
    control_keys: list[str]
    status: Literal["open", "closed"]
    note: str
    recorded_by: uuid.UUID
    recorded_at: datetime


class RiskSummary(BaseModel):
    id: uuid.UUID
    title: str
    description: str
    category: Category
    owner_user_id: uuid.UUID | None
    supplier_id: uuid.UUID | None
    supplier_name: str | None
    control_keys: list[str]
    status: Literal["open", "closed"]
    created_at: datetime
    evaluation: EvaluationOut | None
    above_appetite: bool | None  # None without an evaluation or a limit
    needs_decision: bool  # above it, and nobody has accepted that under the current limit
    review_overdue: bool
    open_actions: int


class RiskDetail(RiskSummary):
    version_id: uuid.UUID
    limit: str | None
    versions: list[RiskVersionOut]  # newest first
    evaluations: list[EvaluationOut]  # newest first
    actions: list[CorrectiveActionOut]


class AnalysisLine(BaseModel):
    """An accepted risk analysis, read live."""

    id: uuid.UUID
    title: str
    method_name: str
    residual_level: str | None  # the highest
    residual: dict[str, int]  # level -> threats
    above_appetite: int | None  # threats above the limit; None without one
    needs_decision: bool  # some are, and the acceptance is older than the limit
    review_on: date
    review_overdue: bool


class AppetiteOut(BaseModel):
    limits: dict[Category, str]
    statement: str
    approver_name: str
    approved_on: date
    recorded_at: datetime


class SupplierCandidate(BaseModel):
    """A supplier a person evaluated as high or very high, with no risk that answers to it."""

    supplier_id: uuid.UUID
    name: str
    service: str
    level: SupplierRiskLevel
    assessment_id: uuid.UUID


class RegisterOut(BaseModel):
    risks: list[RiskSummary]
    analyses: list[AnalysisLine]
    supplier_candidates: list[SupplierCandidate]  # highest first; recording one is a person's call
    appetite: AppetiteOut | None


class CategorySummary(BaseModel):
    category: Category
    open: int
    levels: dict[str, int]  # residual level -> risks
    limit: str | None
    above_appetite: int
    unevaluated: int
    unowned: int
    review_overdue: int


class AnalysesSummary(BaseModel):
    accepted: int
    levels: dict[str, int]  # residual level -> threats
    above_appetite: int
    review_overdue: int


class ExceedingRisk(BaseModel):
    id: uuid.UUID
    title: str
    category: Category
    residual_level: str
    treatment: Treatment
    owner_user_id: uuid.UUID | None


class RiskSummaryOut(BaseModel):
    on: date
    categories: list[CategorySummary]
    analyses: AnalysesSummary
    exceeding: list[ExceedingRisk]  # highest first
    undecided: int  # risks and analyses above the limit that nobody has accepted under it
    appetite: AppetiteOut | None


# --- reading ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Row:
    risk: Risk
    versions: list[RiskVersion]  # newest first, never empty
    evaluations: list[RiskEvaluation]  # newest first


def _end_of(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), time.min, MADRID)


def _rows(
    session: Session,
    org: uuid.UUID,
    *,
    only: uuid.UUID | None = None,
    before: datetime | None = None,
) -> list[_Row]:
    """Risks with their history, as recorded before a moment when one is given."""
    risks = select(Risk).where(Risk.organization_id == org)
    versions = select(RiskVersion).where(RiskVersion.organization_id == org)
    judged = select(RiskEvaluation).where(RiskEvaluation.organization_id == org)
    if only is not None:
        risks = risks.where(Risk.id == only)
        versions = versions.where(RiskVersion.risk_id == only)
        judged = judged.where(RiskEvaluation.risk_id == only)
    if before is not None:
        versions = versions.where(RiskVersion.recorded_at < before)
        judged = judged.where(RiskEvaluation.recorded_at < before)
    by_version: dict[uuid.UUID, list[RiskVersion]] = defaultdict(list)
    for v in session.scalars(versions.order_by(RiskVersion.recorded_at.desc(), RiskVersion.id)):
        by_version[v.risk_id].append(v)
    by_evaluation: dict[uuid.UUID, list[RiskEvaluation]] = defaultdict(list)
    for e in session.scalars(judged.order_by(RiskEvaluation.recorded_at.desc(), RiskEvaluation.id)):
        by_evaluation[e.risk_id].append(e)
    return [
        _Row(r, by_version[r.id], by_evaluation[r.id])
        for r in session.scalars(risks.order_by(Risk.created_at, Risk.id))
        if by_version[r.id]
    ]


def _row(session: Session, org: uuid.UUID, risk_id: uuid.UUID) -> _Row:
    found = _rows(session, org, only=risk_id)
    if not found:
        raise _error(404, "compliance.risk_not_found")
    return found[0]


def _lock(session: Session, risk_id: uuid.UUID) -> None:
    """Changes to one risk run one at a time, each on the state the last one left."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"risk:{risk_id}"}
    )


def _open_row(session: Session, org: uuid.UUID, risk_id: uuid.UUID) -> _Row:
    _lock(session, risk_id)
    row = _row(session, org, risk_id)
    if row.versions[0].status != "open":
        raise _error(409, "compliance.risk_closed")
    return row


def _appetite_out(row: RiskAppetite | None) -> AppetiteOut | None:
    return None if row is None else AppetiteOut.model_validate(row, from_attributes=True)


def _limit(appetite: RiskAppetite | None, method: str, category: str) -> str | None:
    """A limit speaks of the scale it was approved on, never of another method's."""
    if appetite is None or appetite.method != method:
        return None
    return appetite.limits.get(category)


def _appetites(
    session: Session, org: uuid.UUID, before: datetime | None = None
) -> list[RiskAppetite]:
    """Every approval, newest first."""
    query = select(RiskAppetite).where(RiskAppetite.organization_id == org)
    if before is not None:
        query = query.where(RiskAppetite.recorded_at < before)
    return list(session.scalars(query.order_by(RiskAppetite.recorded_at.desc(), RiskAppetite.id)))


def _newest(appetites: Sequence[RiskAppetite]) -> RiskAppetite | None:
    return appetites[0] if appetites else None


def _decided(
    appetites: Sequence[RiskAppetite], method: str, category: str, accepted_at: datetime
) -> bool:
    """Whether an acceptance was given under a limit as strict as today's. One given before there
    was a limit, or under a looser one, says nothing about it."""
    current = _limit(_newest(appetites), method, category)
    given = next((a for a in appetites if a.recorded_at <= accepted_at), None)
    limit = _limit(given, method, category)
    return limit is not None and current is not None and not _exceeds(method, limit, current)


def _exceeds(method: str, level: str, limit: str) -> bool:
    scale = keys(methods()[method].risks)
    return scale.index(level) > scale.index(limit)


def _evaluation(row: RiskEvaluation) -> EvaluationOut:
    table = methods()[row.method].tables().risk
    return EvaluationOut(
        impact=row.impact,
        likelihood=row.likelihood,
        level=table[row.impact, row.likelihood],
        residual_impact=row.residual_impact,
        residual_likelihood=row.residual_likelihood,
        residual_level=table[row.residual_impact, row.residual_likelihood],
        treatment=cast(Treatment, row.treatment),
        rationale=row.rationale,
        accepted_by=row.accepted_by,
        evaluated_on=row.evaluated_on,
        review_on=row.review_on,
        recorded_by=row.recorded_by,
        recorded_at=row.recorded_at,
    )


def _supplier_names(
    session: Session, org: uuid.UUID, ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, str]:
    rows = session.scalars(
        select(SupplierVersion)
        .where(SupplierVersion.organization_id == org, SupplierVersion.supplier_id.in_(set(ids)))
        .ext(distinct_on(SupplierVersion.supplier_id))
        .order_by(SupplierVersion.supplier_id, SupplierVersion.recorded_at.desc())
    )
    return {r.supplier_id: r.name for r in rows}


def _summary(
    row: _Row,
    appetites: Sequence[RiskAppetite],
    today: date,
    suppliers: Mapping[uuid.UUID, str],
    tasks: Mapping[uuid.UUID, int],
) -> RiskSummary:
    now = row.versions[0]
    latest = row.evaluations[0] if row.evaluations else None
    evaluation = _evaluation(latest) if latest else None
    limit = _limit(_newest(appetites), latest.method, now.category) if latest else None
    above = None
    decided = False
    if latest and evaluation and limit:
        above = _exceeds(latest.method, evaluation.residual_level, limit)
        # accepting it as a financial risk says nothing about it as a legal one
        decided = (
            latest.treatment == "accept"
            and _category_at(row, latest.recorded_at) == now.category
            and _decided(appetites, latest.method, now.category, latest.recorded_at)
        )
    supplier = row.risk.supplier_id
    return RiskSummary(
        id=row.risk.id,
        title=now.title,
        description=now.description,
        category=cast(Category, now.category),
        owner_user_id=now.owner_user_id,
        supplier_id=supplier,
        supplier_name=suppliers.get(supplier) if supplier else None,
        control_keys=now.control_keys,
        status=cast(Literal["open", "closed"], now.status),
        created_at=row.risk.created_at,
        evaluation=evaluation,
        above_appetite=above,
        needs_decision=now.status == "open" and above is True and not decided,
        review_overdue=now.status == "open" and latest is not None and latest.review_on < today,
        open_actions=tasks.get(row.risk.id, 0),
    )


def _category_at(row: _Row, moment: datetime) -> str:
    return next((v for v in row.versions if v.recorded_at <= moment), row.versions[-1]).category


def _position(method: str, level: str) -> int:
    return keys(methods()[method].risks).index(level)


def _height(row: _Row) -> int:
    """For sorting, highest first; a risk nobody has evaluated leads, since it is unknown."""
    if not row.evaluations:
        return len(current_method().risks)
    latest = row.evaluations[0]
    return _position(latest.method, _evaluation(latest).residual_level)


def risks(session: Session, org: uuid.UUID) -> list[RiskSummary]:
    """Open risks first, the highest residual level first."""
    rows = _rows(session, org)
    rows.sort(
        key=lambda r: (r.versions[0].status != "open", -_height(r), r.versions[0].title.casefold())
    )
    appetites, today = _appetites(session, org), local_today()
    named = {r.risk.supplier_id for r in rows if r.risk.supplier_id}
    suppliers = _supplier_names(session, org, named)
    tasks = Counter(a.risk_id for a, _ in open_actions(session, org) if a.risk_id)
    return [_summary(r, appetites, today, suppliers, tasks) for r in rows]


def supplier_candidates(session: Session, org: uuid.UUID) -> list[SupplierCandidate]:
    """What the supplier evaluations suggest, read live and never copied. A risk of the supplier
    answers to it while it is open, or once closed after the evaluation: a person already decided.
    """
    now = [(r.risk.supplier_id, r.versions[0]) for r in _rows(session, org) if r.risk.supplier_id]
    return [
        SupplierCandidate(
            supplier_id=s.supplier_id,
            name=s.name,
            service=s.service,
            level=s.level,
            assessment_id=s.assessment_id,
        )
        for s in sorted(supplier_risks(session, org), key=lambda s: (-s.score, s.name.casefold()))
        if s.level in ("high", "very_high")
        and not any(
            supplier == s.supplier_id and (v.status == "open" or v.recorded_at > s.evaluated_at)
            for supplier, v in now
        )
    ]


def _in_force(found: list[AnalysisSummary], before: datetime | None) -> list[AnalysisSummary]:
    """Accepted analyses that no accepted copy replaces, as recorded before a moment. An accepted
    analysis never changes, so today's content is what it held then."""
    accepted = [
        a for a in found if a.acceptance and (before is None or a.acceptance.recorded_at < before)
    ]
    gone = replaced({a.id: a.copied_from for a in found}, [a.id for a in accepted])
    return [a for a in accepted if a.id not in gone]


def _line(
    analysis: AnalysisSummary, appetites: Sequence[RiskAppetite], today: date
) -> AnalysisLine:
    assert analysis.acceptance is not None  # noqa: S101 - only accepted ones get here
    limit = _limit(_newest(appetites), analysis.method, ANALYSIS_CATEGORY)
    above = None
    if limit is not None:
        above = sum(n for k, n in analysis.residual.items() if _exceeds(analysis.method, k, limit))
    return AnalysisLine(
        id=analysis.id,
        title=analysis.title,
        method_name=analysis.method_name,
        residual_level=max(
            analysis.residual, key=lambda k: _position(analysis.method, k), default=None
        ),
        residual=analysis.residual,
        above_appetite=above,
        needs_decision=bool(above)
        and not _decided(
            appetites, analysis.method, ANALYSIS_CATEGORY, analysis.acceptance.recorded_at
        ),
        review_on=analysis.acceptance.review_on,
        review_overdue=analysis.acceptance.review_on < today,
    )


def _detail(session: Session, org: uuid.UUID, risk_id: uuid.UUID) -> RiskDetail:
    row = _row(session, org, risk_id)
    appetites = _appetites(session, org)
    supplier = row.risk.supplier_id
    actions = corrective_actions(session, org, Parent(risk_id=risk_id))
    summary = _summary(
        row,
        appetites,
        local_today(),
        _supplier_names(session, org, [supplier] if supplier else []),
        {risk_id: sum(a.status == "open" for a in actions)},
    )
    return RiskDetail(
        **summary.model_dump(),
        version_id=row.versions[0].id,
        limit=_limit(_newest(appetites), current_method().id, summary.category),
        versions=[RiskVersionOut.model_validate(v, from_attributes=True) for v in row.versions],
        evaluations=[_evaluation(e) for e in row.evaluations],
        actions=actions,
    )


@dataclass(frozen=True, slots=True)
class RiskDue:
    risk_id: uuid.UUID
    title: str
    owner_user_id: uuid.UUID | None
    due_on: date | None  # None when nobody has evaluated it


def risk_dues(session: Session, org: uuid.UUID) -> list[RiskDue]:
    """The next review of each open risk ("Ahora", the digest, the plan), with its owner while they
    can still do the work: otherwise it is everybody's."""
    rows = [r for r in _rows(session, org) if r.versions[0].status == "open"]
    owners = {r.versions[0].owner_user_id for r in rows} - {None}
    here = contributors(session, org, cast(set[uuid.UUID], owners))
    return [
        RiskDue(
            r.risk.id,
            r.versions[0].title,
            owner if (owner := r.versions[0].owner_user_id) in here else None,
            r.evaluations[0].review_on if r.evaluations else None,
        )
        for r in rows
    ]


def owned_risks(session: Session, org: uuid.UUID, user_id: uuid.UUID) -> list[uuid.UUID]:
    """The open risks in a person's name."""
    return [
        r.risk.id
        for r in _rows(session, org)
        if r.versions[0].status == "open" and r.versions[0].owner_user_id == user_id
    ]


def risk_summary(session: Session, org: uuid.UUID, on: date | None = None) -> RiskSummaryOut:
    """The open risks at the end of a day, for management. A later date reads as today."""
    today = local_today()
    day = min(on or today, today)
    before = _end_of(day)
    appetites = _appetites(session, org, before)
    appetite = _newest(appetites)
    found = [
        _summary(r, appetites, day, {}, {})
        for r in _rows(session, org, before=before)
        if r.versions[0].status == "open"
    ]
    lines = [_line(a, appetites, day) for a in _in_force(analyses(session, org), before)]
    threats: Counter[str] = Counter()
    for line in lines:
        threats.update(line.residual)
    scale = keys(current_method().risks)
    return RiskSummaryOut(
        on=day,
        categories=[
            _category(cast(Category, c), [r for r in found if r.category == c], appetite)
            for c in RISK_CATEGORIES
        ],
        analyses=AnalysesSummary(
            accepted=len(lines),
            levels=threats,
            above_appetite=sum(line.above_appetite or 0 for line in lines),
            review_overdue=sum(line.review_overdue for line in lines),
        ),
        exceeding=sorted(
            (
                ExceedingRisk(
                    id=r.id,
                    title=r.title,
                    category=r.category,
                    residual_level=r.evaluation.residual_level,
                    treatment=r.evaluation.treatment,
                    owner_user_id=r.owner_user_id,
                )
                for r in found
                if r.above_appetite and r.evaluation
            ),
            key=lambda r: (-scale.index(r.residual_level), r.title.casefold()),
        ),
        undecided=sum(r.needs_decision for r in found) + sum(x.needs_decision for x in lines),
        appetite=_appetite_out(appetite),
    )


def _category(
    category: Category, found: list[RiskSummary], appetite: RiskAppetite | None
) -> CategorySummary:
    return CategorySummary(
        category=category,
        open=len(found),
        levels=Counter(r.evaluation.residual_level for r in found if r.evaluation),
        limit=_limit(appetite, current_method().id, category),
        above_appetite=sum(r.above_appetite is True for r in found),
        unevaluated=sum(r.evaluation is None for r in found),
        unowned=sum(r.owner_user_id is None for r in found),
        review_overdue=sum(r.review_overdue for r in found),
    )


@router.get("/risks")
def list_risks(member: Reader, session: DbSession) -> RegisterOut:
    org = member.organization_id
    appetites = _appetites(session, org)
    return RegisterOut(
        risks=risks(session, org),
        analyses=[
            _line(a, appetites, local_today()) for a in _in_force(analyses(session, org), None)
        ],
        supplier_candidates=supplier_candidates(session, org),
        appetite=_appetite_out(_newest(appetites)),
    )


@router.get("/risks/summary")
def read_summary(member: Reader, session: DbSession, on: date | None = None) -> RiskSummaryOut:
    return risk_summary(session, member.organization_id, on)


@router.get("/risks/export.csv", response_class=Response)
def export_risks(member: Reader, session: DbSession, lang: Locale = "es") -> Response:
    org = member.organization_id
    found = risks(session, org)
    appetite = _newest(_appetites(session, org))
    method = current_method()
    owners = {r.owner_user_id for r in found if r.owner_user_id is not None}
    # an auditor reads the register without the team's addresses
    people = {} if member.role == Role.AUDITOR else current_emails(session, owners)

    def label(scale: list[ScaleTerm], key: str | None) -> str:
        term = next((t for t in scale if t.key == key), None)
        return "" if term is None else term.en if lang == "en" else term.es

    def word(path: str) -> str:
        return message(lang, f"risk_register.{path}")

    buffer = io.StringIO()
    buffer.write("\ufeff")  # UTF-8 byte order mark: Excel then reads accents correctly
    writer = csv.writer(buffer)
    writer.writerow(word(f"columns.{c}") for c in COLUMNS)
    for r in found:
        e = r.evaluation
        above = "unknown" if r.above_appetite is None else "yes" if r.above_appetite else "no"
        cells = [
            r.title,
            r.description,
            word(f"categories.{r.category}"),
            word(f"statuses.{r.status}"),
            people.get(r.owner_user_id, "") if r.owner_user_id else "",
            r.supplier_name or "",
            "; ".join(r.control_keys),
            label(method.levels, e.impact if e else None),
            label(method.likelihoods, e.likelihood if e else None),
            label(method.risks, e.level if e else None),
            label(method.levels, e.residual_impact if e else None),
            label(method.likelihoods, e.residual_likelihood if e else None),
            label(method.risks, e.residual_level if e else None),
            label(method.risks, _limit(appetite, method.id, r.category)),
            word(f"above.{above}"),
            message(lang, f"risk.treatments.{e.treatment}") if e else "",
            e.rationale if e else "",
            (e.accepted_by or "") if e else "",
            e.evaluated_on.isoformat() if e else "",
            e.review_on.isoformat() if e else "",
        ]
        writer.writerow(_cell(cell) for cell in cells)
    _audit(session, member, "risk_register", org, "exported", risks=len(found))
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": 'attachment; filename="risk-register.csv"'},
    )


@router.get("/risks/{risk_id}")
def read_risk(risk_id: uuid.UUID, member: Reader, session: DbSession) -> RiskDetail:
    return _detail(session, member.organization_id, risk_id)


# --- writing ---------------------------------------------------------------------------------


def _audit(  # noqa: PLR0913 - one audit event
    session: Session,
    member: Member,
    target: str,
    target_id: uuid.UUID,
    verb: str,
    **metadata: str | int | bool,
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"{target}.{verb}",
        target_type=target,
        target_id=str(target_id),
        actor_user_id=member.user_id,
        metadata=metadata,
    )


def _add_version(
    session: Session,
    member: Member,
    risk_id: uuid.UUID,
    body: RiskFields,
    *,
    status: str = "open",
    note: str = "",
) -> None:
    session.add(
        RiskVersion(
            organization_id=member.organization_id,
            risk_id=risk_id,
            title=body.title,
            description=body.description,
            category=body.category,
            owner_user_id=body.owner_user_id,
            control_keys=sorted(set(body.control_keys)),
            status=status,
            note=note,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
        )
    )
    session.flush()


def _check_controls(session: Session, found: Iterable[str]) -> None:
    if not all(control_is_visible(session, key) for key in found):
        raise _error(422, "compliance.risk_invalid")


@router.post("/risks", status_code=201)
def create_risk(body: RiskIn, member: Contributor, session: DbSession) -> RiskDetail:
    org = member.organization_id
    check_owner(session, org, body.owner_user_id)
    _check_controls(session, body.control_keys)
    if body.supplier_id is not None and not session.scalar(
        select(Supplier.id).where(Supplier.organization_id == org, Supplier.id == body.supplier_id)
    ):
        raise _error(404, "compliance.supplier_not_found")
    count = select(func.count()).select_from(Risk).where(Risk.organization_id == org)
    if (session.scalar(count) or 0) >= MAX_RISKS:
        raise _error(409, "compliance.risk_limit")
    risk = Risk(organization_id=org, supplier_id=body.supplier_id, created_by=member.user_id)
    session.add(risk)
    session.flush()
    _add_version(session, member, risk.id, body)
    _audit(session, member, "risk", risk.id, "created", category=body.category)
    return _detail(session, org, risk.id)


@router.put("/risks/{risk_id}")
def update_risk(
    risk_id: uuid.UUID, body: RiskChange, member: Contributor, session: DbSession
) -> RiskDetail:
    org = member.organization_id
    now = _open_row(session, org, risk_id).versions[0]
    if body.version_id != now.id:  # saving would undo what someone else changed
        raise _error(409, "compliance.risk_changed")
    if body.owner_user_id != now.owner_user_id:  # someone who left may stay named
        check_owner(session, org, body.owner_user_id)
    _check_controls(session, set(body.control_keys) - set(now.control_keys))
    _add_version(session, member, risk_id, body)
    _audit(session, member, "risk", risk_id, "updated", category=body.category)
    return _detail(session, org, risk_id)


def hand_over_risk(
    session: Session, member: Member, risk_id: uuid.UUID, owner: uuid.UUID | None
) -> None:
    """The same risk with another owner, as a new version (handover)."""
    now = _open_row(session, member.organization_id, risk_id).versions[0]
    kept = RiskFields.model_validate(now, from_attributes=True)
    _add_version(session, member, risk_id, kept.model_copy(update={"owner_user_id": owner}))
    _audit(session, member, "risk", risk_id, "updated", category=now.category)


@router.post("/risks/{risk_id}/evaluations", status_code=201)
def evaluate_risk(
    risk_id: uuid.UUID, body: EvaluationIn, member: Contributor, session: DbSession
) -> RiskDetail:
    org = member.organization_id
    now = _open_row(session, org, risk_id).versions[0]
    method = current_method()
    levels, likelihoods = keys(method.levels), keys(method.likelihoods)
    if not (
        {body.impact, body.residual_impact} <= set(levels)
        and {body.likelihood, body.residual_likelihood} <= set(likelihoods)
    ):
        raise _error(422, "compliance.risk_invalid")
    if levels.index(body.residual_impact) > levels.index(body.impact) or likelihoods.index(
        body.residual_likelihood
    ) > likelihoods.index(body.likelihood):
        raise _error(422, "compliance.risk_residual_higher")
    if body.treatment == "accept":
        if member.role not in (Role.OWNER, Role.ADMIN):
            raise _error(403, "compliance.risk_acceptance_admin")
        level = method.tables().risk[body.residual_impact, body.residual_likelihood]
        limit = _limit(_newest(_appetites(session, org)), method.id, now.category)
        if body.limit != limit:
            raise _error(409, "compliance.risk_limit_changed")
        if limit is not None and _exceeds(method.id, level, limit) and not body.rationale:
            raise _error(422, "compliance.risk_acceptance_reason")
    session.add(
        RiskEvaluation(
            organization_id=org,
            risk_id=risk_id,
            method=method.id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),
            **body.model_dump(exclude={"limit"}),
        )
    )
    session.flush()
    _audit(session, member, "risk", risk_id, "evaluated", treatment=body.treatment)
    return _detail(session, org, risk_id)


@router.post("/risks/{risk_id}/close", status_code=201)
def close_risk(
    risk_id: uuid.UUID, body: ActionNoteIn, member: Admin, session: DbSession
) -> RiskDetail:
    """It no longer applies. Its tasks are finished or dropped first, so none is left behind."""
    org = member.organization_id
    now = _open_row(session, org, risk_id).versions[0]
    if any(a.status == "open" for a in corrective_actions(session, org, Parent(risk_id=risk_id))):
        raise _error(409, "compliance.risk_open_actions")
    content = RiskFields.model_validate(now, from_attributes=True)
    _add_version(session, member, risk_id, content, status="closed", note=body.note)
    _audit(session, member, "risk", risk_id, "closed")
    return _detail(session, org, risk_id)


@router.post("/risks/{risk_id}/reopen", status_code=201)
def reopen_risk(
    risk_id: uuid.UUID, body: ActionNoteIn, member: Admin, session: DbSession
) -> RiskDetail:
    org = member.organization_id
    _lock(session, risk_id)
    now = _row(session, org, risk_id).versions[0]
    if now.status == "open":
        raise _error(409, "compliance.risk_open")
    content = RiskFields.model_validate(now, from_attributes=True)
    _add_version(session, member, risk_id, content, note=body.note)
    _audit(session, member, "risk", risk_id, "reopened")
    return _detail(session, org, risk_id)


@router.post("/risks/{risk_id}/actions", status_code=201)
def add_task(risk_id: uuid.UUID, body: TaskIn, member: Admin, session: DbSession) -> RiskDetail:
    org = member.organization_id
    _open_row(session, org, risk_id)
    parent = Parent(risk_id=risk_id)
    add_action(session, member, parent, body, title=body.title, detail=body.detail)
    return _detail(session, org, risk_id)


@router.post("/risks/{risk_id}/actions/{action_id}/plan", status_code=201)
def plan_task(
    risk_id: uuid.UUID,
    action_id: uuid.UUID,
    body: ActionChangeIn,
    member: Contributor,
    session: DbSession,
) -> RiskDetail:
    plan_action(session, member, Parent(risk_id=risk_id), action_id, body)
    return _detail(session, member.organization_id, risk_id)


@router.post("/risks/{risk_id}/actions/{action_id}/close", status_code=201)
def close_task(
    risk_id: uuid.UUID,
    action_id: uuid.UUID,
    body: ActionCloseIn,
    member: Contributor,
    session: DbSession,
) -> RiskDetail:
    close_action(session, member, Parent(risk_id=risk_id), action_id, body)
    return _detail(session, member.organization_id, risk_id)


@router.post("/risks/{risk_id}/actions/{action_id}/reopen", status_code=201)
def reopen_task(
    risk_id: uuid.UUID,
    action_id: uuid.UUID,
    body: ActionNoteIn,
    member: Admin,
    session: DbSession,
) -> RiskDetail:
    _open_row(session, member.organization_id, risk_id)
    reopen_action(session, member, Parent(risk_id=risk_id), action_id, body)
    return _detail(session, member.organization_id, risk_id)


@router.get("/risk-appetite")
def list_appetites(member: Reader, session: DbSession) -> list[AppetiteOut]:
    """Every approval, newest first."""
    rows = _appetites(session, member.organization_id)
    return [AppetiteOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/risk-appetite", status_code=201)
def approve_appetite(body: AppetiteIn, member: Admin, session: DbSession) -> AppetiteOut:
    method = current_method()
    if not set(body.limits.values()) <= set(keys(method.risks)):
        raise _error(422, "compliance.risk_invalid")
    row = RiskAppetite(
        organization_id=member.organization_id,
        method=method.id,
        limits=dict(body.limits),
        statement=body.statement,
        approver_name=body.approver_name,
        approved_on=body.approved_on,
        recorded_by=member.user_id,
        recorded_at=func.clock_timestamp(),
    )
    session.add(row)
    session.flush()
    session.refresh(row)
    _audit(session, member, "risk_appetite", row.id, "approved", categories=len(body.limits))
    return AppetiteOut.model_validate(row, from_attributes=True)
