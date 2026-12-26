"""Which records an organization needs or has used, for the console menu (console-navigation spec).

A record is needed when a framework the organization follows maps a requirement to its common
control. No rule names a framework (ADR-011). Records are append-only: one used stays used.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import ColumnElement, exists, or_, select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.ai_system_models import AiSystem
from atesta_api.modules.compliance.ai_systems import AI_CONTROL
from atesta_api.modules.compliance.assets import ASSET_CONTROL
from atesta_api.modules.compliance.audits import AUDIT_CONTROL
from atesta_api.modules.compliance.continuity import CONTINUITY_CONTROL
from atesta_api.modules.compliance.goals import followed_frameworks
from atesta_api.modules.compliance.incidents import INCIDENT_CONTROL
from atesta_api.modules.compliance.models import (
    AccessReview,
    Asset,
    Committee,
    ContinuityService,
    Incident,
    InternalAudit,
    Mapping,
    Meeting,
    Objective,
    Policy,
    Requirement,
    Risk,
    RiskAnalysis,
    Supplier,
    TrainingCampaign,
)
from atesta_api.modules.compliance.objectives import GOVERNANCE_CONTROL
from atesta_api.modules.compliance.policies import POLICY_CONTROL
from atesta_api.modules.compliance.privacy import PRIVACY_CONTROL
from atesta_api.modules.compliance.privacy_models import (
    PrivacyProfile,
    PrivacyRequest,
    ProcessingActivity,
)
from atesta_api.modules.compliance.risk import RISK_CONTROL
from atesta_api.modules.compliance.routines import ACCESS_CONTROL
from atesta_api.modules.compliance.suppliers import SUPPLIER_CONTROL
from atesta_api.modules.compliance.training import TRAINING_CONTROL
from atesta_api.modules.identity.api import Member, require_member
from atesta_api.platform.db import DbSession, TenantMixin

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

RecordKey = Literal[
    "access_reviews",
    "ai_systems",
    "assets",
    "audits",
    "continuity",
    "governance",
    "incidents",
    "policies",
    "privacy",
    "risks",
    "suppliers",
    "training",
]
Row = type[TenantMixin]

# Each record: its common control, and the tables whose rows start one. A new record adds one line.
RECORDS: dict[RecordKey, tuple[str, tuple[Row, ...]]] = {
    "access_reviews": (ACCESS_CONTROL, (AccessReview,)),
    "ai_systems": (AI_CONTROL, (AiSystem,)),
    "assets": (ASSET_CONTROL, (Asset,)),
    "audits": (AUDIT_CONTROL, (InternalAudit,)),
    "continuity": (CONTINUITY_CONTROL, (ContinuityService,)),
    "governance": (GOVERNANCE_CONTROL, (Objective, Committee, Meeting)),
    "incidents": (INCIDENT_CONTROL, (Incident,)),
    "policies": (POLICY_CONTROL, (Policy,)),
    "privacy": (PRIVACY_CONTROL, (PrivacyProfile, ProcessingActivity, PrivacyRequest)),
    "risks": (RISK_CONTROL, (Risk, RiskAnalysis)),
    "suppliers": (SUPPLIER_CONTROL, (Supplier,)),
    "training": (TRAINING_CONTROL, (TrainingCampaign,)),
}


def _holds(org: uuid.UUID, rows: tuple[Row, ...]) -> ColumnElement[bool]:
    return or_(*(exists().where(row.organization_id == org) for row in rows))


def any_record(session: Session, org: uuid.UUID) -> bool:
    """Whether any record holds, or has held, a row."""
    return bool(session.scalar(select(or_(*(_holds(org, rows) for _, rows in RECORDS.values())))))


class RecordUse(BaseModel):
    key: RecordKey
    needed: bool  # a followed framework maps a requirement to its common control
    used: bool  # it holds, or has held, at least one row


@router.get("/record-use")
def record_use(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[RecordUse]:
    org = member.organization_id
    controls = _mapped_controls(session, org, [control for control, _ in RECORDS.values()])
    # One query: whether each record holds a row, not how many.
    used = session.execute(
        select(*(_holds(org, rows).label(key) for key, (_, rows) in RECORDS.items()))
    ).one()
    return [
        RecordUse(key=key, needed=control in controls, used=used._mapping[key])
        for key, (control, _) in RECORDS.items()
    ]


def _mapped_controls(session: Session, org: uuid.UUID, controls: list[str]) -> set[str]:
    # A mapping still unsigned counts too: the menu must not hide what a framework may ask for.
    return set(
        session.scalars(
            select(Mapping.control_key)
            .join(
                Requirement,
                (Requirement.framework_key == Mapping.framework_key)
                & (Requirement.code == Mapping.requirement_code),
            )
            .where(
                Mapping.framework_key.in_([f.key for f in followed_frameworks(session, org)]),
                Mapping.control_key.in_(controls),
                Mapping.retired_at.is_(None),
                Requirement.retired_at.is_(None),
            )
            .distinct()
        )
    )
