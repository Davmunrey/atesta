"""Supplier register (supplier-register spec): who the organization depends on, what it agreed
with them, and when a person last reviewed them.

One generic model: no framework is named here (rule 9). Each review writes an evidence statement
on the common control. Atesta never decides whether a supplier is acceptable (ADR-005) and never
contacts one.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Literal, cast
from zoneinfo import ZoneInfo

from atesta_core.dates import add_months
from atesta_core.supplier_risk import SupplierRiskLevel, exposure
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import (
    CONTRACT_TERMS,
    Supplier,
    SupplierDocument,
    SupplierEvaluation,
    SupplierReview,
    SupplierVersion,
)
from atesta_api.modules.compliance.supplier_state import (
    assessment_states,
    current_evaluations,
    open_followups,
)
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.evidence.api import record_attestation, refuse_credential_link
from atesta_api.modules.identity.api import Member, Role, person, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(prefix="/api/v1/orgs/{org_id}/suppliers", tags=["compliance"])

SUPPLIER_CONTROL = "ctl.supplier_cloud_review"
MADRID = ZoneInfo("Europe/Madrid")

type Criticality = Literal["low", "important", "critical"]
type Outcome = Literal["acceptable", "with_measures", "not_acceptable"]
type DocumentKind = Literal["contract", "certificate"]
type Term = Literal[
    "service_levels",
    "responsibilities",
    "security_requirements",
    "incident_notice",
    "audit_right",
    "subcontracting",
    "vulnerabilities",
    "continuity",
    "exit",
]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _today() -> date:
    return datetime.now(MADRID).date()


def _not_future(value: date | None) -> date | None:
    if value is not None and value > _today():
        raise ValueError("the date is in the future")
    return value


class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    service: str = Field(min_length=1, max_length=500)
    criticality: Criticality
    cloud: bool
    personal_data: bool
    data_location: str = Field(default="", max_length=200)
    subcontractors: str = Field(default="", max_length=1000)
    security_contact: str = Field(default="", max_length=320)
    review_months: int = Field(ge=1, le=36)
    ended_on: date | None = None

    _required = field_validator("name", "service")(filled)
    _optional = field_validator("data_location", "subcontractors", "security_contact")(collapse)
    _past = field_validator("ended_on")(_not_future)


class SupplierDocumentIn(BaseModel):
    kind: DocumentKind
    title: str = Field(min_length=1, max_length=200)
    scope: str = Field(default="", max_length=1000)
    issuer: str = Field(default="", max_length=200)
    location_url: str | None = Field(
        default=None, min_length=9, max_length=2000, pattern=r"^https://\S+$"
    )
    starts_on: date
    expires_on: date | None = None
    terms: list[Term] = Field(default_factory=list, max_length=len(CONTRACT_TERMS))
    replaces: uuid.UUID | None = None

    _required = field_validator("title")(filled)
    _optional = field_validator("scope", "issuer")(collapse)

    @field_validator("location_url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        return None if value is None else refuse_credential_link(value)

    @model_validator(mode="after")
    def coherent(self) -> "SupplierDocumentIn":
        if self.expires_on is not None and self.expires_on < self.starts_on:
            raise ValueError("the end date is before the start date")
        if self.kind == "certificate" and self.terms:
            raise ValueError("only a contract has clauses")
        if self.kind == "contract" and self.issuer:
            raise ValueError("only a certificate has an issuer")
        return self


class SupplierReviewIn(BaseModel):
    reviewed_on: date
    outcome: Outcome
    impact: str = Field(min_length=1, max_length=2000)
    measures: str = Field(default="", max_length=2000)

    _past = field_validator("reviewed_on")(_not_future)
    _required = field_validator("impact")(filled)
    _optional = field_validator("measures")(collapse)

    @model_validator(mode="after")
    def measures_when_needed(self) -> "SupplierReviewIn":
        if self.outcome != "acceptable" and not self.measures:
            raise ValueError("this outcome needs the measures agreed")
        return self


class SupplierProfile(BaseModel):
    name: str
    service: str
    criticality: Criticality
    cloud: bool
    personal_data: bool
    data_location: str
    subcontractors: str
    security_contact: str
    review_months: int
    ended_on: date | None


class SupplierVersionOut(SupplierProfile):
    recorded_at: datetime


class SupplierDocumentOut(BaseModel):
    id: uuid.UUID
    kind: DocumentKind
    title: str
    scope: str
    issuer: str
    location_url: str | None
    starts_on: date
    expires_on: date | None
    terms: list[Term]
    recorded_at: datetime
    withdrawn_at: datetime | None


class SupplierReviewOut(BaseModel):
    reviewed_on: date
    outcome: Outcome
    impact: str
    measures: str
    recorded_at: datetime


class SupplierSummary(SupplierProfile):
    id: uuid.UUID
    created_at: datetime
    last_review: SupplierReviewOut | None
    next_review_on: date | None
    contracts: int  # in force today
    certificates: int  # in force today
    expired: int  # past their end date and not withdrawn
    next_expiry_on: date | None  # the soonest end date still ahead
    risk: SupplierRiskLevel | None  # the latest evaluation's; None until one is recorded
    risk_outdated: bool  # the record changed so that its exposure is another one


class SupplierOut(SupplierSummary):
    documents: list[SupplierDocumentOut]
    reviews: list[SupplierReviewOut]  # latest review date first
    versions: list[SupplierVersionOut]  # latest first


_PROFILE = tuple(SupplierProfile.model_fields)


@dataclass(frozen=True, slots=True)
class _Row:
    supplier: Supplier
    profile: SupplierVersion
    review: SupplierReview | None
    documents: list[SupplierDocument]
    evaluation: SupplierEvaluation | None

    @property
    def exposure(self) -> int:
        return exposure(self.profile.criticality, personal_data=self.profile.personal_data)

    @property
    def next_review_on(self) -> date | None:
        if self.review is None:
            return None
        return add_months(self.review.reviewed_on, self.profile.review_months)


def _expired(document: SupplierDocument, today: date) -> bool:
    return (
        document.withdrawn_at is None
        and document.expires_on is not None
        and document.expires_on < today
    )


def _in_force(document: SupplierDocument, today: date) -> bool:
    return (
        document.withdrawn_at is None
        and document.starts_on <= today
        and not _expired(document, today)
    )


def _rows(session: Session, org: uuid.UUID, only: uuid.UUID | None = None) -> list[_Row]:
    """Suppliers with their current version, current review and documents, by name."""
    suppliers = select(Supplier).where(Supplier.organization_id == org)
    versions = (
        select(SupplierVersion)
        .where(SupplierVersion.organization_id == org)
        .ext(distinct_on(SupplierVersion.supplier_id))
        .order_by(
            SupplierVersion.supplier_id,
            SupplierVersion.recorded_at.desc(),
            SupplierVersion.id.desc(),
        )
    )
    reviews = (
        select(SupplierReview)
        .where(SupplierReview.organization_id == org)
        .ext(distinct_on(SupplierReview.supplier_id))
        .order_by(
            SupplierReview.supplier_id,
            SupplierReview.reviewed_on.desc(),
            SupplierReview.recorded_at.desc(),
            SupplierReview.id.desc(),
        )
    )
    documents = (
        select(SupplierDocument)
        .where(SupplierDocument.organization_id == org)
        .order_by(SupplierDocument.recorded_at.desc(), SupplierDocument.id)
    )
    if only is not None:
        suppliers = suppliers.where(Supplier.id == only)
        versions = versions.where(SupplierVersion.supplier_id == only)
        reviews = reviews.where(SupplierReview.supplier_id == only)
        documents = documents.where(SupplierDocument.supplier_id == only)
    profile = {v.supplier_id: v for v in session.scalars(versions)}
    review = {r.supplier_id: r for r in session.scalars(reviews)}
    held: dict[uuid.UUID, list[SupplierDocument]] = defaultdict(list)
    for document in session.scalars(documents):
        held[document.supplier_id].append(document)
    evaluated = current_evaluations(assessment_states(session, org, only))
    rows = [
        _Row(s, profile[s.id], review.get(s.id), held[s.id], evaluated.get(s.id))
        for s in session.scalars(suppliers)
    ]
    return sorted(rows, key=lambda r: (r.profile.name.casefold(), r.supplier.id))


@dataclass(frozen=True, slots=True)
class CurrentSupplier:
    """A supplier that has not ended, with its contracts in force, for official forms."""

    id: uuid.UUID
    name: str
    contracts: list[SupplierDocument]


def current_suppliers(session: Session, org: uuid.UUID) -> list[CurrentSupplier]:
    today = _today()
    return [
        CurrentSupplier(
            row.supplier.id,
            row.profile.name,
            [d for d in reversed(row.documents) if d.kind == "contract" and _in_force(d, today)],
        )
        for row in _rows(session, org)
        if row.profile.ended_on is None
    ]


def origin_names(
    session: Session, org: uuid.UUID, ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID | None, str]:
    """The current names of these suppliers, and these documents' titles with their supplier's."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    documents = session.scalars(
        select(SupplierDocument).where(
            SupplierDocument.organization_id == org, SupplierDocument.id.in_(wanted)
        )
    )
    of = {d.id: d for d in documents}
    suppliers = wanted - of.keys() | {d.supplier_id for d in of.values()}
    latest = (
        select(SupplierVersion)
        .where(SupplierVersion.organization_id == org, SupplierVersion.supplier_id.in_(suppliers))
        .ext(distinct_on(SupplierVersion.supplier_id))
        .order_by(
            SupplierVersion.supplier_id,
            SupplierVersion.recorded_at.desc(),
            SupplierVersion.id.desc(),
        )
    )
    names: dict[uuid.UUID | None, str] = {v.supplier_id: v.name for v in session.scalars(latest)}
    return names | {i: f"{d.title} ({names[d.supplier_id]})" for i, d in of.items()}


def _row(session: Session, org: uuid.UUID, supplier_id: uuid.UUID) -> _Row:
    rows = _rows(session, org, supplier_id)
    if not rows:
        raise _error(404, "compliance.supplier_not_found")
    return rows[0]


def _active_row(session: Session, org: uuid.UUID, supplier_id: uuid.UUID) -> _Row:
    row = _row(session, org, supplier_id)
    if row.profile.ended_on is not None:
        raise _error(409, "compliance.supplier_ended")
    return row


def _review_out(review: SupplierReview) -> SupplierReviewOut:
    return SupplierReviewOut.model_validate(review, from_attributes=True)


def _summary(row: _Row, today: date) -> SupplierSummary:
    live = [d for d in row.documents if _in_force(d, today)]
    ahead = [
        d.expires_on
        for d in row.documents
        if d.withdrawn_at is None and d.expires_on is not None and d.expires_on >= today
    ]
    return SupplierSummary(
        id=row.supplier.id,
        created_at=row.supplier.created_at,
        **{k: getattr(row.profile, k) for k in _PROFILE},
        last_review=_review_out(row.review) if row.review else None,
        next_review_on=row.next_review_on,
        contracts=sum(d.kind == "contract" for d in live),
        certificates=sum(d.kind == "certificate" for d in live),
        expired=sum(_expired(d, today) for d in row.documents),
        next_expiry_on=min(ahead, default=None),
        risk=cast(SupplierRiskLevel, row.evaluation.level) if row.evaluation else None,
        risk_outdated=row.evaluation is not None and row.evaluation.exposure != row.exposure,
    )


def _out(session: Session, org: uuid.UUID, supplier_id: uuid.UUID) -> SupplierOut:
    row = _row(session, org, supplier_id)
    reviews = session.scalars(
        select(SupplierReview)
        .where(SupplierReview.organization_id == org, SupplierReview.supplier_id == supplier_id)
        .order_by(
            SupplierReview.reviewed_on.desc(),
            SupplierReview.recorded_at.desc(),
            SupplierReview.id.desc(),
        )
    )
    versions = session.scalars(
        select(SupplierVersion)
        .where(SupplierVersion.organization_id == org, SupplierVersion.supplier_id == supplier_id)
        .order_by(SupplierVersion.recorded_at.desc(), SupplierVersion.id.desc())
    )
    return SupplierOut(
        **_summary(row, _today()).model_dump(),
        documents=[
            SupplierDocumentOut.model_validate(d, from_attributes=True) for d in row.documents
        ],
        reviews=[_review_out(r) for r in reviews],
        versions=[SupplierVersionOut.model_validate(v, from_attributes=True) for v in versions],
    )


# --- what falls due ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SupplierDue:
    kind: Literal[
        "supplier_unreviewed",
        "supplier_review",
        "supplier_document",
        "supplier_assessment",
        "supplier_evaluation",
        "supplier_followup",
    ]
    supplier_id: uuid.UUID
    title: str
    due_on: date | None  # None for a supplier never reviewed and for answers to evaluate
    item_id: uuid.UUID | None = None  # the document, assessment or follow-up
    owner_user_id: uuid.UUID | None = None


def supplier_dues(session: Session, org: uuid.UUID) -> list[SupplierDue]:
    """Every date the register holds for suppliers that have not ended; callers pick the window.
    Only the columns that carry a date: the portfolio asks this of every organization."""
    profile = (
        select(
            SupplierVersion.supplier_id,
            SupplierVersion.name,
            SupplierVersion.review_months,
            SupplierVersion.ended_on,
        )
        .where(SupplierVersion.organization_id == org)
        .ext(distinct_on(SupplierVersion.supplier_id))
        .order_by(
            SupplierVersion.supplier_id,
            SupplierVersion.recorded_at.desc(),
            SupplierVersion.id.desc(),
        )
        .subquery()
    )
    review = (
        select(SupplierReview.supplier_id, SupplierReview.reviewed_on)
        .where(SupplierReview.organization_id == org)
        .ext(distinct_on(SupplierReview.supplier_id))
        .order_by(
            SupplierReview.supplier_id,
            SupplierReview.reviewed_on.desc(),
            SupplierReview.recorded_at.desc(),
            SupplierReview.id.desc(),
        )
        .subquery()
    )
    current = session.execute(
        select(profile.c.supplier_id, profile.c.name, profile.c.review_months, review.c.reviewed_on)
        .outerjoin(review, review.c.supplier_id == profile.c.supplier_id)
        .where(profile.c.ended_on.is_(None))
    ).all()
    if not current:
        return []
    held: dict[uuid.UUID, list[tuple[uuid.UUID, str, date | None]]] = defaultdict(list)
    for supplier_id, document_id, title, expires_on in session.execute(
        select(
            SupplierDocument.supplier_id,
            SupplierDocument.id,
            SupplierDocument.title,
            SupplierDocument.expires_on,
        )
        .where(
            SupplierDocument.organization_id == org,
            SupplierDocument.withdrawn_at.is_(None),
            SupplierDocument.expires_on.is_not(None),
        )
        .order_by(SupplierDocument.recorded_at.desc(), SupplierDocument.id)
    ):
        held[supplier_id].append((document_id, title, expires_on))
    out: list[SupplierDue] = []
    names: dict[uuid.UUID, str] = {}
    for supplier_id, name, months, reviewed_on in sorted(
        current, key=lambda row: (row.name.casefold(), row.supplier_id)
    ):
        names[supplier_id] = name
        if reviewed_on is None:
            out.append(SupplierDue("supplier_unreviewed", supplier_id, name, None))
        else:
            due_on = add_months(reviewed_on, months)
            out.append(SupplierDue("supplier_review", supplier_id, name, due_on))
        out += [
            SupplierDue("supplier_document", supplier_id, f"{title} ({name})", expires_on, held_id)
            for held_id, title, expires_on in held[supplier_id]
        ]
    for state in assessment_states(session, org):
        a = state.assessment
        if a.supplier_id not in names:
            continue
        title = f"{state.version.title} ({names[a.supplier_id]})"
        if state.unanswered:
            out.append(SupplierDue("supplier_assessment", a.supplier_id, title, a.answer_by, a.id))
        elif state.response is not None and state.evaluation is None:
            out.append(SupplierDue("supplier_evaluation", a.supplier_id, title, None, a.id))
    out += [
        SupplierDue(
            "supplier_followup",
            f.supplier_id,
            f"{f.title} ({names[f.supplier_id]})",
            now.due_on,
            f.id,
            now.owner_user_id,
        )
        for f, now in open_followups(session, org)
        if f.supplier_id in names and now.due_on is not None
    ]
    return out


@dataclass(frozen=True, slots=True)
class SupplierRiskView:
    """An active supplier's latest evaluated risk, for a risk register to offer to a person."""

    supplier_id: uuid.UUID
    name: str
    service: str
    level: SupplierRiskLevel
    score: int
    exposure: int
    gap_level: int
    gap_percent: float
    outdated: bool
    assessment_id: uuid.UUID
    evaluated_at: datetime


def supplier_risks(session: Session, org: uuid.UUID) -> list[SupplierRiskView]:
    return [
        SupplierRiskView(
            supplier_id=row.supplier.id,
            name=row.profile.name,
            service=row.profile.service,
            level=cast(SupplierRiskLevel, found.level),
            score=found.score,
            exposure=found.exposure,
            gap_level=found.gap_level,
            gap_percent=found.gap_percent,
            outdated=found.exposure != row.exposure,
            assessment_id=found.assessment_id,
            evaluated_at=found.recorded_at,
        )
        for row in _rows(session, org)
        if row.profile.ended_on is None and (found := row.evaluation) is not None
    ]


# --- routes --------------------------------------------------------------------------------


@router.get("")
def list_suppliers(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[SupplierSummary]:
    today = _today()
    return [_summary(row, today) for row in _rows(session, member.organization_id)]


@router.get("/{supplier_id}")
def read_supplier(
    supplier_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> SupplierOut:
    return _out(session, member.organization_id, supplier_id)


def _add_version(
    session: Session, member: Member, supplier_id: uuid.UUID, body: SupplierIn
) -> None:
    session.add(
        SupplierVersion(
            organization_id=member.organization_id,
            supplier_id=supplier_id,
            recorded_by=member.user_id,
            **body.model_dump(),
        )
    )
    session.flush()


def record_new(session: Session, member: Member, body: SupplierIn) -> uuid.UUID:
    """A supplier with its first version and its audit event; the import uses it too."""
    supplier = Supplier(organization_id=member.organization_id, created_by=member.user_id)
    session.add(supplier)
    session.flush()
    _add_version(session, member, supplier.id, body)
    record(
        session,
        organization_id=member.organization_id,
        action="supplier.created",
        target_type="supplier",
        target_id=str(supplier.id),
        actor_user_id=member.user_id,
        metadata={"criticality": body.criticality},
    )
    return supplier.id


def record_change(session: Session, member: Member, row: _Row, body: SupplierIn) -> None:
    """A new version and its audit event; nothing when the profile is the same."""
    changed = [k for k in _PROFILE if getattr(row.profile, k) != getattr(body, k)]
    if not changed:
        return
    _add_version(session, member, row.supplier.id, body)
    record(
        session,
        organization_id=member.organization_id,
        action="supplier.updated",
        target_type="supplier",
        target_id=str(row.supplier.id),
        actor_user_id=member.user_id,
        metadata={"fields": " ".join(changed)},
    )


@router.post("", status_code=201)
def create_supplier(
    body: SupplierIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> SupplierOut:
    return _out(session, member.organization_id, record_new(session, member, body))


@router.put("/{supplier_id}")
def update_supplier(
    supplier_id: uuid.UUID,
    body: SupplierIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> SupplierOut:
    """The whole profile, as a new version; saving without a change records nothing."""
    org = member.organization_id
    record_change(session, member, _row(session, org, supplier_id), body)
    return _out(session, org, supplier_id)


def _withdraw(
    session: Session, member: Member, supplier_id: uuid.UUID, document: SupplierDocument
) -> None:
    done = session.execute(
        update(SupplierDocument)
        .where(
            SupplierDocument.organization_id == member.organization_id,
            SupplierDocument.id == document.id,
            SupplierDocument.withdrawn_at.is_(None),
        )
        .values(withdrawn_at=datetime.now(UTC), withdrawn_by=member.user_id)
        .returning(SupplierDocument.id)
    ).first()
    if done is None:
        raise _error(409, "compliance.supplier_document_withdrawn")
    record(
        session,
        organization_id=member.organization_id,
        action="supplier.document_withdrawn",
        target_type="supplier",
        target_id=str(supplier_id),
        actor_user_id=member.user_id,
        metadata={"kind": document.kind, "document": str(document.id)},
    )


def _document(documents: Sequence[SupplierDocument], document_id: uuid.UUID) -> SupplierDocument:
    found = next((d for d in documents if d.id == document_id), None)
    if found is None:
        raise _error(404, "compliance.supplier_document_not_found")
    return found


@router.post("/{supplier_id}/documents", status_code=201)
def add_document(
    supplier_id: uuid.UUID,
    body: SupplierDocumentIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> SupplierOut:
    org = member.organization_id
    row = _active_row(session, org, supplier_id)
    if body.replaces is not None:
        same_kind = [d for d in row.documents if d.kind == body.kind]
        _withdraw(session, member, supplier_id, _document(same_kind, body.replaces))
    fields = body.model_dump(exclude={"replaces", "terms"})
    document = SupplierDocument(
        organization_id=org,
        supplier_id=supplier_id,
        recorded_by=member.user_id,
        terms=[t for t in CONTRACT_TERMS if t in body.terms],
        **fields,
    )
    session.add(document)
    session.flush()
    record(
        session,
        organization_id=org,
        action="supplier.document_added",
        target_type="supplier",
        target_id=str(supplier_id),
        actor_user_id=member.user_id,
        metadata={"kind": body.kind, "document": str(document.id)},
    )
    return _out(session, org, supplier_id)


@router.post("/{supplier_id}/documents/{document_id}/withdraw")
def withdraw_document(
    supplier_id: uuid.UUID,
    document_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> SupplierOut:
    row = _row(session, member.organization_id, supplier_id)
    _withdraw(session, member, supplier_id, _document(row.documents, document_id))
    session.expire_all()
    return _out(session, member.organization_id, supplier_id)


def _statement(lang: Locale, summary: SupplierSummary, body: SupplierReviewIn, email: str) -> str:
    def say(key: str, **values: object) -> str:
        return message(lang, f"suppliers.{key}").format(**values)

    parts = [
        say(
            "reviewed",
            name=summary.name,
            service=summary.service,
            criticality=say(f"criticality.{summary.criticality}"),
            outcome=say(f"outcome.{body.outcome}"),
            date=body.reviewed_on.isoformat(),
            email=email,
        ),
        say("impact", text=body.impact),
    ]
    if body.measures:
        parts.append(say("measures", text=body.measures))
    parts.append(
        say(
            "documents",
            contracts=summary.contracts,
            certificates=summary.certificates,
            expired=summary.expired,
        )
    )
    return " ".join(parts)


def record_review(
    session: Session, member: Member, row: _Row, body: SupplierReviewIn, risk: str = ""
) -> SupplierReview:
    """The review and its evidence statement, with the risk evaluated when there is one."""
    org = member.organization_id
    review = SupplierReview(
        organization_id=org,
        supplier_id=row.supplier.id,
        recorded_by=member.user_id,
        **{k: getattr(body, k) for k in SupplierReviewIn.model_fields},
    )
    session.add(review)
    session.flush()
    email, lang = author(session, member)
    statement = _statement(lang, _summary(row, _today()), body, email)
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=SUPPLIER_CONTROL,
        title=message(lang, "suppliers.title").format(name=row.profile.name),
        statement=f"{statement} {risk}".strip(),
    )
    record(
        session,
        organization_id=org,
        action="supplier.reviewed",
        target_type="supplier",
        target_id=str(row.supplier.id),
        actor_user_id=member.user_id,
        metadata={"outcome": body.outcome},
    )
    return review


def author(session: Session, member: Member) -> tuple[str, Locale]:
    email, locale = person(session, member.user_id)
    return email, "en" if locale == "en" else "es"


@router.post("/{supplier_id}/reviews", status_code=201)
def review_supplier(
    supplier_id: uuid.UUID,
    body: SupplierReviewIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> SupplierOut:
    org = member.organization_id
    record_review(session, member, _active_row(session, org, supplier_id), body)
    return _out(session, org, supplier_id)
