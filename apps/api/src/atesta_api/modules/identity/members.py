"""Member endpoints (identity-auth spec): list, change role, remove."""

import uuid
from datetime import date
from typing import Annotated, Self

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, model_validator
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from atesta_api.modules.identity.access import check_end_date, end_date, end_of
from atesta_api.modules.identity.api_tokens import revoke_tokens_of
from atesta_api.modules.identity.company_sign_in import SignInMethod, shut_out, sign_in_method
from atesta_api.modules.identity.deps import (
    Member,
    error,
    require_member_to_remove,
    require_role,
)
from atesta_api.modules.identity.models import Membership, Role, User
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.tenancy import Organization

router = APIRouter(prefix="/orgs/{org_id}/members")  # mounted under /v1 by routes.py


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str | None
    sign_in: SignInMethod
    role: Role
    access_expires_on: date | None = None


class RoleIn(BaseModel):
    role: Role
    access_expires_on: date | None = None

    @model_validator(mode="after")
    def auditor_end_date(self) -> Self:
        check_end_date(self.role, self.access_expires_on)
        return self


def lock_target(
    session: Session, org_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[Role, set[uuid.UUID]]:
    """Lock the target row and every owner row in one statement, then decide. The owners are those
    who can enter: not the ones an organization that asks for Microsoft or Google shuts out.

    Every decision reads this locked state, so a concurrent promotion, demotion or removal of
    the target is seen. Rows lock in user_id order, so two requests cannot deadlock. The org
    row stays unlocked: every tenant FK points at it.
    """
    rows = session.execute(
        select(Membership.user_id, Membership.role)
        .where(
            Membership.organization_id == org_id,
            or_(Membership.user_id == user_id, Membership.role == Role.OWNER),
        )
        .order_by(Membership.user_id)
        .with_for_update()
    ).all()
    role = next((r for u, r in rows if u == user_id), None)
    if role is None:
        raise error(404, "identity.not_found")
    # Read once the rows are locked: whoever changes the setting holds them too.
    subjects = session.execute(
        select(User.id, User.cognito_sub, Organization.company_sign_in_since)
        .join(Organization, Organization.id == org_id)
        .where(User.id.in_([u for u, r in rows if r == Role.OWNER]))
    ).all()
    return Role(role), {u for u, subject, since in subjects if not shut_out(since, subject)}


@router.get("")
def list_members(
    member: Annotated[Member, Depends(require_role(Role.MEMBER))], session: DbSession
) -> list[MemberOut]:
    """Auditors do not see the people list (rbac spec)."""
    rows = session.execute(
        select(
            User.id,
            User.cognito_sub,
            User.email,
            User.display_name,
            Membership.role,
            Membership.access_expires_at,
        )
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == member.organization_id)
        .order_by(User.email)
    ).all()
    return [
        MemberOut(
            user_id=u,
            email=e,
            display_name=d,
            sign_in=sign_in_method(s),
            role=Role(r),
            access_expires_on=end_date(x),
        )
        for u, s, e, d, r, x in rows
    ]


@router.patch("/{user_id}")
def change_role(
    user_id: uuid.UUID,
    body: RoleIn,
    member: Annotated[Member, Depends(require_role(Role.OWNER))],
    session: DbSession,
) -> MemberOut:
    org_id = member.organization_id
    current, owners = lock_target(session, org_id, user_id)
    if current == Role.OWNER and body.role != Role.OWNER and owners <= {user_id}:
        raise error(409, "identity.last_owner")
    session.execute(
        update(Membership)
        .where(Membership.organization_id == org_id, Membership.user_id == user_id)
        .values(role=body.role, access_expires_at=end_of(body.access_expires_on))
    )
    record(
        session,
        organization_id=org_id,
        action="membership.role_changed",
        target_type="user",
        target_id=str(user_id),
        actor_user_id=member.user_id,
        metadata={
            "from_role": current,
            "to_role": body.role,
            "access_expires_on": None
            if body.access_expires_on is None
            else body.access_expires_on.isoformat(),
        },
    )
    subject, email, name = session.execute(
        select(User.cognito_sub, User.email, User.display_name).where(User.id == user_id)
    ).one()
    return MemberOut(
        user_id=user_id,
        email=email,
        display_name=name,
        sign_in=sign_in_method(subject),
        role=body.role,
        access_expires_on=body.access_expires_on,
    )


def detach_member(session: Session, member: Member, user_id: uuid.UUID) -> None:
    """End a membership: anyone their own, an administrator that of a member or an auditor, an
    owner anyone's. The last owner's never ends (compliance calls it through api.py)."""
    org_id = member.organization_id
    leaving = user_id == member.user_id
    if not leaving and member.role not in (Role.OWNER, Role.ADMIN):
        raise error(403, "identity.forbidden")
    target, owners = lock_target(session, org_id, user_id)
    if not leaving and target not in (Role.MEMBER, Role.AUDITOR) and member.role != Role.OWNER:
        raise error(403, "identity.forbidden")
    if target == Role.OWNER and owners <= {user_id}:
        raise error(409, "identity.last_owner")
    session.execute(
        delete(Membership).where(
            Membership.organization_id == org_id, Membership.user_id == user_id
        )
    )
    record(
        session,
        organization_id=org_id,
        action="membership.left" if leaving else "membership.removed",
        target_type="user",
        target_id=str(user_id),
        actor_user_id=member.user_id,
        metadata={"role": target},
    )
    revoke_tokens_of(session, member, user_id)


@router.delete("/{user_id}", status_code=204)
def remove_member(
    user_id: uuid.UUID,
    member: Annotated[Member, Depends(require_member_to_remove)],
    session: DbSession,
) -> Response:
    """Their open work is left without an owner; `/departure` hands it over first. An auditor
    may leave too: ending their own access is the one other thing they write (issue 715).
    Nothing keeps a person in: not an expired access, nor a suspended organization."""
    detach_member(session, member, user_id)
    return Response(status_code=204)
