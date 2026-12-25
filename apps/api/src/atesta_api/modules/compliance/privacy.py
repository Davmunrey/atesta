"""Record of processing activities (privacy-register spec, #608): who answers for it, what is done
with personal data, and when a person last confirmed that it is current.

What is missing from an activity is listed as a fact; whether the processing is lawful is the
organization's judgement (ADR-005). Processors are suppliers of the supplier register.
"""

import csv
import io
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Annotated, Any, Literal, cast

from atesta_core.dates import add_months
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.privacy_models import (
    ImpactAssessment,
    ImpactDecision,
    ImpactScreening,
    PrivacyProfile,
    PrivacyReview,
    ProcessingActivity,
    ProcessingActivityVersion,
)
from atesta_api.modules.compliance.privacy_rules import PrivacyRules, Rule, find, privacy_rules
from atesta_api.modules.compliance.processors import ProcessorState, processor_states
from atesta_api.modules.compliance.register import _cell
from atesta_api.modules.compliance.suppliers import MADRID, _not_future
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, person, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(prefix="/api/v1/orgs/{org_id}/privacy", tags=["compliance"])

PRIVACY_CONTROL = "ctl.privacy_management"

type ActivityRole = Literal["controller", "joint", "processor"]
type Missing = Literal[
    "special_basis",
    "safeguard",
    "retention",
    "security",
    "processor_contract",
    "screening",
    "impact_decision",
]
type ImpactState = Literal[
    "not_screened",
    "not_needed",
    "needed",
    "drafted",
    "proceed",
    "consult",
    "stop",
    "with_controller",  # a processor: the controller does it
]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class PrivacyProfileIn(BaseModel):
    controller: str = Field(min_length=1, max_length=200)
    contact: str = Field(min_length=1, max_length=500)
    representative: str = Field(default="", max_length=500)
    officer: str = Field(default="", max_length=200)
    officer_contact: str = Field(default="", max_length=320)
    review_months: int = Field(ge=1, le=36)

    _required = field_validator("controller", "contact")(filled)
    _optional = field_validator("representative", "officer", "officer_contact")(collapse)


class PrivacyProfileOut(PrivacyProfileIn):
    recorded_at: datetime


class ActivityFields(BaseModel):
    name: str
    role: ActivityRole
    others: str
    purpose: str
    people: str
    data: str
    special_data: bool
    criminal_data: bool
    legal_basis: str | None
    basis_detail: str
    special_basis: str | None
    recipients: str
    transfers: str
    safeguard: str | None
    retention: str
    security: str
    supplier_ids: list[uuid.UUID]
    ended_on: date | None


class ActivityIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    role: ActivityRole
    others: str = Field(default="", max_length=1000)
    purpose: str = Field(min_length=1, max_length=2000)
    people: str = Field(default="", max_length=1000)
    data: str = Field(default="", max_length=2000)
    special_data: bool
    criminal_data: bool
    legal_basis: str | None = Field(default=None, max_length=50)
    basis_detail: str = Field(default="", max_length=1000)
    special_basis: str | None = Field(default=None, max_length=50)
    recipients: str = Field(default="", max_length=2000)
    transfers: str = Field(default="", max_length=1000)
    safeguard: str | None = Field(default=None, max_length=50)
    retention: str = Field(default="", max_length=1000)
    security: str = Field(default="", max_length=2000)
    supplier_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    ended_on: date | None = None

    _required = field_validator("name", "purpose")(filled)
    _optional = field_validator(
        "others",
        "people",
        "data",
        "basis_detail",
        "recipients",
        "transfers",
        "retention",
        "security",
    )(collapse)
    _past = field_validator("ended_on")(_not_future)

    @field_validator("supplier_ids")
    @classmethod
    def in_order(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        return sorted(set(value))  # the same choice in another order is not a change

    @model_validator(mode="after")
    def coherent(self) -> "ActivityIn":
        rules = privacy_rules()
        for options, key in (
            (rules.legal_bases, self.legal_basis),
            (rules.special_bases, self.special_basis),
            (rules.safeguards, self.safeguard),
        ):
            if key is not None and find(options, key) is None:
                raise ValueError("unknown option")
        if self.role != "processor" and not (self.legal_basis and self.people and self.data):
            raise ValueError("a controller records the legal basis, the people and the data")
        if self.role != "controller" and not self.others:
            raise ValueError("this role names the other controllers")
        if self.role == "controller" and self.others:
            raise ValueError("only a joint controller or a processor names others")
        if self.special_basis and not self.special_data:
            raise ValueError("only special categories have this condition")
        if self.safeguard and not self.transfers:
            raise ValueError("only a transfer has a safeguard")
        return self


class ActivityVersionOut(ActivityFields):
    recorded_at: datetime


class ImpactStatus(BaseModel):
    state: ImpactState
    decided_on: date | None = None
    next_review_on: date | None = None
    changed_since: bool = False  # the activity changed after the decision


class ActivityOut(ActivityFields):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    missing: list[Missing]
    impact: ImpactStatus
    processor_names: list[str]  # its suppliers, also once the activity or the supplier ended


class ActivityDetail(ActivityOut):
    versions: list[ActivityVersionOut]  # latest first


class PrivacyReviewIn(BaseModel):
    reviewed_on: date
    notes: str = Field(default="", max_length=2000)

    _past = field_validator("reviewed_on")(_not_future)
    _optional = field_validator("notes")(collapse)


class PrivacyReviewOut(PrivacyReviewIn):
    recorded_at: datetime


class ProcessingRegister(BaseModel):
    profile: PrivacyProfileOut | None
    activities: list[ActivityOut]  # by name, ended ones included
    reviews: list[PrivacyReviewOut]  # latest review date first
    next_review_on: date | None
    processors: list[
        ProcessorState
    ]  # suppliers that handle personal data or that an activity names


_FIELDS = tuple(ActivityFields.model_fields)


@dataclass(slots=True)
class ActivityRow:
    activity: ProcessingActivity
    version: ProcessingActivityVersion
    screening: ImpactScreening | None = None
    assessment: ImpactAssessment | None = None
    decision: ImpactDecision | None = None  # the latest decision on any text of the activity
    suppliers: list[ProcessorState] = field(default_factory=list)

    @property
    def current(self) -> bool:
        return self.version.ended_on is None

    @property
    def impact(self) -> ImpactStatus:
        if self.version.role == "processor":
            return ImpactStatus(state="with_controller")
        # "Consult" and "stop" hold until an administrator decides again, whatever a new check says.
        held = self.decision is not None and self.decision.outcome != "proceed"
        needed = self.screening is not None and self.screening.needed
        if self.decision is not None and (held or needed):
            newer = (
                self.assessment is not None and self.assessment.id != self.decision.assessment_id
            )
            return ImpactStatus(
                state="drafted" if newer else cast(ImpactState, self.decision.outcome),
                decided_on=self.decision.decided_on,
                next_review_on=self.decision.next_review_on,
                changed_since=self.version.recorded_at > self.decision.recorded_at,
            )
        if self.screening is None:
            return ImpactStatus(state="not_screened")
        if not self.screening.needed:
            return ImpactStatus(
                state="not_needed",
                changed_since=self.version.recorded_at > self.screening.recorded_at,
            )
        return ImpactStatus(state="drafted" if self.assessment else "needed")

    @property
    def undecided(self) -> bool:
        return self.impact.state in ("needed", "drafted")

    @property
    def missing(self) -> list[Missing]:
        v = self.version
        if not self.current:
            return []
        out: list[Missing] = []
        if v.role != "processor" and v.special_data and v.special_basis is None:
            out.append("special_basis")
        if v.transfers and v.safeguard is None:
            out.append("safeguard")
        if v.role != "processor" and not v.retention:
            out.append("retention")
        if not v.security:
            out.append("security")
        if any(s.role in (None, "processor") and not s.covered for s in self.suppliers):
            out.append("processor_contract")
        if v.role != "processor" and self.screening is None:
            out.append("screening")
        if self.undecided:
            out.append("impact_decision")
        return out


def _latest[T](
    session: Session, model: type[T], org: uuid.UUID, key: Any, *order: Any
) -> Sequence[T]:
    """The current row of each key: the first in this order."""
    table = cast(Any, model)
    statement = (
        select(model)
        .where(table.organization_id == org)
        .ext(distinct_on(key))
        .order_by(key, *order)
    )
    return session.scalars(statement).all()


def activity_rows(
    session: Session, org: uuid.UUID, only: uuid.UUID | None = None
) -> list[ActivityRow]:
    """Activities with their current version, processors and impact assessment, by name."""
    query = select(ProcessingActivity).where(ProcessingActivity.organization_id == org)
    if only is not None:
        query = query.where(ProcessingActivity.id == only)
    activities = session.scalars(query).all()
    if not activities:
        return []

    def current[T: (ProcessingActivityVersion, ImpactScreening, ImpactAssessment)](
        model: type[T],
    ) -> dict[uuid.UUID, T]:
        rows = _latest(
            session, model, org, model.activity_id, model.recorded_at.desc(), model.id.desc()
        )
        return {row.activity_id: row for row in rows}

    versions = current(ProcessingActivityVersion)
    screenings = current(ImpactScreening)
    assessments = current(ImpactAssessment)
    decided = session.execute(
        select(ImpactAssessment.activity_id, ImpactDecision)
        .join(
            ImpactDecision,
            (ImpactDecision.organization_id == ImpactAssessment.organization_id)
            & (ImpactDecision.assessment_id == ImpactAssessment.id),
        )
        .where(ImpactAssessment.organization_id == org)
        .order_by(ImpactDecision.recorded_at, ImpactDecision.id)
    )
    decisions: dict[uuid.UUID, ImpactDecision] = {}
    for activity_id, decision in decided:
        decisions[activity_id] = decision  # the last one stays
    used = {s for v in versions.values() for s in v.supplier_ids}
    states = {s.supplier_id: s for s in processor_states(session, org, used)}
    rows = [
        ActivityRow(
            a,
            versions[a.id],
            screenings.get(a.id),
            assessments.get(a.id),
            decisions.get(a.id),
            [states[s] for s in versions[a.id].supplier_ids if s in states],
        )
        for a in activities
    ]
    return sorted(rows, key=lambda r: (r.version.name.casefold(), r.activity.id))


def activity_row(session: Session, org: uuid.UUID, activity_id: uuid.UUID) -> ActivityRow:
    rows = activity_rows(session, org, activity_id)
    if not rows:
        raise _error(404, "compliance.activity_not_found")
    return rows[0]


def _activity_out(row: ActivityRow) -> ActivityOut:
    return ActivityOut(
        id=row.activity.id,
        created_at=row.activity.created_at,
        updated_at=row.version.recorded_at,
        missing=row.missing,
        impact=row.impact,
        processor_names=[s.name for s in row.suppliers],
        **{k: getattr(row.version, k) for k in _FIELDS},
    )


def _detail(session: Session, org: uuid.UUID, activity_id: uuid.UUID) -> ActivityDetail:
    row = activity_row(session, org, activity_id)
    versions = session.scalars(
        select(ProcessingActivityVersion)
        .where(
            ProcessingActivityVersion.organization_id == org,
            ProcessingActivityVersion.activity_id == activity_id,
        )
        .order_by(ProcessingActivityVersion.recorded_at.desc(), ProcessingActivityVersion.id.desc())
    )
    return ActivityDetail(
        **_activity_out(row).model_dump(),
        versions=[ActivityVersionOut.model_validate(v, from_attributes=True) for v in versions],
    )


def privacy_profile(session: Session, org: uuid.UUID) -> PrivacyProfile | None:
    return session.scalars(
        select(PrivacyProfile)
        .where(PrivacyProfile.organization_id == org)
        .order_by(PrivacyProfile.recorded_at.desc(), PrivacyProfile.id.desc())
        .limit(1)
    ).first()


def _reviews(session: Session, org: uuid.UUID) -> Sequence[PrivacyReview]:
    return session.scalars(
        select(PrivacyReview)
        .where(PrivacyReview.organization_id == org)
        .order_by(
            PrivacyReview.reviewed_on.desc(),
            PrivacyReview.recorded_at.desc(),
            PrivacyReview.id.desc(),
        )
    ).all()


DEFAULT_REVIEW_MONTHS = 12  # until an administrator records who answers for the register


def next_register_review(session: Session, org: uuid.UUID) -> date | None:
    reviews = _reviews(session, org)
    if not reviews:
        return None
    profile = privacy_profile(session, org)
    months = profile.review_months if profile else DEFAULT_REVIEW_MONTHS
    return add_months(reviews[0].reviewed_on, months)


def _register(session: Session, org: uuid.UUID) -> ProcessingRegister:
    rows = activity_rows(session, org)
    profile = privacy_profile(session, org)
    named = {s for r in rows if r.current for s in r.version.supplier_ids}
    return ProcessingRegister(
        profile=PrivacyProfileOut.model_validate(profile, from_attributes=True)
        if profile
        else None,
        activities=[_activity_out(r) for r in rows],
        reviews=[
            PrivacyReviewOut.model_validate(r, from_attributes=True) for r in _reviews(session, org)
        ],
        next_review_on=next_register_review(session, org),
        processors=processor_states(session, org, named, with_personal_data=True),
    )


# --- routes --------------------------------------------------------------------------------


@router.get("/rules")
def read_privacy_rules(member: Annotated[Member, Depends(require_member)]) -> PrivacyRules:
    """The official texts, options and time limits the privacy pages show."""
    del member  # any member may read them
    return privacy_rules()


@router.get("/register")
def read_processing_register(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> ProcessingRegister:
    return _register(session, member.organization_id)


@router.put("/profile")
def save_privacy_profile(
    body: PrivacyProfileIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ProcessingRegister:
    org = member.organization_id
    current = privacy_profile(session, org)
    values = body.model_dump()
    changed = [k for k, v in values.items() if current is None or getattr(current, k) != v]
    if changed:
        session.add(PrivacyProfile(organization_id=org, recorded_by=member.user_id, **values))
        session.flush()
        record(
            session,
            organization_id=org,
            action="privacy.profile_saved",
            target_type="privacy_profile",
            target_id=str(org),
            actor_user_id=member.user_id,
            metadata={"fields": " ".join(changed)},
        )
    return _register(session, org)


def _add_version(
    session: Session, member: Member, activity_id: uuid.UUID, body: ActivityIn
) -> None:
    session.add(
        ProcessingActivityVersion(
            organization_id=member.organization_id,
            activity_id=activity_id,
            recorded_by=member.user_id,
            **body.model_dump(),
        )
    )
    session.flush()


def _check_suppliers(session: Session, org: uuid.UUID, ids: list[uuid.UUID]) -> None:
    if len(processor_states(session, org, set(ids))) != len(ids):
        raise _error(422, "compliance.activity_supplier_unknown")


@router.post("/activities", status_code=201)
def create_processing_activity(
    body: ActivityIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ActivityDetail:
    org = member.organization_id
    _check_suppliers(session, org, body.supplier_ids)
    activity = ProcessingActivity(organization_id=org, created_by=member.user_id)
    session.add(activity)
    session.flush()
    _add_version(session, member, activity.id, body)
    record(
        session,
        organization_id=org,
        action="processing_activity.created",
        target_type="processing_activity",
        target_id=str(activity.id),
        actor_user_id=member.user_id,
        metadata={"role": body.role, "processors": len(body.supplier_ids)},
    )
    return _detail(session, org, activity.id)


@router.get("/activities/{activity_id}")
def read_processing_activity(
    activity_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> ActivityDetail:
    return _detail(session, member.organization_id, activity_id)


@router.put("/activities/{activity_id}")
def update_processing_activity(
    activity_id: uuid.UUID,
    body: ActivityIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ActivityDetail:
    """The whole activity, as a new version; saving without a change records nothing."""
    org = member.organization_id
    current = activity_row(session, org, activity_id).version
    changed = [k for k in _FIELDS if getattr(current, k) != getattr(body, k)]
    if changed:
        _check_suppliers(session, org, body.supplier_ids)
        _add_version(session, member, activity_id, body)
        record(
            session,
            organization_id=org,
            action="processing_activity.updated",
            target_type="processing_activity",
            target_id=str(activity_id),
            actor_user_id=member.user_id,
            metadata={"fields": " ".join(changed)},
        )
    return _detail(session, org, activity_id)


@router.post("/reviews", status_code=201)
def confirm_processing_register(
    body: PrivacyReviewIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ProcessingRegister:
    """A person confirms that the record is current; it writes evidence on the common control."""
    org = member.organization_id
    current = [r for r in activity_rows(session, org) if r.current]
    if not current:
        raise _error(409, "compliance.privacy_register_empty")
    session.add(PrivacyReview(organization_id=org, recorded_by=member.user_id, **body.model_dump()))
    session.flush()
    email, locale = person(session, member.user_id)
    lang: Locale = "en" if locale == "en" else "es"

    def say(key: str, **values: object) -> str:
        return message(lang, f"privacy.{key}").format(**values)

    parts = [
        say(
            "confirmed",
            date=body.reviewed_on.isoformat(),
            email=email,
            activities=len(current),
            incomplete=sum(bool(r.missing) for r in current),
        )
    ]
    if body.notes:
        parts.append(say("notes", text=body.notes))
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=PRIVACY_CONTROL,
        title=say("confirmed_title"),
        statement=" ".join(parts),
    )
    record(
        session,
        organization_id=org,
        action="privacy.register_confirmed",
        target_type="privacy_register",
        target_id=str(org),
        actor_user_id=member.user_id,
        metadata={"activities": len(current)},
    )
    return _register(session, org)


CSV_COLUMNS = (
    "name",
    "role",
    "others",
    "purpose",
    "people",
    "data",
    "special_data",
    "criminal_data",
    "legal_basis",
    "basis_detail",
    "special_basis",
    "recipients",
    "processors",
    "transfers",
    "safeguard",
    "retention",
    "security",
    "updated_at",
    "ended_on",
)


@router.get("/register.csv", response_class=Response)
def processing_register_csv(
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
    lang: Locale = "es",
) -> Response:
    """The record in the reader's language, ended activities included."""
    org = member.organization_id
    rules = privacy_rules()

    def say(key: str) -> str:
        return message(lang, f"privacy.csv.{key}")

    def option(options: list[Rule], key: str | None) -> str:
        rule = find(options, key)
        if rule is None:
            return ""
        return (
            f"{rule.title_en} ({rule.cite_en})"
            if lang == "en"
            else f"{rule.title_es} ({rule.cite_es})"
        )

    buffer = io.StringIO()
    buffer.write("\ufeff")  # UTF-8 byte order mark: Excel then reads accents correctly
    writer = csv.writer(buffer)
    profile = privacy_profile(session, org)
    for key in ("controller", "contact", "representative", "officer", "officer_contact"):
        writer.writerow(["# " + say(key), _cell(getattr(profile, key) if profile else "")])
    writer.writerow(say(f"columns.{c}") for c in CSV_COLUMNS)
    for row in activity_rows(session, org):
        values: dict[str, object] = {k: getattr(row.version, k) for k in _FIELDS}
        values |= {
            "role": say(f"role.{row.version.role}"),
            "special_data": say("yes" if row.version.special_data else "no"),
            "criminal_data": say("yes" if row.version.criminal_data else "no"),
            "legal_basis": option(rules.legal_bases, row.version.legal_basis),
            "special_basis": option(rules.special_bases, row.version.special_basis),
            "safeguard": option(rules.safeguards, row.version.safeguard),
            "processors": "; ".join(s.name for s in row.suppliers),
            "updated_at": row.version.recorded_at.astimezone(MADRID).date().isoformat(),
        }
        writer.writerow(_cell(values[c]) for c in CSV_COLUMNS)  # OWASP CSV injection
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": 'attachment; filename="processing-register.csv"'},
    )


# --- what falls due ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PrivacyDue:
    kind: Literal["privacy_register_review", "impact_assessment", "impact_review"]
    id: uuid.UUID
    title: str
    due_on: date | None  # None for what has no date and is still to be done


def privacy_dues(session: Session, org: uuid.UUID) -> list[PrivacyDue]:
    """Every date the record of processing holds; callers pick the window."""
    rows = [r for r in activity_rows(session, org) if r.current]
    if not rows:
        return []
    out = [PrivacyDue("privacy_register_review", org, "", next_register_review(session, org))]
    for row in rows:
        impact = row.impact
        name = row.version.name
        if row.undecided:
            out.append(PrivacyDue("impact_assessment", row.activity.id, name, None))
        elif impact.next_review_on is not None:
            out.append(PrivacyDue("impact_review", row.activity.id, name, impact.next_review_on))
    return out
