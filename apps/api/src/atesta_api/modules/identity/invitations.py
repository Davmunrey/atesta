"""Invitations (identity-auth spec): copy-once link, atomic claim, inviter re-check."""

import hashlib
import re
import secrets
import string
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Self

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atesta_api.modules.identity.access import check_end_date, end_of
from atesta_api.modules.identity.cognito import IdentityProvider
from atesta_api.modules.identity.company_sign_in import shut_out
from atesta_api.modules.identity.context import (
    ContextReason,
    enter_invitation_context,
    enter_org_context,
    enter_user_context,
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
from atesta_api.modules.identity.standing import is_stopped, is_suspended
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession, read_only_transaction
from atesta_api.platform.queue import defer
from atesta_api.platform.tenancy import Organization

TTL = timedelta(days=7)
EMAILS_A_DAY = 20  # for one organization: nobody uses Grulla to write to strangers (issue 716)
OFFERS = 20  # a person with more open invitations accepts some first
EMAIL_TASK = "atesta:email_invitation"  # notifications.api.INVITATION_TASK; a test keeps them equal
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


def bounded_route(
    max_bytes: int, *, missing: dict[str, str], too_large: dict[str, str]
) -> type[QueryFreeRoute]:
    """For a public link: also refuses a body with no declared length (411, `missing`) or a larger
    one (413, `too_large`) before reading it. The server never passes on more bytes than the length
    declared."""

    class BoundedRoute(QueryFreeRoute):
        def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
            handler = super().get_route_handler()

            async def bounded(request: Request) -> Response:
                declared = request.headers.get("content-length", "")
                if not declared.isdigit():
                    raise HTTPException(411, detail=missing)
                if int(declared) > max_bytes:
                    raise HTTPException(413, detail=too_large)
                return await handler(request)

            return bounded

    return BoundedRoute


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
    emailed_at: datetime | None = None  # when Grulla emailed it; None: not yet, or not by email


class CreatedInvitation(InvitationOut):
    by_email: bool  # false without mail, or past the day's limit: only the link is left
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
    today = select(func.count()).where(
        Invitation.organization_id == member.organization_id,
        Invitation.email_due,
        Invitation.created_at > datetime.now(UTC) - timedelta(days=1),
    )
    # The unsubscribe key is given to the service exactly when mail is on (notifications spec).
    mail_on = getattr(request.app.state, "notification_tokens", None) is not None
    by_email = mail_on and (session.scalar(today) or 0) < EMAILS_A_DAY
    invitation = Invitation(
        organization_id=member.organization_id,
        email=body.email,
        role=body.role,
        token_sha256=token_hash(token),
        invited_by=member.user_id,
        expires_at=datetime.now(UTC) + TTL,
        access_expires_on=body.access_expires_on,
        email_due=by_email,
    )
    session.add(invitation)
    session.flush()
    if by_email:
        org = str(member.organization_id)
        invited = str(invitation.id)
        defer(
            session, EMAIL_TASK, queue="notifications", organization_id=org, invitation_id=invited
        )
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
        by_email=by_email,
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
            emailed_at=i.emailed_at,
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


def _still_open(session: Session, found: ColumnElement[bool]) -> Invitation:
    """The invitation, whoever asks; read by the policy of the context the caller entered."""
    invitation = session.execute(select(Invitation).where(found)).scalar()
    if invitation is None:
        raise error(404, "identity.invitation_invalid")
    if (
        invitation.accepted_at
        or invitation.revoked_at
        or invitation.expires_at <= datetime.now(UTC)
    ):
        raise error(410, "identity.invitation_invalid")
    return invitation


def _sent_by(session: Session, invitation: Invitation, invited: User | None) -> User:
    """Who sent it, while they may still invite and the person, once signed in, may enter; the
    organization's context is entered."""
    org_id, role = invitation.organization_id, Role(invitation.role)
    enter_org_context(session, org_id, ContextReason.INVITATION)
    if is_suspended(session, org_id):  # the person sees the suspension notice (owner, 2026-11-24)
        raise error(403, "identity.organization_suspended")
    if is_stopped(session, org_id):  # paused by its owner: read-only, so nobody joins
        raise error(403, "identity.organization_paused")
    if invited is not None and shut_out(_company_only_since(session, org_id), invited.cognito_sub):
        raise error(403, "identity.company_sign_in_required")
    people = {invitation.invited_by} | ({invited.id} if invited else set())
    roles = dict(
        session.execute(
            select(Membership.user_id, Membership.role).where(
                Membership.organization_id == org_id, Membership.user_id.in_(people)
            )
        ).all()
    )
    if invited is not None and invited.id in roles:
        raise error(409, "identity.already_member")
    inviter = roles.get(invitation.invited_by)
    if inviter is None or RANK[Role(inviter)] < max(RANK[role], RANK[Role.ADMIN]):
        raise error(410, "identity.invitation_invalid")  # inviter removed or demoted
    return session.execute(select(User).where(User.id == invitation.invited_by)).scalar_one()


def _company_only_since(session: Session, org_id: uuid.UUID) -> datetime | None:
    return session.scalar(
        select(Organization.company_sign_in_since).where(Organization.id == org_id)
    )


def _mine(
    token: str | None,
    invitation_id: uuid.UUID | None,
    caller: CurrentCaller,
    session: DbSession,
    provider: IdentityProvider,
) -> tuple[Invitation, User]:
    """The invitation this person may accept now, and who sent it. Reading and accepting pass the
    same checks, whether the person came with the link or by their own email."""
    # Decide on Cognito's current email; a Microsoft or Google session has the one it began with.
    if not caller.profile_refreshed:
        refresh_profile(session, provider, caller.sub, caller.access_token)
    user = session.execute(select(User).where(User.id == caller.user_id)).scalar_one()
    if token is not None:
        digest = token_hash(token)
        enter_invitation_context(session, digest)
        invitation = _still_open(session, Invitation.token_sha256 == digest)
    else:  # policy invited_person: only what was sent to this person's verified email
        invitation = _still_open(session, Invitation.id == invitation_id)
    if not user.email_verified:
        raise error(403, "identity.email_unverified")
    if normalize_email(user.email) != normalize_email(invitation.email):
        raise error(403, "identity.email_mismatch")
    return invitation, _sent_by(session, invitation, user)


class Preview(BaseModel):
    organization_name: str
    invited_by: str  # the inviter's name, or their email when they have not set one
    role: Role
    access_expires_on: date | None


class Offer(Preview):
    id: uuid.UUID


class LinkPreview(Preview):
    sent_to: str  # masked: enough to know which account to sign in with
    company_sign_in_only: bool  # an account with email and password would be refused


def _preview(session: Session, invitation: Invitation, sender: User) -> Preview:
    organization = session.execute(
        select(Organization.name).where(Organization.id == invitation.organization_id)
    ).scalar_one()
    return Preview(
        organization_name=organization,
        invited_by=sender.display_name or sender.email,
        role=Role(invitation.role),
        access_expires_on=invitation.access_expires_on,
    )


def _masked(email: str) -> str:
    name, _, host = email.partition("@")
    return f"{name[0]}***@{host}"


@accept_router.post("/invitations/link")
def read_invitation_link(body: AcceptIn, session: DbSession) -> LinkPreview:
    """What a link offers, before signing in (issue 716, ADR-012 amendment 17). Whoever holds it
    was sent it; accepting still needs the invited email."""
    digest = token_hash(body.token)
    enter_invitation_context(session, digest)
    invitation = _still_open(session, Invitation.token_sha256 == digest)
    offer = _preview(session, invitation, _sent_by(session, invitation, None))
    since = _company_only_since(session, invitation.organization_id)
    return LinkPreview(
        **offer.model_dump(),
        sent_to=_masked(invitation.email),
        company_sign_in_only=since is not None,
    )


@accept_router.post("/invitations/preview")
def preview_invitation(
    body: AcceptIn,
    caller: CurrentCaller,
    session: DbSession,
    provider: Annotated[IdentityProvider, Depends(get_identity_provider)],
) -> Preview:
    """What the person is about to accept (issue 622). It changes nothing."""
    return _preview(session, *_mine(body.token, None, caller, session, provider))


@accept_router.get("/me/invitations")
def my_invitations(caller: CurrentCaller, session: DbSession) -> list[Offer]:
    """The open invitations sent to the person's verified email. Each is read in a transaction of
    its own, as the portfolio does (ADR-012 amendment 10); one that no longer holds is left out."""
    ids = session.scalars(
        select(Invitation.id)
        .where(
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > datetime.now(UTC),
        )
        .order_by(Invitation.created_at, Invitation.id)
        .limit(OFFERS)
    ).all()
    session.commit()  # one connection per request: each invitation below takes its own
    offers: list[Offer] = []
    for invitation_id in ids:
        with read_only_transaction() as own:
            enter_user_context(own, caller.sub, caller.user_id)
            me = own.get_one(User, caller.user_id)
            try:
                invitation = _still_open(own, Invitation.id == invitation_id)
                offer = _preview(own, invitation, _sent_by(own, invitation, me))
            except HTTPException:
                continue
            offers.append(Offer(id=invitation_id, **offer.model_dump()))
    return offers


def _join(session: Session, invitation: Invitation, user_id: uuid.UUID) -> Accepted:
    org_id, role = invitation.organization_id, Role(invitation.role)
    claimed = session.execute(
        update(Invitation)
        .where(
            Invitation.id == invitation.id,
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
                    user_id=user_id,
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
        actor_user_id=user_id,
        metadata={"role": role},
    )
    return Accepted(organization_id=org_id, role=role)


@accept_router.post("/invitations/accept")
def accept_invitation(
    body: AcceptIn,
    caller: CurrentCaller,
    session: DbSession,
    provider: Annotated[IdentityProvider, Depends(get_identity_provider)],
) -> Accepted:
    invitation, _ = _mine(body.token, None, caller, session, provider)
    return _join(session, invitation, caller.user_id)


@accept_router.post("/me/invitations/{invitation_id}/accept")
def accept_my_invitation(
    invitation_id: uuid.UUID,
    caller: CurrentCaller,
    session: DbSession,
    provider: Annotated[IdentityProvider, Depends(get_identity_provider)],
) -> Accepted:
    """Without the link: the invited email, verified, is what proves who it is for."""
    invitation, _ = _mine(None, invitation_id, caller, session, provider)
    return _join(session, invitation, caller.user_id)


@dataclass(frozen=True, slots=True)
class InvitationToEmail:
    to: str
    invited_by: str | None  # the name they chose: free text, never trusted as an address
    invited_by_email: str
    role: Role
    expires_at: datetime


def invitation_to_email(
    session: Session, organization_id: uuid.UUID, invitation_id: uuid.UUID
) -> InvitationToEmail | None:
    """In the organization's context (worker): what is still to be emailed, locked until sent."""
    invitation = session.scalar(
        select(Invitation)
        .where(
            Invitation.organization_id == organization_id,
            Invitation.id == invitation_id,
            Invitation.email_due,
            Invitation.emailed_at.is_(None),
        )
        .with_for_update()
    )
    if invitation is None:
        return None
    try:
        _still_open(session, Invitation.id == invitation_id)
        sender = _sent_by(session, invitation, None)
    except HTTPException:  # revoked, accepted or suspended since: nothing to announce
        return None
    return InvitationToEmail(
        to=invitation.email,
        invited_by=sender.display_name,
        invited_by_email=sender.email,
        role=Role(invitation.role),
        expires_at=invitation.expires_at,
    )


def invitation_emailed(
    session: Session, organization_id: uuid.UUID, invitation_id: uuid.UUID, at: datetime
) -> None:
    session.execute(
        update(Invitation)
        .where(Invitation.organization_id == organization_id, Invitation.id == invitation_id)
        .values(emailed_at=at)
    )
