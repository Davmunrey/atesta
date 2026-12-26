"""Who prepares an organization's compliance work: a name, a contact and a logo that its documents
and notices show beside the Grulla name (consultancy-brand spec, #645).

It is only a label: it grants no access. Neither its texts nor the logo reach a log (rule 2).
"""

import base64
import unicodedata
import uuid
from datetime import datetime
from typing import Annotated

from atesta_core.png import png_size
from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.identity.deps import Member, error, require_member, require_role
from atesta_api.modules.identity.models import OrganizationBrand, Role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/orgs/{org_id}/brand", tags=["identity"])

MAX_LOGO_BYTES = 100_000
MAX_LOGO_SIZE = (800, 400)


def _one_line(value: str) -> str:
    # A text copied from a web page often brings non-breaking spaces: they count as spaces.
    value = "".join(" " if unicodedata.category(c) == "Zs" else c for c in value).strip()
    if not value.isprintable():  # no line breaks or control characters: it goes into emails
        raise ValueError("must be one printable line")
    return value


type Name = Annotated[
    str,
    StringConstraints(max_length=80),
    AfterValidator(_one_line),
    StringConstraints(min_length=1),
]
type Contact = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=120), AfterValidator(_one_line)
]


class BrandIn(BaseModel):
    name: Name
    contact: Contact = ""
    # base64 of a PNG; the limit leaves room for the encoding, the real one is on the bytes
    logo: Annotated[str, StringConstraints(max_length=MAX_LOGO_BYTES * 2)] | None = None


class BrandOut(BaseModel):
    name: str
    contact: str
    logo: str | None  # base64 of a PNG
    set_at: datetime


def current_brand(session: Session, organization_id: uuid.UUID) -> OrganizationBrand | None:
    row = session.scalar(
        select(OrganizationBrand)
        .where(OrganizationBrand.organization_id == organization_id)
        .order_by(OrganizationBrand.set_at.desc(), OrganizationBrand.id.desc())
        .limit(1)
    )
    return row if row is not None and row.name is not None else None


def _logo(encoded: str | None) -> bytes | None:
    if encoded is None:
        return None
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError:  # not base64, or not even ASCII
        raise error(422, "identity.logo_invalid") from None
    size = png_size(data) if len(data) <= MAX_LOGO_BYTES else None
    if size is None or size[0] > MAX_LOGO_SIZE[0] or size[1] > MAX_LOGO_SIZE[1]:
        raise error(422, "identity.logo_invalid")
    return data


def _out(row: OrganizationBrand | None) -> BrandOut | None:
    if row is None or row.name is None:
        return None
    logo = None if row.logo is None else base64.b64encode(row.logo).decode()
    return BrandOut(name=row.name, contact=row.contact, logo=logo, set_at=row.set_at)


def _set(session: Session, member: Member, row: OrganizationBrand, action: str) -> None:
    session.add(row)
    session.flush()
    record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="organization",
        target_id=str(member.organization_id),
        actor_user_id=member.user_id,
    )


@router.get("")
def read_brand(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> BrandOut | None:
    return _out(current_brand(session, member.organization_id))


@router.put("")
def set_brand(
    body: BrandIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> BrandOut:
    logo = _logo(body.logo)
    row = current_brand(session, member.organization_id)
    if row is None or (row.name, row.contact, row.logo) != (body.name, body.contact, logo):
        row = OrganizationBrand(
            organization_id=member.organization_id,
            name=body.name,
            contact=body.contact,
            logo=logo,
            set_by=member.user_id,
        )
        _set(session, member, row, "organization.brand_set")
    out = _out(row)
    assert out is not None  # noqa: S101 - a row just set has a name
    return out


@router.delete("", status_code=204)
def remove_brand(
    member: Annotated[Member, Depends(require_role(Role.ADMIN))], session: DbSession
) -> None:
    if current_brand(session, member.organization_id) is not None:
        row = OrganizationBrand(
            organization_id=member.organization_id, contact="", set_by=member.user_id
        )
        _set(session, member, row, "organization.brand_removed")


def prepared_by(session: Session, organization_id: uuid.UUID) -> dict[str, str] | None:
    """The name and contact that a document carries outside Grulla; never the logo."""
    brand = current_brand(session, organization_id)
    return {"name": brand.name or "", "contact": brand.contact or ""} if brand else None
