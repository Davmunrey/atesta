"""The trial: when it ends, and an owner's 7 more days (operator-portal spec, owner answer 1;
customer-experience spec, #720). The end is computed in `platform.tenancy.trial_end`; nobody but
the migration role writes the original date."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from atesta_core.dates import local_day
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import has_plan
from atesta_api.modules.identity.deps import Member, error, require_member, require_role
from atesta_api.modules.identity.models import Role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.tenancy import Organization, trial_end

router = APIRouter(prefix="/orgs/{org_id}")  # mounted under /v1 by routes.py

NEAR = 3  # days left by the calendar in Spain: from the morning of the email, the home agrees
EXTENSION_OPEN = timedelta(days=30)  # after the end; from then on, the team answers


@dataclass(frozen=True, slots=True)
class Trial:
    ends_at: datetime
    ended: bool
    near: bool  # 3 days or less are left, or it has ended
    extended: bool

    def extendable(self, now: datetime) -> bool:
        return not self.extended and self.near and now <= self.ends_at + EXTENSION_OPEN


def trial(session: Session, org_id: uuid.UUID, *, now: datetime) -> Trial | None:
    """In the organization's own context; None once the operator has set a plan."""
    if has_plan(session, org_id):
        return None
    row = session.execute(
        select(trial_end().label("ends_at"), Organization.trial_extended_at).where(
            Organization.id == org_id
        )
    ).one_or_none()
    if row is None:
        return None
    return Trial(
        ends_at=row.ends_at,
        ended=row.ends_at <= now,
        near=(local_day(row.ends_at) - local_day(now)).days <= NEAR,
        extended=row.trial_extended_at is not None,
    )


class TrialOut(BaseModel):
    ends_at: datetime | None  # null once the operator has set a plan
    ended: bool  # read-only: the date has passed with no plan (owner answer 1)
    near: bool  # 3 days or less are left, or it has ended
    extended: bool  # the 7 more days were already asked for
    extendable: bool  # an owner can ask for them now


def _out(found: Trial | None, now: datetime) -> TrialOut:
    if found is None:
        return TrialOut(ends_at=None, ended=False, near=False, extended=False, extendable=False)
    return TrialOut(
        ends_at=found.ends_at,
        ended=found.ended,
        near=found.near,
        extended=found.extended,
        extendable=found.extendable(now),
    )


@router.get("/trial")
def read_trial(member: Annotated[Member, Depends(require_member)], session: DbSession) -> TrialOut:
    now = datetime.now(UTC)
    return _out(trial(session, member.organization_id, now=now), now)


@router.post("/trial/extension")
def extend_trial(
    member: Annotated[Member, Depends(require_role(Role.OWNER))], session: DbSession
) -> TrialOut:
    """Seven more days, once, from 3 days before the end until 30 days after it."""
    now = datetime.now(UTC)
    organization = session.get(Organization, member.organization_id, with_for_update=True)
    before = trial(session, member.organization_id, now=now)
    if organization is None or before is None:
        raise error(409, "identity.trial_extension_closed")
    if before.extended:
        raise error(409, "identity.trial_already_extended")
    if not before.extendable(now):
        raise error(409, "identity.trial_extension_closed")
    organization.trial_extended_at = now
    session.flush()
    record(
        session,
        organization_id=member.organization_id,
        action="organization.trial_extended",
        target_type="organization",
        target_id=str(member.organization_id),
        actor_user_id=member.user_id,
    )
    return _out(trial(session, member.organization_id, now=now), now)
