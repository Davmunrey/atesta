"""Scan results for an API key with scans:read (api-integrators spec, issue 579).

Results only: starting or verifying a scan stays with a person (owner decision, 2026-11-23).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from atesta_api.modules.identity.api import (
    ApiCaller,
    QueryFreeRoute,
    annotate_scopes,
    require_scope,
)
from atesta_api.modules.scanning.routes import (
    FindingPage,
    ScanOut,
    ScanPage,
    find_scan,
    findings_page,
    scan_page,
)
from atesta_api.platform.db import DbSession

SCANS = 50
FINDINGS = 100

token_router = APIRouter(prefix="/api/v1/scans", tags=["api-keys"], route_class=QueryFreeRoute)
ScanReader = Annotated[ApiCaller, Depends(require_scope("scans:read"))]


@token_router.get("")
def latest_scans(caller: ScanReader, session: DbSession) -> ScanPage:
    """The latest 50 scans, newest first."""
    return scan_page(session, caller.organization_id, None, SCANS, 0)


@token_router.get("/{scan_id}")
def read_scan(scan_id: uuid.UUID, caller: ScanReader, session: DbSession) -> ScanOut:
    return ScanOut.model_validate(find_scan(session, caller.organization_id, scan_id))


@token_router.get("/{scan_id}/findings/pages/{page}")
def read_findings(
    scan_id: uuid.UUID,
    page: Annotated[int, Path(ge=1, le=10_000)],
    caller: ScanReader,
    session: DbSession,
) -> FindingPage:
    """One page of 100 findings of a scan; a page past the end is empty."""
    scan = find_scan(session, caller.organization_id, scan_id)
    return findings_page(session, scan, None, FINDINGS, (page - 1) * FINDINGS)


annotate_scopes(token_router)
