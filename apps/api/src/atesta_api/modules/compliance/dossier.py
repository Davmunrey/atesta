"""The auditor dossier (auditor-dossier spec): one framework's pieces, gathered for the auditor,
with a summary for management. Counts and dates only, never a score (ADR-005, claims-honesty).
"""

import uuid
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from enum import IntEnum
from types import MappingProxyType
from typing import Annotated

from atesta_core.dates import MADRID, add_months, local_day
from atesta_core.readings import Readings
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import Feature, require_feature
from atesta_api.modules.compliance.audit_samples import DossierSample, dossier_samples
from atesta_api.modules.compliance.audits import InternalAuditSummary, list_internal_audits
from atesta_api.modules.compliance.catalog_schema import ExpectedEvidence
from atesta_api.modules.compliance.catalog_shape import framework_shapes
from atesta_api.modules.compliance.continuity import ContinuitySummary, list_continuity
from atesta_api.modules.compliance.corrective import CorrectiveActionOut, Parent, corrective_actions
from atesta_api.modules.compliance.detail import framework_detail
from atesta_api.modules.compliance.detail_schema import Observation, RequirementDetail
from atesta_api.modules.compliance.incidents import (
    IncidentSummary,
    list_incidents,
    open_incidents,
)
from atesta_api.modules.compliance.measure_records import MeasureRecords
from atesta_api.modules.compliance.meetings import MeetingSummary, meetings
from atesta_api.modules.compliance.objectives import ObjectiveSummary, objectives
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.policies import PolicyOut, list_policies
from atesta_api.modules.compliance.privacy import ActivityOut, read_processing_register
from atesta_api.modules.compliance.privacy_requests import (
    PrivacyRequestSummary,
    privacy_request_summaries,
)
from atesta_api.modules.compliance.readiness import FrameworkReadiness, framework_counts
from atesta_api.modules.compliance.register import (
    NOT_A_CERTIFICATION,
    ApplicabilityRow,
    AssessmentReviewOut,
    GroupTitle,
    _assessments,
    _framework,
    _groups,
    _review,
    applicability_statement,
    evidenced_codes,
)
from atesta_api.modules.compliance.reviews import ReviewOut
from atesta_api.modules.compliance.risk import AnalysisSummary, analyses
from atesta_api.modules.compliance.risk_register import RiskSummary, risks
from atesta_api.modules.compliance.routines import (
    AccessReviewSummary,
    list_access_reviews,
    routines_due,
)
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.compliance.suppliers import SupplierSummary, list_suppliers
from atesta_api.modules.compliance.training import CampaignOut, list_campaigns
from atesta_api.modules.evidence.api import (
    EvidenceView,
    ScanStatus,
    evidence_by_control,
    pieces_by_control,
    pieces_by_id,
)
from atesta_api.modules.identity.api import Author, Member, Role, authors, require_member
from atesta_api.modules.scanning.api import control_readings
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)

RECENT = timedelta(days=365)
STRETCHES = 10  # the newest ones listed for each control; the rest are counted


class DossierMonths(IntEnum):
    """The period that the dossier covers, up to the moment it is generated."""

    QUARTER = 3
    HALF = 6
    YEAR = 12


class RoutineState(BaseModel):
    policies_due: int
    policies_unapproved: int
    access_reviews_overdue: int
    access_removals_pending: int = 0  # accounts to remove, with no record of what became of them
    access_removals_contradicted: int = 0  # recorded as removed, and a later reading lists them
    trainings_unclosed: int
    risk_reviews_due: int
    register_risks_due: int
    register_risks_unevaluated: int
    incident_clocks_overdue: int
    suppliers_due: int
    suppliers_unreviewed: int
    supplier_documents_due: int
    audits_due: int
    audit_findings_without_action: int
    continuity_unapproved: int
    continuity_reviews_due: int
    continuity_untested: int
    continuity_tests_due: int
    privacy_requests_overdue: int
    privacy_register_due: int
    impact_assessments_undecided: int
    breaches_undocumented: int
    supplier_assessments_pending: int  # unanswered past the date, or not evaluated
    supplier_followups_due: int


class ReviewOverlap(BaseModel):
    assessed: int
    by_reviewer: int


class DossierSummary(BaseModel):
    counts: FrameworkReadiness | None  # None when the framework has no requirements
    review: AssessmentReviewOut | None
    # The measures assessed, and how many of them by whoever recorded the review.
    review_overlap: ReviewOverlap | None = None
    corrective_actions: list[CorrectiveActionOut]
    routines: RoutineState


class RecordedBy(BaseModel):
    """Whoever recorded something, for a reader who does not see the list of members. Both are
    None once they have left the organization."""

    name: str | None  # None without one, and never their email
    role: Role | None  # today's


class EvidenceItem(BaseModel):
    """A written statement, or an uploaded document with its file name and hash."""

    title: str
    statement: str | None
    reference_url: str | None
    collected_at: datetime
    source_type: str
    file_name: str | None
    sha256: str | None
    scan_status: ScanStatus | None
    recorded_by: RecordedBy | None = None  # None: a tool sent it


class FailingStretch(BaseModel):
    since: datetime  # the first reading that failed
    until: datetime | None  # the first that did not; None: the last one still failed


class ControlReadings(BaseModel):
    """What the scans of the period said of an automated control. No verdict on the period."""

    readings: int
    failed: int
    empty: int  # there was nothing to check
    to_judge: int  # its checks left it to a person
    first_at: datetime
    last_at: datetime
    gap_from: datetime  # the longest time without a reading, between two or since the last one
    gap_until: datetime
    stretches: int
    failures: list[FailingStretch]  # the newest ones, oldest first


class DossierPeriod(BaseModel):
    months: DossierMonths
    since: date
    controls: int  # the automated ones of the measures below
    read: int  # at least once
    failed: int  # at some point


class DossierControl(BaseModel):
    key: str
    title_es: str
    title_en: str
    manual: bool
    observed_status: Observation | None
    observed_at: datetime | None = None  # the oldest scan behind that status
    readings: ControlReadings | None = None  # None: not read in the period, or not automated
    review: ReviewOut | None
    reviewed_by: RecordedBy | None = None
    evidence: list[EvidenceItem]  # the newest ones
    evidence_total: int


class DossierRequirement(BaseModel):
    code: str
    title_es: str | None
    title_en: str | None
    source: str | None
    decision: str
    implementation: str | None
    justification: str
    assessed_by: RecordedBy | None = None  # with its date, whoever declared the measure
    assessed_at: datetime | None = None
    controls: list[DossierControl]
    has_evidence: bool  # on one of its controls, or cited by the assessment
    # Implemented, and one person assessed it, reviewed its controls and wrote all its evidence.
    one_person: bool = False
    # Implemented, and its newest evidence was over a year old that day (the rehearsal's own mark).
    old_evidence: bool = False
    expected_evidence: ExpectedEvidence | None  # the pack's candidate checklist, cited


class DossierRoutines(BaseModel):
    policies: list[PolicyOut]
    access_reviews: list[AccessReviewSummary]
    trainings: list[CampaignOut]
    incidents: list[IncidentSummary]
    processing_activities: list[ActivityOut]  # current ones, by name
    privacy_requests: list[PrivacyRequestSummary]  # answered lately
    suppliers: list[SupplierSummary]  # current ones; an ended supplier stays in the register
    objectives: list[ObjectiveSummary]  # open ones
    meetings: list[MeetingSummary]  # approved in the last year
    audits: list[
        InternalAuditSummary
    ]  # covering this framework or naming none: planned, concluded lately or still unanswered
    continuity: list[ContinuitySummary]  # services that have not ended
    risk_analyses: list[AnalysisSummary]  # accepted and not replaced by a later one
    risks: list[RiskSummary]  # the open ones of the register


class Dossier(BaseModel):
    framework_key: str
    framework_name: str
    framework_version: str
    framework_status: str  # a `draft` is not validated, and the document says so
    catalog_version: str | None
    generated_at: datetime
    period: DossierPeriod | None = None  # a copy issued before has none
    statement: str = NOT_A_CERTIFICATION
    signer: dict[str, str | None]
    summary: DossierSummary
    applicability: list[ApplicabilityRow]
    groups_es: list[GroupTitle]  # the official headings, for the index
    requirements: list[DossierRequirement]
    routines: DossierRoutines
    samples: list[
        DossierSample
    ] = []  # what an external auditor asked for and concluded (issue 825)


def _named(people: Mapping[uuid.UUID, Author], user_id: uuid.UUID | None) -> RecordedBy | None:
    found = people.get(user_id) if user_id else None
    return RecordedBy(name=found.name, role=found.role) if found else None


def _item(e: EvidenceView, people: Mapping[uuid.UUID, Author]) -> EvidenceItem:
    return EvidenceItem(
        title=e.title,
        statement=e.statement,
        reference_url=e.reference_url,
        collected_at=e.collected_at,
        source_type=e.source_type,
        file_name=e.file_name,
        sha256=e.sha256,
        scan_status=e.scan_status,
        recorded_by=_named(people, e.author),
    )


def _readings(found: Readings | None) -> ControlReadings | None:
    if found is None:
        return None
    return ControlReadings(
        readings=found.readings,
        failed=found.failed,
        empty=found.empty,
        to_judge=found.to_judge,
        first_at=found.first_at,
        last_at=found.last_at,
        gap_from=found.gap_from,
        gap_until=found.gap_until,
        stretches=len(found.failures),
        failures=[
            FailingStretch(since=s.since, until=s.until) for s in found.failures[-STRETCHES:]
        ],
    )


def dossier_requirements(
    session: Session,
    organization_id: uuid.UUID,
    framework_key: str,
    requirements: Sequence[RequirementDetail],
    statement: Sequence[ApplicabilityRow],
    readings: Mapping[str, Readings] = MappingProxyType({}),
) -> list[DossierRequirement]:
    """Each measure as the dossier shows it. An audit rehearsal reads its sample here too (#744),
    without the readings of a period."""
    keys = {c.key for r in requirements for c in r.controls}
    evidence = evidence_by_control(session, organization_id, keys)
    rows = {row.code: row for row in statement}
    today = local_today()
    declared = _assessments(session, organization_id, framework_key)
    evidenced = evidenced_codes(session, organization_id, framework_key, declared)
    records = MeasureRecords(
        assessments=declared,
        planned=set(),
        measures={r.code: r for r in requirements},
        by_control=pieces_by_control(session, organization_id, keys),
        cited=pieces_by_id(
            session,
            organization_id,
            {
                i
                for r in requirements
                if r.code in declared
                for i in declared[r.code].evidence_statement_ids
            },
        ),
    )
    people = authors(
        session,
        organization_id,
        [
            *(e.author for found in evidence.values() for e in found.items),
            *(c.review.reviewed_by for r in requirements for c in r.controls if c.review),
            *(declared[r.code].recorded_by for r in requirements if r.code in declared),
        ],
    )
    return [
        DossierRequirement(
            code=r.code,
            title_es=r.title_es,
            title_en=r.title_en,
            source=r.source,
            decision=rows[r.code].decision if r.code in rows else "undecided",
            implementation=rows[r.code].implementation if r.code in rows else None,
            justification=rows[r.code].justification if r.code in rows else "",
            assessed_by=_named(people, assessment.recorded_by) if assessment else None,
            assessed_at=assessment.recorded_at if assessment else None,
            controls=[
                DossierControl(
                    key=c.key,
                    title_es=c.title_es,
                    title_en=c.title_en,
                    manual=c.manual,
                    observed_status=c.observed_status,
                    observed_at=c.observed_at,
                    readings=_readings(readings.get(c.key)),
                    review=c.review,
                    reviewed_by=_named(people, c.review.reviewed_by) if c.review else None,
                    evidence=[_item(e, people) for e in found.items] if found else [],
                    evidence_total=found.total if found else 0,
                )
                for c in r.controls
                for found in (evidence.get(c.key),)
            ],
            has_evidence=r.code in evidenced,
            one_person=records.one_person(r.code),
            old_evidence=records.old_evidence(r.code, today),
            expected_evidence=r.guidance.expected_evidence if r.guidance else None,
        )
        for r in requirements
        for assessment in (declared.get(r.code),)
    ]


@router.get("/dossier")
def dossier(
    framework_key: str,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
    months: Annotated[DossierMonths, Query()] = DossierMonths.YEAR,
) -> Dossier:
    found = build_dossier(framework_key, member, session, months)
    record(
        session,
        organization_id=member.organization_id,
        action="framework.dossier_viewed",
        target_type="framework",
        target_id=framework_key,
        actor_user_id=member.user_id,
    )
    return found


def _overlap(
    session: Session,
    org: uuid.UUID,
    framework_key: str,
    codes: Collection[str],
    review: AssessmentReviewOut | None,
) -> ReviewOverlap | None:
    """Over the measures that the counts are about: not the ones retired from the catalog."""
    if review is None:
        return None
    assessments = _assessments(session, org, framework_key)
    by = [a.recorded_by for code, a in assessments.items() if code in codes]
    return ReviewOverlap(assessed=len(by), by_reviewer=by.count(review.recorded_by))


def build_dossier(
    framework_key: str, member: Member, session: Session, months: DossierMonths = DossierMonths.YEAR
) -> Dossier:
    """Also read by a verifiable copy (dossier_copies.py): what the page shows is chosen there."""
    org = member.organization_id
    require_feature(session, org, Feature.EVIDENCE_EXPORT)
    detail = framework_detail(framework_key, member, session)  # 404 for an unknown framework
    statement = applicability_statement(session, org, framework_key)
    today = local_today()
    shapes = framework_shapes(
        session, [f for f in active_frameworks(session) if f.key == framework_key]
    )
    counts = next(iter(framework_counts(session, org, shapes, today)), None)
    due_items = routines_due(member, session)
    # Internal audits of this framework, or of none in particular (external-audits spec): the
    # counts and the list speak of the same.
    audits = [
        a
        for a in list_internal_audits(member, session)
        if a.kind == "internal" and (not a.frameworks or framework_key in a.frameworks)
    ]
    covering = {a.id for a in audits}
    due = Counter(
        item.kind
        for item in due_items
        if item.kind not in ("internal_audit", "audit_finding") or item.id in covering
    )
    clocks_overdue = sum(
        i.overdue for i in open_incidents(session, org, framework_key=framework_key)
    )
    requests_overdue = sum(1 for i in due_items if i.kind == "privacy_request" and i.overdue)
    assessments_pending = due["supplier_evaluation"] + sum(
        1 for i in due_items if i.kind == "supplier_assessment" and i.overdue
    )
    measures = [r for r in detail.requirements if r.in_current_catalog]
    now = datetime.now().astimezone()
    first_day = add_months(local_day(now), -months)
    automated = {c.key for r in measures for c in r.controls if not c.manual}
    readings = control_readings(
        session, org, automated, datetime.combine(first_day, time.min, MADRID), now
    )
    requirements = dossier_requirements(
        session, org, framework_key, measures, statement.rows, readings
    )
    since = datetime.now(UTC) - RECENT
    reviews = [
        r for r in list_access_reviews(member, session) if r.closed_at and r.closed_at >= since
    ]
    review = _review(session, org, framework_key)
    return Dossier(
        samples=dossier_samples(session, org, framework_key),
        framework_key=detail.key,
        framework_name=detail.name,
        framework_version=detail.version,
        framework_status=detail.status,
        catalog_version=detail.catalog_version,
        generated_at=now,
        period=DossierPeriod(
            months=months,
            since=first_day,
            controls=len(automated),
            read=len(readings),
            failed=sum(1 for r in readings.values() if r.failed),
        ),
        signer=statement.signer,
        summary=DossierSummary(
            counts=counts,
            review=review,
            review_overlap=_overlap(
                session, org, framework_key, shapes[0].codes if shapes else (), review
            ),
            corrective_actions=corrective_actions(session, org, Parent(framework_key)),
            routines=RoutineState(
                policies_due=due["policy_review"],
                policies_unapproved=due["policy_unapproved"],
                access_reviews_overdue=due["access_review_overdue"],
                access_removals_pending=sum(r.removals_pending for r in reviews),
                access_removals_contradicted=sum(r.removals_contradicted for r in reviews),
                trainings_unclosed=due["training_unclosed"],
                risk_reviews_due=due["risk_review"],
                register_risks_due=due["register_risk_review"],
                register_risks_unevaluated=due["register_risk_unevaluated"],
                incident_clocks_overdue=clocks_overdue,
                suppliers_due=due["supplier_review"],
                suppliers_unreviewed=due["supplier_unreviewed"],
                supplier_documents_due=due["supplier_document"],
                audits_due=due["internal_audit"],
                audit_findings_without_action=due["audit_finding"],
                continuity_unapproved=due["continuity_unapproved"],
                continuity_reviews_due=due["continuity_review"],
                continuity_untested=due["continuity_untested"],
                continuity_tests_due=due["continuity_test"],
                privacy_requests_overdue=requests_overdue,
                privacy_register_due=due["privacy_register_review"],
                impact_assessments_undecided=due["impact_assessment"],
                breaches_undocumented=due["incident_breach"],
                supplier_assessments_pending=assessments_pending,
                supplier_followups_due=due["supplier_followup"],
            ),
        ),
        applicability=statement.rows,
        groups_es=_groups(_framework(session, framework_key)),
        requirements=requirements,
        routines=DossierRoutines(
            policies=list_policies(member, session),
            access_reviews=reviews,
            trainings=[
                c for c in list_campaigns(member, session) if c.closed_at and c.closed_at >= since
            ],
            incidents=[
                i for i in list_incidents(member, session) if i.closed_at and i.closed_at >= since
            ],
            processing_activities=[
                a
                for a in read_processing_register(member, session).activities
                if a.ended_on is None
            ],
            privacy_requests=[
                r
                for r in privacy_request_summaries(session, org)
                if r.answered_on and r.answered_on >= local_day(since)
            ],
            suppliers=[s for s in list_suppliers(member, session) if s.ended_on is None],
            objectives=[o for o in objectives(session, org) if o.outcome is None],
            meetings=[
                m
                for m in meetings(session, org)
                if m.approval and m.approval.approved_on >= local_day(since)
            ],
            audits=[
                a
                for a in audits
                if (
                    a.report.finished_on >= local_day(since) or a.without_action > 0
                    if a.report
                    else not a.cancelled_reason
                )
            ],
            continuity=[s for s in list_continuity(member, session) if s.ended_on is None],
            risk_analyses=[a for a in analyses(session, org) if a.acceptance and not a.superseded],
            risks=[r for r in risks(session, org) if r.status == "open"],
        ),
    )
