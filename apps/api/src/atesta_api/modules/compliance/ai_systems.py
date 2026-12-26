"""The register of the AI systems an organization uses or supplies (ai-systems spec, #878).

A person records what each system does, picks the official categories and decides. Grulla quotes the
texts of `ai_rules.yaml` and never proposes a category (ADR-005). Names and texts are customer
content: returned to members, never logged or copied into audit metadata.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.ai_rules import AiRules, ai_rules
from atesta_api.modules.compliance.ai_system_models import (
    AiSystem,
    AiSystemAssessment,
    AiSystemVersion,
)
from atesta_api.modules.compliance.privacy_rules import Rule, known
from atesta_api.modules.compliance.suppliers import author, current_suppliers, origin_names
from atesta_api.modules.compliance.text import (
    collapse,
    collapse_lines,
    filled,
    filled_lines,
    same_name,
)
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import words

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

AI_CONTROL = "ctl.ai_governance"

type AiSystemUse = Literal["planned", "in_use", "ended"]
type AiSystemOutcome = Literal["proceed", "stop"]
# What the latest assessment says of the current version: none yet, about an older one, go ahead or
# do not use it.
type AiSystemState = Literal["unassessed", "changed", "proceed", "stop"]
type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]
type Reader = Annotated[Member, Depends(require_member)]
type Admin = Annotated[Member, Depends(require_role(Role.ADMIN))]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _not_future(value: date | None) -> date | None:
    if value is not None and value > local_today():
        raise ValueError("the date is in the future")
    return value


def _official(options: list[Rule], value: list[str]) -> list[str]:
    """The keys the person picked, in the order of the official text."""
    if not known(options, value):
        raise ValueError("unknown option")
    return [r.key for r in options if r.key in value]


class AiSystemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=2000)
    roles: list[str] = Field(default_factory=list, max_length=20)
    supplier_id: uuid.UUID | None = None
    model: str = Field(default="", max_length=200)
    data: str = Field(default="", max_length=2000)
    personal_data: bool | None = None  # None: nobody has said it yet
    people: str = Field(default="", max_length=1000)
    owner: str = Field(default="", max_length=200)
    oversight: str = Field(default="", max_length=1000)
    started_on: date | None = None  # None: planned
    ended_on: date | None = None

    _name = field_validator("name")(filled)
    _purpose = field_validator("purpose")(filled_lines)
    _text = field_validator("model", "owner")(collapse)
    _lines = field_validator("data", "people", "oversight")(collapse_lines)
    _past = field_validator("started_on", "ended_on")(_not_future)

    @field_validator("roles")
    @classmethod
    def official(cls, value: list[str]) -> list[str]:
        return _official(ai_rules().roles, value)

    @model_validator(mode="after")
    def dates_in_order(self) -> "AiSystemIn":
        if self.started_on and self.ended_on and self.ended_on < self.started_on:
            raise ValueError("the use ends before it starts")
        return self


class AiSystemChangeIn(AiSystemIn):
    version_id: uuid.UUID  # the one the form was opened on


class AiAssessmentIn(BaseModel):
    version_id: uuid.UUID  # the one the person read
    categories: list[str] = Field(default_factory=list, max_length=50)  # empty: none applies
    effects: str = Field(min_length=1, max_length=5000)
    measures: str = Field(default="", max_length=5000)
    outcome: AiSystemOutcome
    reasoning: str = Field(min_length=1, max_length=2000)
    decided_on: date
    next_review_on: date | None = None

    _required = field_validator("effects", "reasoning")(filled_lines)
    _optional = field_validator("measures")(collapse_lines)
    _past = field_validator("decided_on")(_not_future)

    @field_validator("categories")
    @classmethod
    def official(cls, value: list[str]) -> list[str]:
        return _official(ai_rules().categories, value)

    @model_validator(mode="after")
    def dates_in_order(self) -> "AiAssessmentIn":
        if self.next_review_on is not None and self.next_review_on <= self.decided_on:
            raise ValueError("the next review comes after the decision")
        return self


class AiSystemValues(BaseModel):
    name: str
    purpose: str
    roles: list[str]
    supplier_id: uuid.UUID | None
    model: str
    data: str
    personal_data: bool | None
    people: str
    owner: str
    oversight: str
    started_on: date | None
    ended_on: date | None


class AiSystemOut(AiSystemValues):
    id: uuid.UUID
    version_id: uuid.UUID
    supplier_name: str | None  # its current name, also once the supplier ended
    use: AiSystemUse
    state: AiSystemState
    categories: list[str]  # of the latest assessment
    next_review_on: date | None


class AiSystemVersionOut(AiSystemValues):
    id: uuid.UUID
    supplier_name: str | None
    recorded_at: datetime


class AiAssessmentOut(BaseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    categories: list[str]
    effects: str
    measures: str
    outcome: AiSystemOutcome
    reasoning: str
    decided_on: date
    next_review_on: date | None
    recorded_at: datetime


class AiSystemDetail(AiSystemOut):
    versions: list[AiSystemVersionOut]  # latest first
    assessments: list[AiAssessmentOut]  # latest first


_VALUES = tuple(AiSystemValues.model_fields)
# What an assessment is about; a new name, owner or date does not ask for another.
_ASSESSED = tuple(k for k in _VALUES if k not in ("name", "owner", "started_on", "ended_on"))


@dataclass(slots=True)
class _System:
    versions: list[AiSystemVersion] = field(default_factory=list)  # latest first
    assessments: list[AiSystemAssessment] = field(default_factory=list)  # latest first

    @property
    def now(self) -> AiSystemVersion:
        return self.versions[0]

    @property
    def use(self) -> AiSystemUse:
        if self.now.ended_on is not None:
            return "ended"
        return "planned" if self.now.started_on is None else "in_use"

    @property
    def state(self) -> AiSystemState:
        if not self.assessments:
            return "unassessed"
        latest = self.assessments[0]
        # A decision to stop stands until the next one: editing the record never lifts it.
        if latest.outcome == "stop":
            return "stop"
        read = next(v for v in self.versions if v.id == latest.version_id)
        if any(getattr(read, k) != getattr(self.now, k) for k in _ASSESSED):
            return "changed"
        return "proceed"


def _systems(
    session: Session, org: uuid.UUID, only: uuid.UUID | None = None
) -> dict[uuid.UUID, _System]:
    """Every system with its history, by name."""
    found: dict[uuid.UUID, _System] = defaultdict(_System)
    versions = select(AiSystemVersion).where(AiSystemVersion.organization_id == org)
    assessments = select(AiSystemAssessment).where(AiSystemAssessment.organization_id == org)
    if only is not None:
        versions = versions.where(AiSystemVersion.system_id == only)
        assessments = assessments.where(AiSystemAssessment.system_id == only)
    for v in session.scalars(
        versions.order_by(AiSystemVersion.recorded_at.desc(), AiSystemVersion.id.desc())
    ):
        found[v.system_id].versions.append(v)
    for a in session.scalars(
        assessments.order_by(AiSystemAssessment.recorded_at.desc(), AiSystemAssessment.id.desc())
    ):
        found[a.system_id].assessments.append(a)
    return dict(sorted(found.items(), key=lambda i: (same_name(i[1].now.name), str(i[0]))))


def _values(row: AiSystemVersion | AiSystemIn) -> dict[str, object]:
    return {k: getattr(row, k) for k in _VALUES}


def _out(
    system_id: uuid.UUID, system: _System, suppliers: dict[uuid.UUID | None, str]
) -> AiSystemOut:
    latest = system.assessments[0] if system.assessments else None
    return AiSystemOut.model_validate(
        {
            **_values(system.now),
            "id": system_id,
            "version_id": system.now.id,
            "supplier_name": suppliers.get(system.now.supplier_id),
            "use": system.use,
            "state": system.state,
            "categories": latest.categories if latest else [],
            "next_review_on": latest.next_review_on if latest else None,
        }
    )


def _detail(session: Session, org: uuid.UUID, system_id: uuid.UUID) -> AiSystemDetail:
    system = _systems(session, org, system_id).get(system_id)
    if system is None:
        raise _error(404, "compliance.ai_system_not_found")
    suppliers = origin_names(session, org, {v.supplier_id for v in system.versions})
    return AiSystemDetail(
        **_out(system_id, system, suppliers).model_dump(),
        versions=[
            AiSystemVersionOut.model_validate(
                {
                    **_values(v),
                    "id": v.id,
                    "supplier_name": suppliers.get(v.supplier_id),
                    "recorded_at": v.recorded_at,
                }
            )
            for v in system.versions
        ],
        assessments=[
            AiAssessmentOut.model_validate(a, from_attributes=True) for a in system.assessments
        ],
    )


@router.get("/ai-rules")
def read_ai_rules(member: Reader) -> AiRules:
    """The official texts behind the register, for its page to quote."""
    return ai_rules()


@router.get("/ai-systems")
def list_ai_systems(member: Reader, session: DbSession) -> list[AiSystemOut]:
    org = member.organization_id
    systems = _systems(session, org)
    suppliers = origin_names(session, org, {s.now.supplier_id for s in systems.values()})
    return [_out(i, s, suppliers) for i, s in systems.items()]


@router.get("/ai-systems/{system_id}")
def read_ai_system(system_id: uuid.UUID, member: Reader, session: DbSession) -> AiSystemDetail:
    return _detail(session, member.organization_id, system_id)


def _lock(session: Session, org: uuid.UUID) -> None:
    """Names are unique among the systems that have not ended, and an assessment is about the
    current version, so the changes take turns; held until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"ai_systems:{org}"},
    )


def _check(
    session: Session,
    org: uuid.UUID,
    body: AiSystemIn,
    systems: dict[uuid.UUID, _System],
    own: uuid.UUID | None = None,
) -> None:
    before = systems[own].now.supplier_id if own else None  # a supplier that ended may stay
    if body.supplier_id not in (None, before) and body.supplier_id not in {
        s.id for s in current_suppliers(session, org)
    }:
        raise _error(422, "compliance.ai_system_supplier_unknown")
    taken = {same_name(s.now.name): i for i, s in systems.items() if s.use != "ended"}
    if body.ended_on is None and taken.get(same_name(body.name), own) != own:
        raise _error(409, "compliance.ai_system_name_taken")


def _write(session: Session, member: Member, system_id: uuid.UUID, body: AiSystemIn) -> None:
    session.add(
        AiSystemVersion(
            organization_id=member.organization_id,
            system_id=system_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
            **_values(body),
        )
    )
    session.flush()


def _audit(
    session: Session, member: Member, system_id: uuid.UUID, verb: str, **metadata: str | int
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"ai_system.{verb}",
        target_type="ai_system",
        target_id=str(system_id),
        actor_user_id=member.user_id,
        metadata=metadata,
    )


@router.post("/ai-systems", status_code=201)
def create_ai_system(body: AiSystemIn, member: Contributor, session: DbSession) -> AiSystemDetail:
    org = member.organization_id
    _lock(session, org)
    _check(session, org, body, _systems(session, org))
    system = AiSystem(organization_id=org, created_by=member.user_id)
    session.add(system)
    session.flush()
    _write(session, member, system.id, body)
    _audit(session, member, system.id, "created", roles=" ".join(body.roles))
    return _detail(session, org, system.id)


def _current(
    systems: dict[uuid.UUID, _System], system_id: uuid.UUID, version_id: uuid.UUID
) -> _System:
    system = systems.get(system_id)
    if system is None:
        raise _error(404, "compliance.ai_system_not_found")
    if version_id != system.now.id:  # somebody changed it since the person read it
        raise _error(409, "compliance.ai_system_changed")
    return system


@router.put("/ai-systems/{system_id}")
def change_ai_system(
    system_id: uuid.UUID, body: AiSystemChangeIn, member: Contributor, session: DbSession
) -> AiSystemDetail:
    """The whole system as a new version; saving without a change records nothing."""
    org = member.organization_id
    _lock(session, org)
    systems = _systems(session, org)
    now = _current(systems, system_id, body.version_id).now
    _check(session, org, body, systems, system_id)
    changed = [k for k in _VALUES if getattr(now, k) != getattr(body, k)]
    if changed:
        _write(session, member, system_id, body)
        _audit(session, member, system_id, "updated", fields=" ".join(changed))
    return _detail(session, org, system_id)


@router.post("/ai-systems/{system_id}/assessments", status_code=201)
def assess_ai_system(
    system_id: uuid.UUID, body: AiAssessmentIn, member: Admin, session: DbSession
) -> AiSystemDetail:
    org = member.organization_id
    _lock(session, org)
    now = _current(_systems(session, org, system_id), system_id, body.version_id).now
    if now.ended_on is not None:
        raise _error(409, "compliance.ai_system_ended")
    session.add(
        AiSystemAssessment(
            organization_id=org,
            system_id=system_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),
            **body.model_dump(),
        )
    )
    session.flush()
    who, lang = author(session, member)

    def say(key: str, **values: object) -> str:
        return words(lang, f"ai_systems.{key}").format(**values)

    picked = [r for r in ai_rules().categories if r.key in body.categories]
    named = "; ".join(
        f"{r.title_es} ({r.cite_es})" if lang == "es" else f"{r.title_en} ({r.cite_en})"
        for r in picked
    )
    statement = [
        say(
            "assessed",
            name=now.name,
            outcome=say(f"outcome.{body.outcome}"),
            date=body.decided_on.isoformat(),
            who=who,
        ),
        say("categories", categories=named) if named else say("no_categories"),
        say("reasons", text=body.reasoning),
    ]
    if body.next_review_on:
        statement.append(say("next_review", date=body.next_review_on.isoformat()))
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=AI_CONTROL,
        title=say("title", name=now.name),
        statement=" ".join(statement),
    )
    _audit(
        session,
        member,
        system_id,
        "assessed",
        outcome=body.outcome,
        categories=" ".join(body.categories),
    )
    return _detail(session, org, system_id)


# --- what falls due --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AiSystemDue:
    kind: Literal["ai_system_assessment", "ai_system_stopped", "ai_system_review"]
    id: uuid.UUID
    title: str
    due_on: date | None  # None for what has no date and is still to be done


def ai_system_dues(session: Session, org: uuid.UUID) -> list[AiSystemDue]:
    """Every date the register holds; callers pick the window."""
    out: list[AiSystemDue] = []
    for i, system in _systems(session, org).items():
        name = system.now.name
        if system.use == "ended":
            continue
        if system.use == "in_use" and system.state in ("unassessed", "changed"):
            out.append(AiSystemDue("ai_system_assessment", i, name, None))
        elif system.use == "in_use" and system.state == "stop":
            out.append(AiSystemDue("ai_system_stopped", i, name, None))
        elif system.assessments and (on := system.assessments[0].next_review_on) is not None:
            out.append(AiSystemDue("ai_system_review", i, name, on))
    return out
