"""Recorded evidence for an API key with evidence:read (api-integrators spec, issue 579).

Statements and file metadata, as a member reads them. A file itself is downloaded by a person.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel

from atesta_api.modules.evidence.routes import evidence_page
from atesta_api.modules.evidence.schemas import EvidenceOut
from atesta_api.modules.identity.api import (
    ApiCaller,
    QueryFreeRoute,
    annotate_scopes,
    require_scope,
)
from atesta_api.platform.db import DbSession

PAGE = 50

token_router = APIRouter(prefix="/api/v1", tags=["api-keys"], route_class=QueryFreeRoute)


class EvidenceList(BaseModel):
    total: int
    page: int
    items: list[EvidenceOut]


@token_router.get("/controls/{control_key}/evidence/pages/{page}")
def read_evidence(
    control_key: str,
    page: Annotated[int, Path(ge=1, le=10_000)],
    caller: Annotated[ApiCaller, Depends(require_scope("evidence:read"))],
    session: DbSession,
) -> EvidenceList:
    """One page of a control's evidence, newest first; a page past the end is empty."""
    total, items = evidence_page(
        session, caller.organization_id, control_key, limit=PAGE, offset=(page - 1) * PAGE
    )
    return EvidenceList(total=total, page=page, items=items)


annotate_scopes(token_router)
