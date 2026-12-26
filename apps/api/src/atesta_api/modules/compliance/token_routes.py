"""What an API key may read and record (api-keys-v2 spec #341; mcp-server spec #333;
api-integrators spec #579).

Reads: the compliance state, incidents, periodic records and reports. Writes (routines:write):
incidents and their updates, training campaigns and access reviews; deciding or closing a review
stays with a person. The author of a write is the admin who owns the key, and its audit event
names the key.

Every route runs in the key's own organization, which identity resolved from the key (ADR-012
amendment 6); no route takes an organization. The answers reuse the functions behind the app's
routes, so a key reads what a member reads. The plan decides frameworks as it does in the app.
Free text in answers is customer content: the MCP server frames it as data (rule 5).
"""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import entitlements, has_framework
from atesta_api.modules.compliance.catalog_schema import ExpectedEvidenceItem, RequirementContext
from atesta_api.modules.compliance.catalog_shape import framework_shapes
from atesta_api.modules.compliance.detail_context import public_context
from atesta_api.modules.compliance.goals import not_followed_history
from atesta_api.modules.compliance.incidents import (
    IncidentIn,
    IncidentOut,
    SituationOut,
    UpdateIn,
    add_incident_update,
    incident_state,
    open_incidents,
    record_incident,
    situations,
)
from atesta_api.modules.compliance.maturity import MaturityReport, maturity_report
from atesta_api.modules.compliance.models import Mapping
from atesta_api.modules.compliance.policies import PolicyOut, policies
from atesta_api.modules.compliance.proposal_view import pending_proposals
from atesta_api.modules.compliance.proposals import framework_for_key
from atesta_api.modules.compliance.readiness import (
    FrameworkReadiness,
    awaiting_confirmation,
    framework_counts,
)
from atesta_api.modules.compliance.register import (
    ApplicabilityStatement,
    AssessmentOut,
    HistoryPoint,
    ProposalOut,
    _assessments,
    _assignments,
    _profile_levels,
    _proposal,
    _requirements,
    _scope,
    exported_statement,
    progress,
)
from atesta_api.modules.compliance.report import Report, management_report
from atesta_api.modules.compliance.routines import (
    AccessReviewIn,
    AccessReviewOut,
    AccessReviewSummary,
    DueItem,
    access_review,
    access_reviews,
    due_items,
    start_access_review,
)
from atesta_api.modules.compliance.scoring import FrameworkInfo, active_frameworks
from atesta_api.modules.compliance.training import (
    CampaignIn,
    CampaignOut,
    campaigns,
    start_campaign,
)
from atesta_api.modules.identity.api import (
    ApiCaller,
    QueryFreeRoute,
    annotate_scopes,
    require_scope,
    via,
)
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1", tags=["api-keys"], route_class=QueryFreeRoute)
ComplianceReader = Annotated[ApiCaller, Depends(require_scope("compliance:read"))]
IncidentReader = Annotated[ApiCaller, Depends(require_scope("incidents:read"))]
RoutineReader = Annotated[ApiCaller, Depends(require_scope("routines:read"))]
ReportReader = Annotated[ApiCaller, Depends(require_scope("reports:read"))]
RoutineWriter = Annotated[ApiCaller, Depends(require_scope("routines:write"))]

type GapState = Literal["not_assessed", "not_implemented", "partially_implemented"]


class MeasureOut(BaseModel):
    code: str
    title_es: str
    title_en: str | None
    proposal: ProposalOut
    assessment: AssessmentOut | None
    due_on: date | None
    pending_proposal_id: uuid.UUID | None  # an API key's proposal awaiting a person


class Citation(BaseModel):
    source: str
    section: str | None
    source_sha256: str | None
    license_notes: str  # whose text it is and on what terms it may be shown
    catalog_version: str | None
    framework_version: str
    framework_status: str  # `draft`: nobody qualified has reviewed its mappings to controls


class MeasureDetail(BaseModel):
    framework_key: str
    code: str
    title_es: str
    title_en: str | None
    official_text_es: str | None
    official_text_en: str | None
    # Grulla's own guide, where there is no official text in Spanish; never the publisher's words.
    guidance_es: str | None
    guidance_en: str | None
    applicability_es: str | None
    citation: Citation
    expected_evidence: list[ExpectedEvidenceItem]
    controls: list[str]
    assessment: AssessmentOut | None


class Gap(BaseModel):
    framework_key: str
    framework_name: str
    framework_status: str
    code: str
    title_es: str
    title_en: str | None
    state: GapState
    due_on: date | None


def _granted(session: Session, org: uuid.UUID) -> list[FrameworkInfo]:
    held = entitlements(session, org)
    return [
        f for f in active_frameworks(session) if has_framework(held.plan, f.key, addons=held.addons)
    ]


@router.get("/frameworks")
def list_frameworks(caller: ComplianceReader, session: DbSession) -> list[FrameworkReadiness]:
    org, today = caller.organization_id, local_today()
    return framework_counts(session, org, framework_shapes(session, _granted(session, org)), today)


@router.get("/frameworks/{framework_key}/measures")
def list_measures(
    framework_key: str, caller: ComplianceReader, session: DbSession
) -> list[MeasureOut]:
    org = caller.organization_id
    framework = framework_for_key(session, org, framework_key)
    scope = _scope(session, org, framework_key)
    profile = _profile_levels(framework, scope)
    assessed = _assessments(session, org, framework_key)
    assigned = _assignments(session, org, framework_key)
    pending = pending_proposals(session, org, framework_key)
    return [
        MeasureOut(
            code=r.code,
            title_es=r.title_es,
            title_en=r.title_en,
            proposal=_proposal(r, scope, profile),
            assessment=assessed.get(r.code),
            due_on=assigned[r.code].due_on if r.code in assigned else None,
            pending_proposal_id=pending[r.code].id if r.code in pending else None,
        )
        for r in _requirements(session, framework_key)
    ]


@router.get("/frameworks/{framework_key}/measures/{code}")
def read_measure(
    framework_key: str, code: str, caller: ComplianceReader, session: DbSession
) -> MeasureDetail:
    org = caller.organization_id
    framework = framework_for_key(session, org, framework_key)
    requirement = next((r for r in _requirements(session, framework_key) if r.code == code), None)
    if requirement is None:
        raise HTTPException(404, detail={"code": "compliance.requirement_not_found"})
    context = public_context(RequirementContext, requirement.attributes)
    controls = session.scalars(
        select(Mapping.control_key)
        .where(
            Mapping.framework_key == framework_key,
            Mapping.requirement_code == code,
            Mapping.retired_at.is_(None),
        )
        .order_by(Mapping.control_key)
    )
    return MeasureDetail(
        framework_key=framework_key,
        code=code,
        title_es=requirement.title_es,
        title_en=requirement.title_en,
        official_text_es=context.official_text_es if context else None,
        official_text_en=context.official_text_en if context else None,
        guidance_es=context.guidance_es if context else None,
        guidance_en=context.guidance_en if context else None,
        applicability_es=context.applicability_es if context else None,
        citation=Citation(
            source=requirement.source,
            section=context.section if context else None,
            source_sha256=context.source_sha256 if context else None,
            license_notes=framework.license_notes,
            catalog_version=framework.catalog_version,
            framework_version=framework.version,
            framework_status=framework.status,
        ),
        expected_evidence=context.expected_evidence.items
        if context and context.expected_evidence
        else [],
        controls=list(controls),
        assessment=_assessments(session, org, framework_key).get(code),
    )


@router.get("/gaps")
def list_gaps(caller: ComplianceReader, session: DbSession) -> list[Gap]:
    """Measures not assessed, not implemented or partially implemented, per granted framework.
    The ones the scope excludes are not gaps: they only wait for a person to confirm it."""
    org = caller.organization_id
    gaps: list[Gap] = []
    granted = _granted(session, org)
    waiting = awaiting_confirmation(session, org, granted)
    for framework in granted:
        assessed = _assessments(session, org, framework.key)
        assigned = _assignments(session, org, framework.key)
        for r in _requirements(session, framework.key):
            latest = assessed.get(r.code)
            if r.code in waiting.get(framework.key, ()):
                continue
            if latest is None:
                state: GapState = "not_assessed"
            elif latest.applicability == "not_applicable" or latest.implementation == "implemented":
                continue
            elif latest.implementation == "not_implemented":
                state = "not_implemented"
            else:
                state = "partially_implemented"
            gaps.append(
                Gap(
                    framework_key=framework.key,
                    framework_name=framework.name,
                    framework_status=framework.status,
                    code=r.code,
                    title_es=r.title_es,
                    title_en=r.title_en,
                    state=state,
                    due_on=assigned[r.code].due_on if r.code in assigned else None,
                )
            )
    return gaps


@router.get("/due")
def list_due(caller: ComplianceReader, session: DbSession) -> list[DueItem]:
    return due_items(session, caller.organization_id)


@router.get("/incidents")
def list_incidents(caller: IncidentReader, session: DbSession) -> list[IncidentOut]:
    return open_incidents(session, caller.organization_id)


@router.get("/incidents/situations")
def list_incident_situations(caller: IncidentReader, session: DbSession) -> list[SituationOut]:
    """Cases with deadlines of their own, for the updates of kind situation."""
    return situations(session, not_followed_history(session, caller.organization_id)(None))


@router.get("/incidents/{incident_id}")
def read_incident(
    incident_id: uuid.UUID, caller: IncidentReader, session: DbSession
) -> IncidentOut:
    return incident_state(session, caller.organization_id, incident_id)


@router.post("/incidents", status_code=201)
def create_incident(body: IncidentIn, caller: RoutineWriter, session: DbSession) -> IncidentOut:
    org, author = caller.organization_id, caller.created_by
    return record_incident(session, org, author, body, via(caller))


@router.post("/incidents/{incident_id}/updates", status_code=201)
def update_incident(
    incident_id: uuid.UUID, body: UpdateIn, caller: RoutineWriter, session: DbSession
) -> IncidentOut:
    org, author = caller.organization_id, caller.created_by
    return add_incident_update(session, org, author, incident_id, body, via(caller))


class CampaignForKey(CampaignOut):
    # v1 promises a link: a training with no material of its own links to its page in the app.
    material_url: str


class CreatedCampaignForKey(CampaignForKey):
    link: str  # shown once; the API keeps only the SHA-256 of the token


@router.post("/training-campaigns", status_code=201)
def create_campaign(
    body: CampaignIn, request: Request, caller: RoutineWriter, session: DbSession
) -> CreatedCampaignForKey:
    base = request.app.state.web_base_url
    made = start_campaign(
        session, caller.organization_id, caller.created_by, body, base, via(caller)
    )
    return CreatedCampaignForKey(**{**made.model_dump(), "material_url": body.material_url})


@router.post("/access-reviews", status_code=201)
def create_access_review(
    body: AccessReviewIn, caller: RoutineWriter, session: DbSession
) -> AccessReviewOut:
    org, author = caller.organization_id, caller.created_by
    return start_access_review(session, org, author, body, via(caller))


@router.get("/access-reviews")
def list_access_reviews(caller: RoutineReader, session: DbSession) -> list[AccessReviewSummary]:
    return access_reviews(session, caller.organization_id)


@router.get("/access-reviews/{review_id}")
def read_access_review(
    review_id: uuid.UUID, caller: RoutineReader, session: DbSession
) -> AccessReviewOut:
    """With its accounts and decisions, so a tool can act on what must be removed."""
    return access_review(session, caller.organization_id, review_id)


class PolicyForKey(PolicyOut):
    location_url: str  # v1 promises a link: a policy written in Grulla links to its page there


@router.get("/policies")
def list_policies(
    caller: RoutineReader, session: DbSession, request: Request
) -> list[PolicyForKey]:
    org = caller.organization_id
    page = f"{request.app.state.web_origin}/app/policy?org={org}&id="
    return [
        PolicyForKey(**{**p.model_dump(), "location_url": p.location_url or f"{page}{p.id}"})
        for p in policies(session, org)
    ]


@router.get("/training-campaigns")
def list_campaigns(
    caller: RoutineReader, session: DbSession, request: Request
) -> list[CampaignForKey]:
    """Counts only: who confirmed a training is not opened to keys."""
    org = caller.organization_id
    page = f"{request.app.state.web_origin}/app/training-campaign?org={org}&id="
    return [
        CampaignForKey(**{**c.model_dump(), "material_url": c.material_url or f"{page}{c.id}"})
        for c in campaigns(session, org)
    ]


@router.get("/reports/monthly/{month}")
def read_monthly_report(month: str, caller: ReportReader, session: DbSession) -> Report:
    """The report for management of one month, as YYYY-MM."""
    return management_report(session, caller.organization_id, caller.created_by, month, via(caller))


@router.get("/frameworks/{framework_key}/applicability")
def read_applicability(
    framework_key: str, caller: ReportReader, session: DbSession
) -> ApplicabilityStatement:
    org = caller.organization_id
    framework_for_key(session, org, framework_key)
    return exported_statement(session, org, caller.created_by, framework_key, via(caller))


@router.get("/frameworks/{framework_key}/maturity")
def read_maturity(framework_key: str, caller: ReportReader, session: DbSession) -> MaturityReport:
    framework_for_key(session, caller.organization_id, framework_key)
    return maturity_report(session, caller.organization_id, framework_key)


@router.get("/frameworks/{framework_key}/history")
def read_history(
    framework_key: str, caller: ReportReader, session: DbSession
) -> list[HistoryPoint]:
    """Assessed and implemented measures, day by day."""
    framework_for_key(session, caller.organization_id, framework_key)
    return progress(session, caller.organization_id, framework_key)


annotate_scopes(router)
