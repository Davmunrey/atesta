"""Invitations (identity-auth spec): copy-once link, atomic claim, inviter re-check."""

import hashlib
import re
import secrets
import string
import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Self

from fastapi import APIRouter, Depends, Request, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from atesta_api.modules.identity.access import check_end_date, end_of
from atesta_api.modules.identity.cognito import IdentityProvider
from atesta_api.modules.identity.context import (
    ContextReason,
    enter_invitation_context,
    enter_org_context,
)
from atesta_api.modules.identity.deps import (
    RANK,
    CurrentCaller,
    Member,
    error,
    get_identity_provider,
    refresh_profile,
    require_role,
)
from atesta_api.modules.identity.models import Invitation, Membership, Role, User
from atesta_api.modules.identity.standing import is_suspended
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.tenancy import Organization

TTL = timedelta(days=7)
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


class QueryFreeRoute(APIRoute):
    """400 identity.token_in_query on any query string, before body parsing, auth or userInfo:
    the token must never travel in a URL (identity-auth spec)."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def refuse_query(request: Request) -> Response:
            if request.url.query:
                raise error(400, "identity.token_in_query")
            return await handler(request)

        return refuse_query


router = APIRouter()  # mounted under /v1 by routes.py
accept_router = APIRouter(route_class=QueryFreeRoute)


def normalize_email(value: str) -> str:
    """Fold ASCII case only. Unicode casefold merges distinct mailboxes (ß -> ss, Kelvin -> k)."""
    return value.strip().translate(_ASCII_LOWER)


def _iso(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class InvitationIn(BaseModel):
    email: str = Field(max_length=320)
    role: Role
    access_expires_on: date | None = None

    @model_validator(mode="after")
    def auditor_end_date(self) -> Self:
        check_end_date(self.role, self.access_expires_on)
        return self

    @field_validator("email")
    @classmethod
    def normalize(cls, value: str) -> str:
        if not value.strip().isascii() or not _EMAIL.fullmatch(value.strip()):
            raise ValueError("invalid email")  # Cognito and SES carry ASCII addresses only
        return normalize_email(value)


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime
    access_expires_on: date | None = None


class CreatedInvitation(InvitationOut):
    accept_link: str  # shown once; the API keeps only the SHA-256 of the token


class Accepted(BaseModel):
    organization_id: uuid.UUID
    role: Role


class AcceptIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


@router.post("/orgs/{org_id}/invitations", status_code=201)
def create_invitation(
    body: InvitationIn,
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CreatedInvitation:
    if RANK[body.role] > RANK[member.role]:
        raise error(403, "identity.role_not_allowed")
    token = secrets.token_urlsafe(32)
    invitation = Invitation(
        organization_id=member.organization_id,
        email=body.email,
        role=body.role,
        token_sha256=token_hash(token),
        invited_by=member.user_id,
        expires_at=datetime.now(UTC) + TTL,
        access_expires_on=body.access_expires_on,
    )
    session.add(invitation)
    session.flush()
    record(
        session,
        organization_id=member.organization_id,
        action="invitation.created",
        target_type="invitation",
        target_id=str(invitation.id),
        actor_user_id=member.user_id,
        metadata={"role": body.role, "access_expires_on": _iso(body.access_expires_on)},
    )
    link = f"{request.app.state.web_base_url}/invite#token={token}"  # fragment: never logged
    return CreatedInvitation(
        id=invitation.id,
        email=body.email,
        role=body.role,
        expires_at=invitation.expires_at,
        access_expires_on=body.access_expires_on,
        accept_link=link,
    )


@router.get("/orgs/{org_id}/invitations")
def list_invitations(
    member: Annotated[Member, Depends(require_role(Role.ADMIN))], session: DbSession
) -> list[InvitationOut]:
    rows = session.execute(
        select(Invitation).where(
            Invitation.organization_id == member.organization_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > datetime.now(UTC),
        )
    ).scalars()
    return [
        InvitationOut(
            id=i.id,
            email=i.email,
            role=Role(i.role),
            expires_at=i.expires_at,
            access_expires_on=i.access_expires_on,
        )
        for i in rows
    ]


@router.delete("/orgs/{org_id}/invitations/{invitation_id}", status_code=204)
def revoke_invitation(
    invitation_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> Response:
    revoked = session.execute(
        update(Invitation)
        .where(
            Invitation.id == invitation_id,
            Invitation.organization_id == member.organization_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
        .returning(Invitation.id)
    ).scalar()
    if revoked is None:
        raise error(404, "identity.not_found")
    record(
        session,
        organization_id=member.organization_id,
        action="invitation.revoked",
        target_type="invitation",
        target_id=str(invitation_id),
        actor_user_id=member.user_id,
    )
    return Response(status_code=204)


def _open_invitation(
    token: str, caller: CurrentCaller, session: DbSession, provider: IdentityProvider
) -> tuple[Invitation, User]:
    """The invitation this person may accept now, and who sent it; the organization's context is
    entered. Reading and accepting pass the same checks, so a link tells nobody else anything."""
    # Decide on Cognito's current email; a Microsoft or Google session has the one it began with.
    if not caller.profile_refreshed:
        refresh_profile(session, provider, caller.sub, caller.access_token)
    user = session.execute(select(User).where(User.id == caller.user_id)).scalar_one()
    digest = token_hash(token)
    enter_invitation_context(session, digest)
    invitation = session.execute(
        select(Invitation).where(Invitation.token_sha256 == digest)
    ).scalar()
    if invitation is None:
        raise error(404, "identity.invitation_invalid")
    if (
        invitation.accepted_at
        or invitation.revoked_at
        or invitation.expires_at <= datetime.now(UTC)
    ):
        raise error(410, "identity.invitation_invalid")
    if not user.email_verified:
        raise error(403, "identity.email_unverified")
    if normalize_email(user.email) != normalize_email(invitation.email):
        raise error(403, "identity.email_mismatch")
    org_id, role = invitation.organization_id, Role(invitation.role)
    enter_org_context(session, org_id, ContextReason.INVITATION)
    if is_suspended(session, org_id):  # the person sees the suspension notice (owner, 2026-11-24)
        raise error(403, "identity.organization_suspended")
    roles = dict(
        session.execute(
            select(Membership.user_id, Membership.role).where(
                Membership.organization_id == org_id,
                Membership.user_id.in_([caller.user_id, invitation.invited_by]),
            )
        ).all()
    )
    if caller.user_id in roles:
        raise error(409, "identity.already_member")
    inviter = roles.get(invitation.invited_by)
    if inviter is None or RANK[Role(inviter)] < max(RANK[role], RANK[Role.ADMIN]):
        raise error(410, "identity.invitation_invalid")  # inviter removed or demoted
    sender = session.execute(select(User).where(User.id == invitation.invited_by)).scalar_one()
    return invitation, sender


class Preview(BaseModel):
    organization_name: str
    invited_by: str  # the inviter's name, or their email when they have not set one
    role: Role
    access_expires_on: date | None


@accept_router.post("/invitations/preview")
def preview_invitation(
    body: AcceptIn,
    caller: CurrentCaller,
    session: DbSession,
    provider: Annotated[IdentityProvider, Depends(get_identity_provider)],
) -> Preview:
    """What the person is about to accept (issue 622). It changes nothing."""
    invitation, sender = _open_invitation(body.token, caller, session, provider)
    organization = session.execute(
        select(Organization.name).where(Organization.id == invitation.organization_id)
    ).scalar_one()
    return Preview(
        organization_name=organization,
        invited_by=sender.display_name or sender.email,
        role=Role(invitation.role),
        access_expires_on=invitation.access_expires_on,
    )


@accept_router.post("/invitations/accept")
def accept_invitation(
    body: AcceptIn,
    caller: CurrentCaller,
    session: DbSession,
    provider: Annotated[IdentityProvider, Depends(get_identity_provider)],
) -> Accepted:
    invitation, _ = _open_invitation(body.token, caller, session, provider)
    org_id, role = invitation.organization_id, Role(invitation.role)
    digest = token_hash(body.token)
    claimed = session.execute(
        update(Invitation)
        .where(
            Invitation.token_sha256 == digest,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > datetime.now(UTC),
        )
        .values(accepted_at=datetime.now(UTC))
        .returning(Invitation.id)
    ).scalar()
    if claimed is None:
        raise error(410, "identity.invitation_invalid")
    try:
        with session.begin_nested():
            session.add(
                Membership(
                    organization_id=org_id,
                    user_id=caller.user_id,
                    role=role,
                    access_expires_at=end_of(invitation.access_expires_on),
                )
            )
    except IntegrityError:
        raise error(409, "identity.already_member") from None
    record(
        session,
        organization_id=org_id,
        action="invitation.accepted",
        target_type="invitation",
        target_id=str(claimed),
        actor_user_id=caller.user_id,
        metadata={"role": role},
    )
    return Accepted(organization_id=org_id, role=Role(role))
