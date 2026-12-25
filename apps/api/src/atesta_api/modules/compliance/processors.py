"""What a supplier is in the processing of personal data (privacy-register spec, #608).

It extends the supplier register: the contract is one of the supplier's documents, and there is
no second list of processors. Which clauses are missing is a fact, never a verdict (ADR-005).
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.privacy_models import SupplierProcessing
from atesta_api.modules.compliance.privacy_rules import known, privacy_rules
from atesta_api.modules.compliance.suppliers import _in_force, _row, _rows
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/suppliers/{supplier_id}/processing", tags=["compliance"]
)

type SupplierRole = Literal["processor", "controller", "joint"]
type Subcontracting = Literal["specific", "general", "none"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class SupplierProcessingIn(BaseModel):
    role: SupplierRole
    document_id: uuid.UUID | None = None
    terms: list[str] = Field(default_factory=list, max_length=50)
    subcontracting: Subcontracting | None = None

    @model_validator(mode="after")
    def coherent(self) -> "SupplierProcessingIn":
        options = privacy_rules().processor_terms
        if not known(options, self.terms):
            raise ValueError("unknown clause")
        if self.role != "processor" and (self.terms or self.subcontracting):
            raise ValueError("only a processor has these clauses")
        self.terms = [r.key for r in options if r.key in self.terms]
        return self


class SupplierProcessingOut(BaseModel):
    role: SupplierRole
    document_id: uuid.UUID | None
    terms: list[str]
    subcontracting: Subcontracting | None
    recorded_at: datetime


class ProcessorState(BaseModel):
    """One supplier, as the record of processing shows it."""

    supplier_id: uuid.UUID
    name: str
    service: str
    ended_on: date | None
    role: SupplierRole | None  # None until a person records it
    covered: bool  # a contract in force today is recorded as the one that covers the processing
    missing_terms: list[str]  # keys of the contents not recorded, for a processor


def _current(session: Session, org: uuid.UUID) -> dict[uuid.UUID, SupplierProcessing]:
    rows = session.scalars(
        select(SupplierProcessing)
        .where(SupplierProcessing.organization_id == org)
        .ext(distinct_on(SupplierProcessing.supplier_id))
        .order_by(
            SupplierProcessing.supplier_id,
            SupplierProcessing.recorded_at.desc(),
            SupplierProcessing.id.desc(),
        )
    )
    return {r.supplier_id: r for r in rows}


def processor_states(
    session: Session, org: uuid.UUID, ids: set[uuid.UUID], *, with_personal_data: bool = False
) -> list[ProcessorState]:
    """These suppliers, and optionally every active one that handles personal data, by name."""
    if not ids and not with_personal_data:
        return []
    today = local_today()
    recorded = _current(session, org)
    terms = [r.key for r in privacy_rules().processor_terms]
    out: list[ProcessorState] = []
    for row in _rows(session, org):
        profile = row.profile
        wanted = with_personal_data and profile.personal_data and profile.ended_on is None
        if row.supplier.id not in ids and not wanted:
            continue
        now = recorded.get(row.supplier.id)
        document = next((d for d in row.documents if now and d.id == now.document_id), None)
        processor = now is not None and now.role == "processor"
        out.append(
            ProcessorState(
                supplier_id=row.supplier.id,
                name=profile.name,
                service=profile.service,
                ended_on=profile.ended_on,
                role=now.role if now else None,  # type: ignore[arg-type]  # checked by the table
                covered=document is not None and _in_force(document, today),
                missing_terms=[t for t in terms if now and t not in now.terms] if processor else [],
            )
        )
    return out


def _out(session: Session, org: uuid.UUID, supplier_id: uuid.UUID) -> SupplierProcessingOut | None:
    now = _current(session, org).get(supplier_id)
    return SupplierProcessingOut.model_validate(now, from_attributes=True) if now else None


@router.get("")
def read_supplier_processing(
    supplier_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> SupplierProcessingOut | None:
    _row(session, member.organization_id, supplier_id)  # 404 when it is not this organization's
    return _out(session, member.organization_id, supplier_id)


@router.put("")
def save_supplier_processing(
    supplier_id: uuid.UUID,
    body: SupplierProcessingIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> SupplierProcessingOut:
    org = member.organization_id
    row = _row(session, org, supplier_id)
    if body.document_id is not None:
        contract = next((d for d in row.documents if d.id == body.document_id), None)
        if contract is None or contract.kind != "contract":
            raise _error(404, "compliance.supplier_document_not_found")
        if contract.withdrawn_at is not None:
            raise _error(409, "compliance.supplier_document_withdrawn")
    values = body.model_dump()
    current = _out(session, org, supplier_id)
    if current is not None and current.model_dump(exclude={"recorded_at"}) == values:
        return current
    saved = SupplierProcessing(
        organization_id=org, supplier_id=supplier_id, recorded_by=member.user_id, **values
    )
    session.add(saved)
    session.flush()
    session.refresh(saved)
    record(
        session,
        organization_id=org,
        action="supplier.processing_saved",
        target_type="supplier",
        target_id=str(supplier_id),
        actor_user_id=member.user_id,
        metadata={"role": body.role, "terms": len(body.terms)},
    )
    return SupplierProcessingOut.model_validate(saved, from_attributes=True)
