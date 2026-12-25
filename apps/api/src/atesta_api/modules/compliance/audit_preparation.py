"""The preparation of an external audit (external-audits spec): its steps, what changed since the
last one and what there is to show for the time between them.

Read from the records each time and stored nowhere. It shows where the organization is weak, so an
external auditor never reads it. Counts and dates, never a percentage or a verdict (ADR-005).
"""

import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from atesta_core.dates import MADRID, local_day
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import String, func, literal_column, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.audit_steps import (
    StepKey,
    audit_steps,
    cycle_start,
    falls_due_step,
    mapped_controls,
    previous_audit,
    since_of,
)
from atesta_api.modules.compliance.audits import AUDIT_CONTROL, AuditKind, audit_rows
from atesta_api.modules.compliance.continuity import CONTINUITY_CONTROL
from atesta_api.modules.compliance.due import all_dues
from atesta_api.modules.compliance.incidents import INCIDENT_CONTROL
from atesta_api.modules.compliance.management_facts import actions_done
from atesta_api.modules.compliance.models import (
    Asset,
    Incident,
    Policy,
    Requirement,
    RequirementAssessment,
    Risk,
    Supplier,
)
from atesta_api.modules.compliance.objectives import GOVERNANCE_CONTROL
from atesta_api.modules.compliance.policies import POLICY_CONTROL
from atesta_api.modules.compliance.register import official_order
from atesta_api.modules.compliance.risk import RISK_CONTROL
from atesta_api.modules.compliance.routines import ACCESS_CONTROL
from atesta_api.modules.compliance.routines import due_items as routine_items
from atesta_api.modules.compliance.suppliers import SUPPLIER_CONTROL
from atesta_api.modules.compliance.training import TRAINING_CONTROL
from atesta_api.modules.identity.api import Member, Role, require_role
from atesta_api.platform.audit import AuditEvent
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/internal-audits", tags=["compliance"])

type Declared = Literal["implemented", "partially_implemented", "not_implemented", "not_applicable"]
type NewKey = Literal["policies", "suppliers", "assets", "risks", "incidents"]
type ShownKey = Literal[
    "access_reviews",
    "policies",
    "training",
    "suppliers",
    "continuity",
    "risk_analyses",
    "internal_audits",
    "minutes",
    "incidents",
    "corrective_actions",
]

_NEW: dict[NewKey, type[Policy | Supplier | Asset | Risk | Incident]] = {
    "policies": Policy,
    "suppliers": Supplier,
    "assets": Asset,
    "risks": Risk,
    "incidents": Incident,
}
# What each register leaves done, by its audit event, and the control that asks for it.
_SHOWN: dict[ShownKey, tuple[str, str | None]] = {
    "access_reviews": ("access_review.closed", ACCESS_CONTROL),
    "policies": ("policy.approved", POLICY_CONTROL),
    "training": ("training.closed", TRAINING_CONTROL),
    "suppliers": ("supplier.reviewed", SUPPLIER_CONTROL),
    "continuity": ("continuity.tested", CONTINUITY_CONTROL),
    "risk_analyses": ("risk_analysis.accepted", RISK_CONTROL),
    "internal_audits": ("internal_audit.concluded", AUDIT_CONTROL),
    "minutes": ("meeting.approved", GOVERNANCE_CONTROL),
    # Nothing recorded is no gap here: there may have been no incident.
    "incidents": ("incident.closed", None),
}
_CONTROLS = {
    INCIDENT_CONTROL,
    *(control for _, control in _SHOWN.values() if control is not None),
}


class PreparationStep(BaseModel):
    key: StepKey
    by: date
    done: bool
    count: int
    unevidenced: int
    frameworks: list[str]
    planned_on: date | None


class PreviousAudit(BaseModel):
    id: uuid.UUID
    title: str
    kind: AuditKind
    finished_on: date


class MeasureChange(BaseModel):
    framework_key: str
    code: str
    title_es: str
    title_en: str | None
    before: Declared
    now: Declared


class NewRecords(BaseModel):
    key: NewKey
    count: int


class Shown(BaseModel):
    """What was recorded as done in one register since the last audit."""

    key: ShownKey
    count: int
    months: int  # different months with something recorded
    last_on: date | None


class Preparation(BaseModel):
    today: date
    since: date
    previous: PreviousAudit | None  # None: no earlier one is recorded, and `since` is a year back
    steps: list[PreparationStep]
    changed: list[MeasureChange]
    first_assessed: int  # measures with no declaration on that day
    new: list[NewRecords]
    shown: list[Shown]


def _declared(applicability: str, implementation: str) -> str:
    return "not_applicable" if applicability == "not_applicable" else implementation


def _at(
    session: Session, org: uuid.UUID, keys: Sequence[str], moment: datetime | None
) -> dict[tuple[str, str], str]:
    """Each measure as it was declared at a moment, or now."""
    row = RequirementAssessment
    query = select(row).where(row.organization_id == org, row.framework_key.in_(keys))
    if moment is not None:
        query = query.where(row.recorded_at < moment)
    latest = query.ext(distinct_on(row.framework_key, row.requirement_code)).order_by(
        row.framework_key.desc(),
        row.requirement_code.desc(),
        row.recorded_at.desc(),
        row.id.desc(),
    )
    return {
        (r.framework_key, r.requirement_code): _declared(r.applicability, r.implementation)
        for r in session.scalars(latest)
    }


def _changes(
    session: Session, org: uuid.UUID, keys: Sequence[str], start: datetime
) -> tuple[list[MeasureChange], int]:
    before, now = _at(session, org, keys, start), _at(session, org, keys, None)
    out: list[MeasureChange] = []
    first = 0
    for key in keys:
        current = {
            r.code: r
            for r in session.scalars(
                select(Requirement).where(
                    Requirement.framework_key == key, Requirement.retired_at.is_(None)
                )
            )
        }
        for code in official_order(None, current):
            was, state = before.get((key, code)), now.get((key, code))
            if state is None or was == state:
                continue
            if was is None:
                first += 1
                continue
            out.append(
                MeasureChange.model_validate(
                    {
                        "framework_key": key,
                        "code": code,
                        "title_es": current[code].title_es,
                        "title_en": current[code].title_en,
                        "before": was,
                        "now": state,
                    }
                )
            )
    return out, first


def _new(session: Session, org: uuid.UUID, start: datetime) -> list[NewRecords]:
    counts = session.execute(
        select(
            *(
                select(func.count())
                .where(row.organization_id == org, row.created_at >= start)
                .scalar_subquery()
                .label(key)
                for key, row in _NEW.items()
            )
        )
    ).one()
    return [NewRecords(key=k, count=n) for k in _NEW if (n := counts._mapping[k])]


def _shown(
    session: Session, org: uuid.UUID, frameworks: Sequence[str], start: datetime
) -> list[Shown]:
    """Those with something recorded, and those a framework asks for with nothing."""
    month = literal_column(
        "to_char(timezone('Europe/Madrid', audit_events.occurred_at), 'YYYY-MM')", String
    )
    found = {
        action: (count, months, last)
        for action, count, months, last in session.execute(
            select(
                AuditEvent.action,
                func.count(),
                func.count(month.distinct()),
                func.max(AuditEvent.occurred_at),
            )
            .where(
                AuditEvent.organization_id == org,
                AuditEvent.occurred_at >= start,
                AuditEvent.action.in_([action for action, _ in _SHOWN.values()]),
            )
            .group_by(AuditEvent.action)
        )
    }
    asked = mapped_controls(session, frameworks, _CONTROLS)
    out: list[Shown] = []
    for key, (action, control) in _SHOWN.items():
        count, months, last = found.get(action, (0, 0, None))
        if count or control in asked:
            on = local_day(last) if last else None
            out.append(Shown(key=key, count=count, months=months, last_on=on))
    # Read from the actions: their event also speaks of plain tasks, of what was dropped and of
    # what was opened again. None is no gap: there may have been nothing to correct.
    done = [local_day(on) for on in actions_done(session, org, start=start, end=datetime.now(UTC))]
    if done:
        months = len({(d.year, d.month) for d in done})
        out.append(
            Shown(key="corrective_actions", count=len(done), months=months, last_on=max(done))
        )
    return out


def _falling_due(session: Session, org: uuid.UUID, audit_id: uuid.UUID, until: date) -> int:
    """What is late or due by the day of the audit, without the audit's own date and steps."""
    dated = sum(
        i.due_on <= until and not (i.record and i.record[1] == audit_id) and i.kind != "audit_step"
        for i in all_dues(session, org)
    )
    return dated + sum(i.kind == "incident_clock" for i in routine_items(session, org))


@router.get("/{audit_id}/preparation")
def audit_preparation(
    audit_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> Preparation:
    org = member.organization_id
    rows = audit_rows(session, org)
    row = next((r for r in rows if r.audit.id == audit_id), None)
    if row is None:
        raise HTTPException(404, detail={"code": "compliance.audit_not_found"})
    if not row.external or not row.open:
        raise HTTPException(409, detail={"code": "compliance.audit_not_ahead"})
    since = since_of(rows, row)
    start = datetime.combine(cycle_start(since), datetime.min.time(), MADRID)
    before = previous_audit(rows, row)
    due = falls_due_step(row, _falling_due(session, org, audit_id, row.plan.planned_on))
    changed, first = _changes(session, org, row.plan.frameworks, start)
    return Preparation(
        today=local_today(),
        since=since,
        previous=PreviousAudit(
            id=before.audit.id,
            title=before.plan.title,
            kind=before.audit.kind,  # type: ignore[arg-type]  # the CHECK keeps it to AuditKind
            finished_on=before.report.finished_on,
        )
        if before and before.report
        else None,
        steps=[
            PreparationStep.model_validate(asdict(s))
            for s in [*audit_steps(session, org, rows, row), due]
        ],
        changed=changed,
        first_assessed=first,
        new=_new(session, org, start),
        shown=_shown(session, org, row.plan.frameworks, start),
    )
