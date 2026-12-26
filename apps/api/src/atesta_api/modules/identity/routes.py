"""Identity endpoints: profile and org creation (identity-auth spec)."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update

from atesta_api.modules.identity.access import end_date
from atesta_api.modules.identity.accounts import router as accounts_router
from atesta_api.modules.identity.activity import router as activity_router
from atesta_api.modules.identity.api_tokens import router as api_tokens_router
from atesta_api.modules.identity.brand import router as brand_router
from atesta_api.modules.identity.closure import erase_after
from atesta_api.modules.identity.closure import router as closure_router
from atesta_api.modules.identity.cognito import IdentityProvider
from atesta_api.modules.identity.company_only import router as company_only_router
from atesta_api.modules.identity.company_sign_in import SignInMethod, sign_in_method
from atesta_api.modules.identity.context import ContextReason, enter_org_context
from atesta_api.modules.identity.deps import (
    CurrentCaller,
    get_identity_provider,
    refresh_profile,
)
from atesta_api.modules.identity.invitations import accept_router
from atesta_api.modules.identity.invitations import router as invitations_router
from atesta_api.modules.identity.members import router as members_router
from atesta_api.modules.identity.models import Membership, Role, User
from atesta_api.modules.identity.org_profile import router as org_profile_router
from atesta_api.modules.identity.page_faults import router as page_faults_router
from atesta_api.modules.identity.trial import router as trial_router
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language
from atesta_api.platform.queue import defer
from atesta_api.platform.tenancy import Organization

router = APIRouter(prefix="/api/v1", tags=["identity"])
DAILY_NOTICE_TASK = "atesta:notify_daily"  # notifications.api.DAILY_TASK; a test keeps them equal
router.include_router(accounts_router)
router.include_router(members_router)
router.include_router(activity_router)
router.include_router(closure_router)
router.include_router(invitations_router)
router.include_router(accept_router)
router.include_router(api_tokens_router)
router.include_router(org_profile_router)
router.include_router(trial_router)
router.include_router(company_only_router)
router.include_router(brand_router)
router.include_router(page_faults_router)


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    role: Role
    access_expires_on: date | None = None
    closure_erase_after: datetime | None = None  # set while the organization is closing
    closure_origin: Literal["owner", "operator"] | None = None  # operator-portal spec
    organization_locale: Language = "en"  # of what employees, auditors and clients read
    paused_at: datetime | None = None  # by an owner: read-only until they end it
    suspended: bool = False
    company_sign_in_only: bool = False  # accounts with email and password cannot enter
    suspended_at: datetime | None = None
    suspension_reason: str | None = None  # owners only: the other roles read the generic text


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    email_verified: bool
    sign_in: SignInMethod  # how this account signs in (company-sign-in spec)
    display_name: str | None
    memberships: list[MembershipOut]


class NameIn(BaseModel):
    display_name: str = Field(max_length=100)

    @field_validator("display_name")
    @classmethod
    def one_line(cls, value: str) -> str:
        found = " ".join(value.split())
        if not all(c.isprintable() for c in found):
            raise ValueError("a name has no control characters")
        return found


class NameOut(BaseModel):
    display_name: str | None


class OrgIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class OrgOut(BaseModel):
    id: uuid.UUID
    name: str


@router.get("/me")
def me(
    caller: CurrentCaller,
    session: DbSession,
    provider: Annotated[IdentityProvider, Depends(get_identity_provider)],
) -> MeOut:
    if not caller.profile_refreshed:  # Cognito owns email; refresh the cache on every /me
        refresh_profile(session, provider, caller.sub, caller.access_token)
    user = session.execute(select(User).where(User.id == caller.user_id)).scalar_one()
    rows = session.execute(
        select(
            Membership.organization_id,
            Organization.name,
            Membership.role,
            Membership.access_expires_at,
            Organization.closure_requested_at,
            Organization.locale,
            Organization.closure_origin,
            Organization.suspended_at,
            Organization.suspension_reason,
            Organization.paused_at,
            Organization.company_sign_in_since,
        )
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == caller.user_id)
        .order_by(Organization.name)
    ).all()
    return MeOut(
        id=user.id,
        email=user.email,
        email_verified=user.email_verified,
        sign_in=sign_in_method(user.cognito_sub),
        display_name=user.display_name,
        memberships=[
            MembershipOut(
                organization_id=o,
                organization_name=n,
                role=Role(r),
                access_expires_on=end_date(x),
                closure_erase_after=erase_after(c),
                closure_origin=None
                if origin is None
                else "owner"
                if origin == "owner"
                else "operator",
                organization_locale="es" if loc == "es" else "en",
                paused_at=paused,
                suspended=since is not None,
                company_sign_in_only=company_only is not None,
                suspended_at=since,
                suspension_reason=reason if r == Role.OWNER else None,
            )
            for o, n, r, x, c, loc, origin, since, reason, paused, company_only in rows
        ],
    )


@router.patch("/me")
def set_name(body: NameIn, caller: CurrentCaller, session: DbSession) -> NameOut:
    """How the others read the person, in every organization. Empty: their email again."""
    name = body.display_name or None
    session.execute(update(User).where(User.id == caller.user_id).values(display_name=name))
    return NameOut(display_name=name)


@router.post("/orgs", status_code=201)
def create_org(body: OrgIn, caller: CurrentCaller, session: DbSession) -> OrgOut:
    org_id = uuid.uuid4()  # server-generated, never from the request
    enter_org_context(session, org_id, ContextReason.ORG_CREATION)
    session.add(Organization(id=org_id, name=body.name))
    session.flush()
    session.add(Membership(organization_id=org_id, user_id=caller.user_id, role=Role.OWNER))
    record(
        session,
        organization_id=org_id,
        action="org.created",
        target_type="organization",
        target_id=str(org_id),
        actor_user_id=caller.user_id,
    )
    # Start the organization's daily notice chain (notifications spec PR 3). By task name through
    # the shared kernel: identity does not import the notifications module.
    defer(
        session,
        DAILY_NOTICE_TASK,
        queue="notifications",
        queueing_lock=f"daily:{org_id}",
        organization_id=str(org_id),
    )
    return OrgOut(id=org_id, name=body.name)
