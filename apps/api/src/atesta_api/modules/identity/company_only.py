"""An organization that lets in only who signed in with Microsoft or Google (company-sign-in spec,
issue 846). The membership checks in deps.py and api_tokens.py apply `shut_out`; the setting and
the rule that somebody can always enter are here.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.identity.company_sign_in import sign_in_method
from atesta_api.modules.identity.deps import Member, error, require_role
from atesta_api.modules.identity.members import lock_target
from atesta_api.modules.identity.models import Role, User
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.tenancy import Organization

router = APIRouter(prefix="/orgs/{org_id}")  # mounted under /v1 by routes.py


class CompanySignInOnly(BaseModel):
    company_sign_in_only: bool


@router.put("/company-sign-in")
def require_company_sign_in(
    body: CompanySignInOnly,
    member: Annotated[Member, Depends(require_role(Role.OWNER))],
    session: DbSession,
) -> CompanySignInOnly:
    """Whoever turns it on signed in with Microsoft or Google, so an owner can always enter."""
    org_id = member.organization_id
    role, _ = lock_target(session, org_id, member.user_id)
    if role != Role.OWNER:  # changed while this waited for the lock
        raise error(403, "identity.forbidden")
    if body.company_sign_in_only and _signs_in_by_email(session, member.user_id):
        raise error(409, "identity.company_sign_in_first")
    # Not FOR UPDATE: it would wait for whoever wrote an audit event, who may wait for these owners.
    lock = {"key_share": True}
    organization = session.get(Organization, org_id, with_for_update=lock, populate_existing=True)
    if organization is None:
        raise error(404, "identity.not_found")
    if (organization.company_sign_in_since is not None) != body.company_sign_in_only:
        now = datetime.now(UTC)
        organization.company_sign_in_since = now if body.company_sign_in_only else None
        session.flush()
        done = "required" if body.company_sign_in_only else "optional"
        record(
            session,
            organization_id=org_id,
            action=f"organization.company_sign_in_{done}",
            target_type="organization",
            target_id=str(org_id),
            actor_user_id=member.user_id,
        )
    return body


def _signs_in_by_email(session: Session, user_id: uuid.UUID) -> bool:
    subject = session.scalars(select(User.cognito_sub).where(User.id == user_id)).one()
    return sign_in_method(subject) == "email"
