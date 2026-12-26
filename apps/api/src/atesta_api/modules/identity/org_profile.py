"""The language of what leaves Atesta and the people notices go to (notifications spec PR 2),
its trial and the owners' read-only billing details (operator-portal spec).

Other modules read these through identity.api; only the owner changes the language.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import billing_profile
from atesta_api.modules.identity.brand import current_brand
from atesta_api.modules.identity.company_sign_in import shut_out
from atesta_api.modules.identity.deps import Member, error, require_role
from atesta_api.modules.identity.models import Membership, Role, User
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language
from atesta_api.platform.tenancy import Organization

router = APIRouter(prefix="/orgs/{org_id}", tags=["identity"])


class LocaleIn(BaseModel):
    locale: Language


class LocaleOut(BaseModel):
    locale: Language


@dataclass(frozen=True, slots=True)
class OrganizationProfile:
    name: str
    locale: Language
    prepared_with: str = ""  # who prepares its work, with their contact; empty for nobody


@dataclass(frozen=True, slots=True)
class Recipient:
    user_id: uuid.UUID
    email: str
    role: Role


@dataclass(frozen=True, slots=True)
class Author:
    """Someone who recorded something. Both are None once they are no longer in the organization:
    the policy on `users` shows co-members only (ADR-012)."""

    name: str | None  # the one they gave; None without one, and never their email
    role: Role | None  # today's


def authors(
    session: Session, organization_id: uuid.UUID, user_ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID, Author]:
    """Who each of these ids is, one entry for every id."""
    ids = {i for i in user_ids if i is not None}
    if not ids:
        return {}
    rows = session.execute(
        select(User.id, User.display_name, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == organization_id, User.id.in_(ids))
    )
    found = {i: Author(name or None, Role(role)) for i, name, role in rows}
    return {i: found.get(i, Author(None, None)) for i in ids}


def outgoing_language(session: Session, organization_id: uuid.UUID) -> Language:
    """What its employees, auditors and clients read, unless a document says otherwise."""
    locale = session.scalar(select(Organization.locale).where(Organization.id == organization_id))
    return "es" if locale == "es" else "en"


def organization_profile(session: Session, organization_id: uuid.UUID) -> OrganizationProfile:
    """Its name, the language of what it shows outside and who prepares its compliance, read in
    the organization's own context."""
    row = session.execute(
        select(Organization.name, Organization.locale).where(Organization.id == organization_id)
    ).one()
    brand = current_brand(session, organization_id)
    prepared = " · ".join(p for p in (brand.name, brand.contact) if p) if brand else ""
    return OrganizationProfile(
        name=row.name, locale="es" if row.locale == "es" else "en", prepared_with=prepared
    )


def organization_created_at(session: Session, organization_id: uuid.UUID) -> datetime:
    """When the organization joined Atesta, read in its own context."""
    return session.execute(
        select(Organization.created_at).where(Organization.id == organization_id)
    ).scalar_one()


def recipients(
    session: Session,
    organization_id: uuid.UUID,
    roles: frozenset[Role],
    *,
    even_shut_out: bool = False,
) -> list[Recipient]:
    """Members with these roles and their email, in a stable order. Who cannot enter for how they
    sign in is told nothing (company-sign-in spec), unless `even_shut_out` asks for them too."""
    rows = session.execute(
        select(
            User.id,
            User.email,
            User.cognito_sub,
            Membership.role,
            Organization.company_sign_in_since,
        )
        .join(Membership, Membership.user_id == User.id)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.organization_id == organization_id, Membership.role.in_(list(roles)))
        .order_by(User.email)
    ).all()
    return [
        Recipient(user_id=r.id, email=str(r.email), role=Role(r.role))
        for r in rows
        if even_shut_out or not shut_out(r.company_sign_in_since, r.cognito_sub)
    ]


@router.put("/locale")
def set_locale(
    body: LocaleIn,
    member: Annotated[Member, Depends(require_role(Role.OWNER))],
    session: DbSession,
) -> LocaleOut:
    organization = session.get(Organization, member.organization_id)
    if organization is None:
        raise error(404, "identity.not_found")
    if organization.locale != body.locale:
        organization.locale = body.locale
        session.flush()
        record(
            session,
            organization_id=organization.id,
            action="organization.locale_changed",
            target_type="organization",
            target_id=str(organization.id),
            actor_user_id=member.user_id,
            metadata={"locale": body.locale},
        )
    return LocaleOut(locale=body.locale)


class BillingProfileOut(BaseModel):
    legal_name: str | None
    tax_id: str | None
    address_line1: str | None
    address_line2: str | None
    postal_code: str | None
    city: str | None
    region: str | None
    country: str | None
    contact_email: str | None
    complete: bool
    updated_at: datetime


@router.get("/billing-profile")
def read_billing_profile(
    member: Annotated[Member, Depends(require_role(Role.OWNER))], session: DbSession
) -> BillingProfileOut:
    """Read-only: the operator records them (ADR-017); owners see them, even while suspended."""
    details = billing_profile(session, member.organization_id)
    if details is None:
        raise error(404, "billing.no_profile")
    return BillingProfileOut(**{n: getattr(details, n) for n in BillingProfileOut.model_fields})
