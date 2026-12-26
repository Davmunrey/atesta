"""The guides to upload evidence by hand and what was uploaded with each (manual-evidence-guides
spec, #766). The upload itself is the control's own, with the guide it follows (files.py)."""

import uuid
from datetime import date
from typing import Annotated

from atesta_core.by_hand import Document, Service
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from atesta_api.modules.compliance.api import control_titles
from atesta_api.modules.evidence.by_hand import renewals, services
from atesta_api.modules.evidence.files import file_uploads
from atesta_api.modules.evidence.models import EvidenceRenewal
from atesta_api.modules.evidence.schemas import FileUploads
from atesta_api.modules.identity.api import Member, require_member
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/evidence-by-hand", tags=["evidence"])


class LastUpload(BaseModel):
    evidence_id: uuid.UUID
    uploaded_on: date
    renew_on: date
    overdue: bool


class GuideDocument(BaseModel):
    id: str
    title: str
    control_key: str
    control_title: str
    every_months: int
    steps: list[str]
    documentation: str  # the vendor's own page
    needs: str | None  # the plan or the role it takes at the vendor
    last: LastUpload | None


class GuideService(BaseModel):
    key: str
    name: str
    category: str
    read_on: date  # when Grulla read the vendor's documentation
    documents: list[GuideDocument]


class ByHand(BaseModel):
    file_uploads: FileUploads
    services: list[GuideService]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


@router.get("")
def list_services(
    request: Request, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> ByHand:
    """Services Grulla does not connect to: what to upload from each, and what was uploaded."""
    today = local_today()
    last = {(r.service.key, r.document.id): r for r in renewals(session, member.organization_id)}
    found = sorted(services().values(), key=lambda s: s.name.casefold())
    titles = control_titles(session, {d.control for s in found for d in s.documents})

    def upload_of(service: Service, document: Document) -> LastUpload | None:
        done = last.get((service.key, document.id))
        if done is None:
            return None
        return LastUpload(
            evidence_id=done.evidence_id,
            uploaded_on=done.uploaded_on,
            renew_on=done.renew_on,
            overdue=done.renew_on < today,
        )

    return ByHand(
        file_uploads=file_uploads(request),
        services=[
            GuideService(
                key=s.key,
                name=s.name,
                category=s.category,
                read_on=s.read_on,
                documents=[
                    GuideDocument(
                        id=d.id,
                        title=d.title,
                        control_key=d.control,
                        control_title=titles[d.control][1] if d.control in titles else d.control,
                        every_months=d.every_months,
                        steps=list(d.steps),
                        documentation=d.documentation,
                        needs=d.needs,
                        last=upload_of(s, d),
                    )
                    for d in s.documents
                ],
            )
            for s in found
        ],
    )


@router.delete("/{service_key}/{document_id}", status_code=204)
def stop_renewing(
    service_key: str,
    document_id: str,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> None:
    """The organization no longer uploads it: nothing falls due. The evidence stays."""
    org = member.organization_id
    current = next(
        (
            r
            for r in renewals(session, org)
            if (r.service.key, r.document.id) == (service_key, document_id)
        ),
        None,
    )
    if current is None:
        raise _error(404, "evidence.renewal_not_found")
    session.add(
        EvidenceRenewal(
            organization_id=org,
            service=service_key,
            document=document_id,
            evidence_id=None,
            renew_on=None,
            recorded_by=member.user_id,
        )
    )
    record(
        session,
        organization_id=org,
        action="evidence.renewal_stopped",
        target_type="evidence",
        target_id=str(current.evidence_id),
        actor_user_id=member.user_id,
        metadata={"service": service_key, "document": document_id},
    )
