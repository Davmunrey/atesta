"""Which records an organization needs or has used, for the console menu (console-navigation spec).

A record is needed when a framework the organization follows maps a requirement to its common
control. No rule names a framework (ADR-011). Records are append-only: one used stays used.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.goals import followed_frameworks
from atesta_api.modules.compliance.incidents import INCIDENT_CONTROL
from atesta_api.modules.compliance.models import (
    AccessReview,
    Incident,
    Mapping,
    Policy,
    Requirement,
    Supplier,
    TrainingCampaign,
)
from atesta_api.modules.compliance.routines import ACCESS_CONTROL, POLICY_CONTROL
from atesta_api.modules.compliance.suppliers import SUPPLIER_CONTROL
from atesta_api.modules.compliance.training import TRAINING_CONTROL
from atesta_api.modules.identity.api import Member, require_member
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

RecordKey = Literal["access_reviews", "policies", "training", "incidents", "suppliers"]


def _records(org: uuid.UUID) -> dict[RecordKey, tuple[str, Select[uuid.UUID]]]:
    """Each record: its common control, and its rows. A new record adds one line here."""
    return {
        "access_reviews": (
            ACCESS_CONTROL,
            select(AccessReview.id).where(AccessReview.organization_id == org),
        ),
        "policies": (POLICY_CONTROL, select(Policy.id).where(Policy.organization_id == org)),
        "training": (
            TRAINING_CONTROL,
            select(TrainingCampaign.id).where(TrainingCampaign.organization_id == org),
        ),
        "incidents": (
            INCIDENT_CONTROL,
            select(Incident.id).where(Incident.organization_id == org),
        ),
        "suppliers": (
            SUPPLIER_CONTROL,
            select(Supplier.id).where(Supplier.organization_id == org),
        ),
    }


class RecordUse(BaseModel):
    key: RecordKey
    needed: bool  # a followed framework maps a requirement to its common control
    used: bool  # it holds, or has held, at least one row


@router.get("/record-use")
def record_use(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[RecordUse]:
    org = member.organization_id
    records = _records(org)
    controls = _mapped_controls(session, org, [control for control, _ in records.values()])
    # One query: whether each record holds a row, not how many.
    used = session.execute(
        select(*(rows.exists().label(key) for key, (_, rows) in records.items()))
    ).one()
    return [
        RecordUse(key=key, needed=control in controls, used=used._mapping[key])
        for key, (control, _) in records.items()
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
