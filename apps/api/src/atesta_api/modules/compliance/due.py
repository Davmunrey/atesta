"""Due dates for email notices (notifications spec PR 3; issue 388).

The same rules as Rutinas (policies, access reviews, suppliers, internal audits, continuity and
governance), Mi trabajo (assigned measures) and manual control reviews (valid_until), read once for
the daily digest and the weekly summary.
Customer titles are returned as typed; catalog titles come in both languages.
"""

import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import cast
from urllib.parse import quote

from atesta_core.dates import add_months
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import grants_framework
from atesta_api.modules.compliance.ai_systems import ai_system_dues
from atesta_api.modules.compliance.audit_steps import step_dues
from atesta_api.modules.compliance.audits import audit_dues
from atesta_api.modules.compliance.client_questionnaires import open_questionnaires
from atesta_api.modules.compliance.continuity import continuity_dues
from atesta_api.modules.compliance.corrective import corrects, open_actions
from atesta_api.modules.compliance.goals import followed_frameworks, not_followed
from atesta_api.modules.compliance.law_catalog import law_watch
from atesta_api.modules.compliance.law_changes import pending_law_changes
from atesta_api.modules.compliance.meetings import meeting_dues
from atesta_api.modules.compliance.models import (
    AccessReview,
    Control,
    ControlReview,
    Framework,
    Requirement,
    RequirementAssignment,
)
from atesta_api.modules.compliance.objectives import objective_dues
from atesta_api.modules.compliance.overview import latest_snapshots
from atesta_api.modules.compliance.policies import active_policies, latest_approvals
from atesta_api.modules.compliance.privacy import privacy_dues
from atesta_api.modules.compliance.privacy_requests import request_dues
from atesta_api.modules.compliance.readiness import awaiting_confirmation, finished
from atesta_api.modules.compliance.record_owners import RecordRef, record_owners
from atesta_api.modules.compliance.risk import current_reviews
from atesta_api.modules.compliance.risk_register import risk_dues
from atesta_api.modules.compliance.suppliers import supplier_dues
from atesta_api.modules.compliance.training import open_campaigns
from atesta_api.modules.evidence.api import renewals
from atesta_api.modules.identity.api import contributors
from atesta_api.modules.notifications.api import AssignedMeasure, DueItem, LawNotice

SOON_DAYS = 7


@dataclass(frozen=True, slots=True)
class ComplianceWeek:
    frameworks: list[tuple[str, float | None]]
    due_soon: int  # due from today to 7 days ahead
    overdue: int


def _control_reviews(session: Session, org: uuid.UUID) -> list[DueItem]:
    latest = session.scalars(
        select(ControlReview)
        .where(ControlReview.organization_id == org)
        .ext(distinct_on(ControlReview.control_key))
        .order_by(
            ControlReview.control_key, ControlReview.reviewed_at.desc(), ControlReview.id.desc()
        )
    ).all()
    keys = [r.control_key for r in latest]
    titles = (
        {
            c.key: (c.title_es, c.title_en)
            for c in session.scalars(select(Control).where(Control.key.in_(keys)))
        }
        if keys
        else {}
    )
    return [
        DueItem(
            kind="control_review",
            title_es=titles.get(r.control_key, (r.control_key, None))[0],
            title_en=titles.get(r.control_key, (r.control_key, None))[1],
            due_on=r.valid_until,
            owner_user_id=None,
            path=f"/app/frameworks?org={org}",
        )
        for r in latest
    ]


def _policies(session: Session, org: uuid.UUID) -> list[DueItem]:
    approvals = latest_approvals(session, org)
    items: list[DueItem] = []
    for policy in active_policies(session, org):
        approval = approvals.get(policy.id)
        if approval is not None:
            items.append(
                DueItem(
                    kind="policy_review",
                    title_es=policy.title,
                    title_en=None,
                    due_on=add_months(approval.approved_on, policy.review_months),
                    owner_user_id=None,
                    path=f"/app/policy?org={org}&id={policy.id}",
                    record=("policy", policy.id),
                )
            )
    return items


def _access_reviews(session: Session, org: uuid.UUID) -> list[DueItem]:
    rows = session.scalars(
        select(AccessReview).where(
            AccessReview.organization_id == org,
            AccessReview.closed_at.is_(None),
            AccessReview.due_on.is_not(None),
        )
    )
    return [
        DueItem(
            kind="access_review",
            title_es=r.title,
            title_en=None,
            due_on=r.due_on,
            owner_user_id=None,
            path=f"/app/access-review?org={org}&id={r.id}",
            record=("access_review", r.id),
        )
        for r in rows
        if r.due_on is not None
    ]


def _trainings(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind="training_open",
            title_es=c.title,
            title_en=None,
            due_on=c.closes_on,
            owner_user_id=None,
            path=f"/app/training-campaign?org={org}&id={c.id}",
            record=("training", c.id),
        )
        for c in open_campaigns(session, org)
    ]


def _risk_reviews(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind="risk_review",
            title_es=analysis.title,
            title_en=None,
            due_on=review_on,
            owner_user_id=None,
            path=f"/app/risk-analysis?org={org}&id={analysis.id}",
            record=("risk_analysis", analysis.id),
        )
        for analysis, review_on in current_reviews(session, org)
    ]


def _register_reviews(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind="register_risk_review",
            title_es=d.title,
            title_en=None,
            due_on=d.due_on,
            owner_user_id=d.owner_user_id,
            path=f"/app/risk?org={org}&id={d.risk_id}",
            owned_in=("risk", d.risk_id),
        )
        for d in risk_dues(session, org)
        if d.due_on is not None
    ]


def _latest_assignments(session: Session, org: uuid.UUID) -> list[RequirementAssignment]:
    """Who owns each measure now. A measure nobody owns is left out, and so is what asks for no
    work: a framework not followed or outside the plan, or a measure the scope excludes and nobody
    has assessed."""
    latest = session.scalars(
        select(RequirementAssignment)
        .where(RequirementAssignment.organization_id == org)
        .ext(
            distinct_on(RequirementAssignment.framework_key, RequirementAssignment.requirement_code)
        )
        .order_by(
            RequirementAssignment.framework_key,
            RequirementAssignment.requirement_code,
            RequirementAssignment.assigned_at.desc(),
        )
    )
    hidden = not_followed(session, org)
    owned = [a for a in latest if a.owner_user_id is not None and a.framework_key not in hidden]
    granted = {
        key for key in {a.framework_key for a in owned} if grants_framework(session, org, key)
    }
    owned = [a for a in owned if a.framework_key in granted]
    if not owned:
        return []
    waiting = awaiting_confirmation(session, org, followed_frameworks(session, org))
    return [a for a in owned if a.requirement_code not in waiting.get(a.framework_key, ())]


def _titled(
    session: Session, owned: list[RequirementAssignment]
) -> list[tuple[RequirementAssignment, str, str | None]]:
    """Each measure's name in Spanish and, when the catalog has it, in English."""
    if not owned:
        return []
    names = {f.key: f.name for f in session.scalars(select(Framework))}
    titles = {
        (r.framework_key, r.code): (r.title_es, r.title_en)
        for r in session.scalars(
            select(Requirement).where(
                Requirement.framework_key.in_({a.framework_key for a in owned})
            )
        )
    }
    named = []
    for a in owned:
        name = names.get(a.framework_key, a.framework_key)
        found = titles.get((a.framework_key, a.requirement_code))
        es = f"{name} {a.requirement_code}" + (f": {found[0]}" if found else "")
        en = f"{name} {a.requirement_code}: {found[1]}" if found and found[1] else None
        named.append((a, es, en))
    return named


def _assignments(session: Session, org: uuid.UUID) -> list[DueItem]:
    """A finished measure is no longer due, whatever date it had (issue 691)."""
    done = finished(session, org, followed_frameworks(session, org))
    owned = [
        a
        for a in _latest_assignments(session, org)
        if a.due_on is not None and a.requirement_code not in done.get(a.framework_key, ())
    ]
    return [
        DueItem(
            kind="assignment",
            title_es=es,
            title_en=en,
            due_on=a.due_on,  # type: ignore[arg-type]  # filtered above
            owner_user_id=a.owner_user_id,
            path=f"/app/my-work?org={org}",
        )
        for a, es, en in _titled(session, owned)
    ]


def assigned_measures(
    session: Session, org: uuid.UUID, user_id: uuid.UUID, since: datetime, until: datetime
) -> list[AssignedMeasure]:
    """What somebody else assigned to this person in that time and is still theirs
    (chat-notices spec): the current row of each measure, so one passed on is not told."""
    mine = [
        a
        for a in _latest_assignments(session, org)
        if a.owner_user_id == user_id
        and a.assigned_by != user_id
        and since < a.assigned_at <= until
    ]
    return [
        AssignedMeasure(
            title_es=es,
            title_en=en,
            due_on=a.due_on,
            path=f"/app/framework?org={org}&framework={quote(a.framework_key, safe='')}"
            f"&measure={quote(a.requirement_code, safe='')}",
        )
        for a, es, en in _titled(session, mine)
    ]


def _corrective_actions(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind="corrective_action" if corrects(action) else "task",
            title_es=action.title,
            title_en=None,
            due_on=state.due_on,
            owner_user_id=state.owner_user_id,
            path=f"/app/my-work?org={org}",
        )
        for action, state in open_actions(session, org)
        if state.due_on is not None
    ]


def _suppliers(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind=d.kind,
            title_es=d.title,
            title_en=None,
            due_on=d.due_on,
            owner_user_id=d.owner_user_id,
            path=f"/app/supplier?org={org}&id={d.supplier_id}",
            # A follow-up has its own person and date.
            record=None if d.kind == "supplier_followup" else ("supplier", d.supplier_id),
            owned_in=("followup", d.supplier_id) if d.kind == "supplier_followup" else None,
            item_id=d.item_id,
        )
        for d in supplier_dues(session, org)
        if d.kind != "supplier_unreviewed"
        and d.kind != "supplier_evaluation"
        and d.due_on is not None
    ]


def law_notices(session: Session, org: uuid.UUID) -> list[LawNotice]:
    acts = {a.id: a.title for a in law_watch().acts}
    return [
        LawNotice(id=c.id, act=acts[c.act], amended_by=c.title, published_on=c.published_on)
        for c in pending_law_changes(session, org)
    ]


def _audits(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind=a.kind,
            title_es=a.title,
            title_en=None,
            due_on=a.due_on,
            owner_user_id=None,
            path=f"/app/audit?org={org}&id={a.audit_id}",
            record=("internal_audit", a.audit_id),
            item_id=a.finding_id,
        )
        for a in audit_dues(session, org)
        if a.due_on is not None
    ] + [
        DueItem(
            kind="audit_step",
            title_es=s.title,
            title_en=None,
            due_on=s.by,
            owner_user_id=None,
            path=f"/app/audit?org={org}&id={s.audit_id}",
            record=("internal_audit", s.audit_id),
            item_id=s.id,
        )
        for s in step_dues(session, org)
    ]


def _continuity(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind=c.kind,
            title_es=c.name,
            title_en=None,
            due_on=c.due_on,
            owner_user_id=None,
            path=f"/app/continuity-service?org={org}&id={c.service_id}",
            record=("continuity", c.service_id),
        )
        for c in continuity_dues(session, org)
        if c.kind in ("continuity_review", "continuity_test") and c.due_on is not None
    ]


def _governance(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind=o.kind,
            title_es=o.title,
            title_en=None,
            due_on=o.due_on,
            owner_user_id=o.owner_user_id,
            path=f"/app/objective?org={org}&id={o.objective_id}",
            owned_in=("objective", o.objective_id),
        )
        for o in objective_dues(session, org)
    ] + [
        DueItem(
            kind="meeting",
            title_es=m.title,
            title_en=None,
            due_on=m.due_on,
            owner_user_id=None,
            path=f"/app/meeting?org={org}&id={m.meeting_id}",
            record=("meeting", m.meeting_id),
        )
        for m in meeting_dues(session, org)
    ]


def _privacy(session: Session, org: uuid.UUID) -> list[DueItem]:
    requests = [
        DueItem(
            kind="privacy_request",
            title_es=r.title,
            title_en=None,
            due_on=r.due_on,
            owner_user_id=None,
            path=f"/app/privacy-request?org={org}&id={r.request_id}",
            record=("privacy_request", r.request_id),
        )
        for r in request_dues(session, org)
    ]
    return requests + [
        DueItem(
            kind=p.kind,
            title_es=p.title,
            title_en=None,
            due_on=p.due_on,
            owner_user_id=None,
            path=f"/app/processing-activity?org={org}&id={p.id}"
            if p.kind == "impact_review"
            else f"/app/privacy?org={org}",
            record=("processing_activity", p.id) if p.kind == "impact_review" else None,
        )
        for p in privacy_dues(session, org)
        if p.kind != "impact_assessment" and p.due_on is not None
    ]


def _ai_systems(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind="ai_system_review",
            title_es=a.title,
            title_en=None,
            due_on=a.due_on,
            owner_user_id=None,
            path=f"/app/ai-system?org={org}&id={a.id}",
            record=("ai_system", a.id),
        )
        for a in ai_system_dues(session, org)
        if a.due_on is not None
    ]


def _client_questionnaires(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind="client_questionnaire",
            title_es=f"{q.client}: {q.title}",
            title_en=None,
            due_on=q.due_on,
            owner_user_id=None,
            path=f"/app/client-questionnaire?org={org}&id={q.id}",
            record=("client_questionnaire", q.id),
        )
        for q in open_questionnaires(session, org)
        if q.due_on is not None
    ]


def _evidence_renewals(session: Session, org: uuid.UUID) -> list[DueItem]:
    return [
        DueItem(
            kind="evidence_renewal",
            title_es=r.title,
            title_en=None,
            due_on=r.renew_on,
            owner_user_id=r.uploaded_by,
            path=f"/app/connections?org={org}#by-hand",
        )
        for r in renewals(session, org)
    ]


def record_dues(session: Session, org: uuid.UUID) -> list[DueItem]:
    """What falls due in the records, each with the person in charge of it, if any."""
    items = [
        *_control_reviews(session, org),
        *_policies(session, org),
        *_access_reviews(session, org),
        *_trainings(session, org),
        *_risk_reviews(session, org),
        *_register_reviews(session, org),
        *_suppliers(session, org),
        *_audits(session, org),
        *_client_questionnaires(session, org),
        *_continuity(session, org),
        *_governance(session, org),
        *_privacy(session, org),
        *_ai_systems(session, org),
        *_evidence_renewals(session, org),
    ]
    owners = record_owners(session, org)
    here = contributors(session, org, {i.owner_user_id for i in items if i.owner_user_id})
    return [
        replace(i, owner_user_id=owners.get(cast(RecordRef, i.record)))
        if i.record
        # Whoever left, or only reads now, cannot do it: it is everybody's again.
        else replace(i, owner_user_id=i.owner_user_id if i.owner_user_id in here else None)
        for i in items
    ]


def all_dues(session: Session, org: uuid.UUID) -> list[DueItem]:
    """The records, the measures given to somebody and the corrective actions, with their dates."""
    return [
        *record_dues(session, org),
        *_assignments(session, org),
        *_corrective_actions(session, org),
    ]


def due_items(session: Session, org: uuid.UUID, dates: frozenset[date]) -> list[DueItem]:
    """Items due on exactly one of these dates (30, 7 and 1 day ahead for the digest)."""
    return [i for i in all_dues(session, org) if i.due_on in dates]


def weekly_compliance(session: Session, org: uuid.UUID, *, today: date) -> ComplianceWeek:
    frameworks = followed_frameworks(session, org)
    snapshots = latest_snapshots(session, org, [f.key for f in frameworks])
    items = all_dues(session, org)
    soon = today + timedelta(days=SOON_DAYS)
    return ComplianceWeek(
        frameworks=[
            (f.name, snapshots[f.key].score if f.key in snapshots else None)
            for f in frameworks
            # A draft has no score to wait for.
            if f.status == "released" or f.key in snapshots
        ],
        due_soon=sum(1 for i in items if today <= i.due_on <= soon),
        overdue=sum(1 for i in items if i.due_on < today),
    )
