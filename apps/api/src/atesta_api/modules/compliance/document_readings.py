"""What an uploaded certificate, contract or policy says (document-reading spec).

A reading proposes and records nothing: the person corrects it and sends it through the register's
own endpoint, with that register's rules. The document is read in a process of its own
(`platform/documents.py`), is not stored, and nothing of it reaches a log or the audit trail.
"""

import hashlib
import uuid
from typing import Annotated, Literal

from atesta_core.documents import Kind, company_key, same_company
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from atesta_api.modules.compliance.models import Control, SupplierVersion
from atesta_api.modules.compliance.policies import POLICY_CONTROL
from atesta_api.modules.compliance.suppliers import SUPPLIER_CONTROL, Term
from atesta_api.modules.identity.api import (
    ContextReason,
    Member,
    Role,
    can_contribute,
    enter_org_context,
    organization_profile,
    require_role,
    without_connection,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.documents import MAX_BYTES, Finding, read_document
from atesta_api.platform.limits import REFUSED, reads_up_to

router = APIRouter(prefix="/api/v1/orgs/{org_id}/document-readings", tags=["compliance"])

FORM_OVERHEAD_BYTES = 16 * 1024  # boundaries, part headers and the kind
KINDS: dict[str, Kind] = {
    "certificate": "certificate",
    "contract": "contract",
    "policy": "policy",
}
NOTHING = Finding(value=None, options=[])


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class ReadingFields(BaseModel):
    """What a kind of document does not have stays empty."""

    title: Finding = NOTHING
    party: Finding = NOTHING
    issuer: Finding = NOTHING
    scope: Finding = NOTHING
    starts_on: Finding = NOTHING
    expires_on: Finding = NOTHING
    version: Finding = NOTHING
    approver: Finding = NOTHING
    approved_on: Finding = NOTHING


class ReadingTerm(BaseModel):
    term: Term
    page: int | None
    quote: str


class ReadingSupplier(BaseModel):
    id: uuid.UUID
    name: str


class ReadingControl(BaseModel):
    """The common control where the register it belongs to leaves its evidence."""

    key: str
    title_es: str
    title_en: str


class DocumentReadingOut(BaseModel):
    kind: Literal["certificate", "contract", "policy"] | None
    fields: ReadingFields
    terms: list[ReadingTerm]
    supplier: ReadingSupplier | None  # already in the register, by its name
    party_suppliers: dict[str, ReadingSupplier]  # by the name the document gives
    ours: bool  # a certificate of the organization itself
    control: ReadingControl | None
    pages: int  # 0 for a Word file, which has no pages of its own
    pages_read: int
    truncated: bool  # the end of the document was not read
    sha256: str


def _known_suppliers(
    session: Session, org: uuid.UUID, party: Finding
) -> dict[str, ReadingSupplier]:
    """For each company that the document may mean, the one registered supplier with that name,
    whatever its legal form."""
    named = [party.value] if party.value else party.options
    current = session.execute(
        select(SupplierVersion.supplier_id, SupplierVersion.name, SupplierVersion.ended_on)
        .where(SupplierVersion.organization_id == org)
        .ext(distinct_on(SupplierVersion.supplier_id))
        .order_by(
            SupplierVersion.supplier_id,
            SupplierVersion.recorded_at.desc(),
            SupplierVersion.id.desc(),
        )
    )
    active = [(company_key(name), id_, name) for id_, name, ended_on in current if ended_on is None]
    out = {}
    for company in named:
        key = company_key(company.value)
        # The whole name first: "Nube Clara" says nothing when "Nube Clara Hosting" is there too.
        found = [s for s in active if s[0] == key] or [s for s in active if same_company(s[0], key)]
        if len(found) == 1:
            out[company.value] = ReadingSupplier(id=found[0][1], name=found[0][2])
    return out


def _control(session: Session, kind: Kind | None) -> ReadingControl | None:
    if kind is None:
        return None
    control = session.get(Control, POLICY_CONTROL if kind == "policy" else SUPPLIER_CONTROL)
    if control is None:
        return None
    return ReadingControl(key=control.key, title_es=control.title_es, title_en=control.title_en)


async def _upload(request: Request) -> tuple[str, bytes, Kind | None]:
    """File name, bytes and what the person says it is. The declared length comes first."""
    declared = request.headers.get("content-length", "")
    if not declared.isdigit():
        raise _error(411, "documents.length_required")
    if int(declared) > MAX_BYTES + FORM_OVERHEAD_BYTES:
        raise _error(413, "documents.too_large")
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise _error(422, "documents.missing")
    async with without_connection(request):
        try:
            form = await request.form(max_files=1, max_fields=1)
        except StarletteHTTPException as refused:
            if refused.status_code in REFUSED:
                raise
            raise _error(422, "documents.missing") from None
    try:
        upload, kind = form.get("file"), form.get("kind") or None
        if not isinstance(upload, UploadFile) or not (kind is None or kind in KINDS):
            raise _error(422, "documents.missing")
        data = await upload.read(MAX_BYTES + 1)
        return upload.filename or "", data, KINDS[kind] if isinstance(kind, str) else None
    finally:
        await form.close()


_BODY = {
    "required": True,
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": ["file"],
                "properties": {
                    "file": {"type": "string", "format": "binary"},
                    "kind": {"type": "string", "enum": sorted(KINDS)},
                },
            }
        }
    },
}


@router.post("", openapi_extra={"requestBody": _BODY})
@reads_up_to(MAX_BYTES + FORM_OVERHEAD_BYTES)
async def read(
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> DocumentReadingOut:
    """Propose what a certificate, a contract or a policy says. Records nothing in a register."""
    filename, data, kind = await _upload(request)
    return await run_in_threadpool(_read, session, member, filename, data, kind)


def _read(
    session: Session, member: Member, filename: str, data: bytes, kind: Kind | None
) -> DocumentReadingOut:
    org = member.organization_id
    us = organization_profile(session, org).name
    # Reading takes seconds and must not hold one of the few database connections meanwhile.
    session.commit()
    reading = read_document(filename, data, us=us, kind=kind)
    enter_org_context(session, org, ContextReason.MEMBERSHIP)
    if not can_contribute(session, org, member.user_id):  # the access may have ended meanwhile
        raise _error(403, "identity.forbidden")
    fields = ReadingFields.model_validate({k: v.model_dump() for k, v in reading.fields.items()})
    record(
        session,
        organization_id=org,
        action="document.read",
        target_type="organization",
        target_id=str(org),
        actor_user_id=member.user_id,
        metadata={"kind": reading.kind or "unknown", "size_bytes": len(data)},
    )
    known: dict[str, ReadingSupplier] = {}
    if reading.kind in ("certificate", "contract"):
        known = _known_suppliers(session, org, fields.party)
    return DocumentReadingOut(
        kind=reading.kind,
        fields=fields,
        terms=[ReadingTerm.model_validate(t.model_dump()) for t in reading.terms],
        supplier=known.get(fields.party.value.value) if fields.party.value else None,
        party_suppliers=known,
        ours=reading.ours,
        control=_control(session, reading.kind),
        pages=reading.pages,
        pages_read=reading.pages_read,
        truncated=reading.truncated,
        sha256=hashlib.sha256(data).hexdigest(),
    )
