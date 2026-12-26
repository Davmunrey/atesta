"""Recorded routines, part A (recorded-routines spec): access reviews, and what falls due.
Policies are in policies.py.

Each finished routine writes an evidence statement on its common control through evidence.api,
in the language of what the organization shows. Grulla records decisions; it never changes the
customer's systems (rule 1) and never decides whether a measure is met (ADR-005).
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from atesta_core.dates import add_months, local_day
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.access_removals import (
    ASKED_FOR,
    RemovalIn,
    RemovalOut,
    latest_decisions,
    latest_removals,
    record_removals,
    removals_of,
)
from atesta_api.modules.compliance.ai_systems import ai_system_dues
from atesta_api.modules.compliance.audit_steps import step_dues
from atesta_api.modules.compliance.audits import audit_dues
from atesta_api.modules.compliance.client_questionnaires import open_questionnaires
from atesta_api.modules.compliance.continuity import continuity_dues
from atesta_api.modules.compliance.employee_reports import waiting_reports
from atesta_api.modules.compliance.incidents import ClockDef, open_incidents
from atesta_api.modules.compliance.law_changes import pending_law_changes
from atesta_api.modules.compliance.meetings import meeting_dues
from atesta_api.modules.compliance.models import (
    AccessReview,
    AccessReviewDecision,
    AccessReviewEntry,
)
from atesta_api.modules.compliance.objectives import objective_dues
from atesta_api.modules.compliance.policies import active_policies, latest_approvals
from atesta_api.modules.compliance.privacy import privacy_dues
from atesta_api.modules.compliance.privacy_requests import request_dues
from atesta_api.modules.compliance.record_owners import RecordKind, record_owners
from atesta_api.modules.compliance.removal_checks import (
    RemovalCheck,
    RemovalFate,
    fate,
    removal_checks,
)
from atesta_api.modules.compliance.risk import current_reviews
from atesta_api.modules.compliance.risk_register import risk_dues
from atesta_api.modules.compliance.suppliers import supplier_dues
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.compliance.training import open_campaigns
from atesta_api.modules.compliance.worsened import worsened_controls
from atesta_api.modules.connections.api import ended_connection_ids
from atesta_api.modules.evidence.api import record_attestation, renewals, waiting_requests
from atesta_api.modules.identity.api import (
    Member,
    Role,
    contributors,
    require_member,
    require_role,
    signer,
)
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language, words

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

ACCESS_CONTROL = "ctl.access_review"
DUE_SOON_DAYS = 30

type Decision = Literal["keep", "revoke"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _say(lang: Language, key: str, **values: object) -> str:
    return words(lang, f"routines.{key}").format(**values)


# --- access reviews ------------------------------------------------------------------------


class AccountIn(BaseModel):
    account: str = Field(min_length=1, max_length=320)
    detail: str = Field(default="", max_length=200)

    @field_validator("account")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)

    @field_validator("detail")
    @classmethod
    def tidy_detail(cls, value: str) -> str:
        return collapse(value)


class AccessReviewIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    system: str = Field(min_length=1, max_length=200)
    due_on: date | None = None
    accounts: list[AccountIn] = Field(min_length=1, max_length=2000)

    @field_validator("title", "system")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)


class AccessReviewSummary(BaseModel):
    id: uuid.UUID
    title: str
    system: str
    due_on: date | None
    created_at: datetime
    closed_at: datetime | None
    total: int
    keep: int
    revoke: int
    pending: int
    removed: int = 0  # of those to remove, once the review is closed
    kept_after_all: int = 0
    removals_pending: int = 0  # to remove, with neither a record nor a reading without them
    removals_read: int = 0  # of the removed, no longer in the accounts read from the system
    removals_contradicted: int = 0  # of the removed, still listed in a later reading
    from_reading: bool = False  # its system is still read: the next one says which are gone


class EntryOut(BaseModel):
    id: uuid.UUID
    account: str
    detail: str
    decision: Decision | None
    note: str
    decided_at: datetime | None
    removal: RemovalOut | None = None
    check: RemovalCheck | None = None  # what the readings of the system say of it
    fate: RemovalFate | None = None  # of one to remove, once the review is closed


class AccessReviewOut(AccessReviewSummary):
    entries: list[EntryOut]


class DecisionIn(BaseModel):
    entry_id: uuid.UUID
    decision: Decision
    note: str = Field(default="", max_length=1000)


def _review(session: Session, org: uuid.UUID, review_id: uuid.UUID) -> AccessReview:
    row = session.scalar(
        select(AccessReview).where(
            AccessReview.organization_id == org, AccessReview.id == review_id
        )
    )
    if row is None:
        raise _error(404, "compliance.access_review_not_found")
    return row


def _lock(session: Session, org: uuid.UUID, review_id: uuid.UUID) -> None:
    """Records of one review run one at a time, so the last one knows that it is the last."""
    session.execute(
        select(AccessReview.id)
        .where(AccessReview.organization_id == org, AccessReview.id == review_id)
        .with_for_update()
    )


def _entries(session: Session, org: uuid.UUID, review: AccessReview) -> list[EntryOut]:
    review_id = review.id
    latest = latest_decisions(org, AccessReviewEntry.review_id == review_id)
    rows = session.execute(
        select(AccessReviewEntry, latest.c.decision, latest.c.note, latest.c.decided_at)
        .outerjoin(latest, latest.c.entry_id == AccessReviewEntry.id)
        .where(AccessReviewEntry.organization_id == org, AccessReviewEntry.review_id == review_id)
        .order_by(AccessReviewEntry.account, AccessReviewEntry.id)
    ).all()
    removals = removals_of(session, org, review_id)
    checks = removal_checks(session, org, review_id)
    entries = [
        EntryOut(
            id=e.id,
            account=e.account,
            detail=e.detail,
            decision=d,
            note=n or "",
            decided_at=at,
            removal=removals.get(e.id),
            check=checks.get(e.id),
        )
        for e, d, n, at in rows
    ]
    for entry in entries if review.closed_at else ():
        if entry.decision == "revoke":
            said = entry.removal
            entry.fate = (
                fate(said.outcome, said.done_on, entry.check)
                if said
                else fate(None, None, entry.check)
            )
    return entries


def _summary(session: Session, row: AccessReview, entries: list[EntryOut]) -> AccessReviewSummary:
    return _counted(
        row,
        Counter(e.decision for e in entries),
        Counter(e.fate for e in entries),
        _ended(session, [row]),
    )


def _ended(session: Session, reviews: Sequence[AccessReview]) -> set[uuid.UUID]:
    """The connections that are no longer read, asked only when a review came from one."""
    org = next((r.organization_id for r in reviews if r.connection_id), None)
    return ended_connection_ids(session, org) if org else set()


def _counted(
    row: AccessReview,
    decisions: Counter[str | None],
    fates: Counter[RemovalFate | None],
    ended: Collection[uuid.UUID],
) -> AccessReviewSummary:
    """The review with its entries counted by latest decision; None is an entry without one."""
    keep, revoke, total = decisions["keep"], decisions["revoke"], decisions.total()
    return AccessReviewSummary(
        id=row.id,
        title=row.title,
        system=row.system,
        due_on=row.due_on,
        created_at=row.created_at,
        closed_at=row.closed_at,
        total=total,
        keep=keep,
        revoke=revoke,
        pending=total - keep - revoke,
        removed=fates["recorded"] + fates["read"] + fates["contradicted"],
        kept_after_all=fates["kept"],
        removals_pending=fates["pending"],
        removals_read=fates["read"],
        removals_contradicted=fates["contradicted"],
        from_reading=row.connection_id is not None and row.connection_id not in ended,
    )


@router.post("/access-reviews", status_code=201)
def create_access_review(
    body: AccessReviewIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> AccessReviewOut:
    return start_access_review(session, member.organization_id, member.user_id, body)


def start_access_review(
    session: Session,
    org: uuid.UUID,
    author: uuid.UUID,
    body: AccessReviewIn,
    via: Mapping[str, str] | None = None,
    reading: tuple[uuid.UUID, uuid.UUID] | None = None,
) -> AccessReviewOut:
    """`reading`: the connection and the reading its accounts come from (account-reading spec)."""
    review = AccessReview(
        organization_id=org,
        connection_id=reading and reading[0],
        reading_id=reading and reading[1],
        title=body.title,
        system=body.system,
        due_on=body.due_on,
        created_by=author,
    )
    session.add(review)
    session.flush()
    session.add_all(
        AccessReviewEntry(
            organization_id=org, review_id=review.id, account=a.account, detail=a.detail
        )
        for a in body.accounts
    )
    session.flush()
    session.refresh(review)
    record(
        session,
        organization_id=org,
        action="access_review.created",
        target_type="access_review",
        target_id=str(review.id),
        actor_user_id=author,
        metadata={
            "accounts": len(body.accounts),
            **({"connection": str(reading[0])} if reading else {}),
            **(via or {}),
        },
    )
    entries = _entries(session, org, review)
    return AccessReviewOut(**_summary(session, review, entries).model_dump(), entries=entries)


@router.get("/access-reviews")
def list_access_reviews(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[AccessReviewSummary]:
    return access_reviews(session, member.organization_id)


def access_reviews(session: Session, org: uuid.UUID) -> list[AccessReviewSummary]:
    reviews = session.scalars(
        select(AccessReview)
        .where(AccessReview.organization_id == org)
        .order_by(AccessReview.created_at.desc())
    ).all()
    latest = latest_decisions(org)
    counts: dict[uuid.UUID, Counter[str | None]] = defaultdict(Counter)
    for review_id, decision, number in session.execute(
        select(AccessReviewEntry.review_id, latest.c.decision, func.count())
        .outerjoin(latest, latest.c.entry_id == AccessReviewEntry.id)
        .where(AccessReviewEntry.organization_id == org)
        .group_by(AccessReviewEntry.review_id, latest.c.decision)
    ):
        counts[review_id][decision] = number
    closed = [r.id for r in reviews if r.closed_at]
    done = latest_removals(org).subquery()
    checks = removal_checks(session, org)
    fates: dict[uuid.UUID, Counter[RemovalFate | None]] = defaultdict(Counter)
    for review_id, entry_id, outcome, done_on in session.execute(
        select(AccessReviewEntry.review_id, AccessReviewEntry.id, done.c.outcome, done.c.done_on)
        .join(latest, latest.c.entry_id == AccessReviewEntry.id)
        .outerjoin(done, done.c.entry_id == AccessReviewEntry.id)
        .where(
            AccessReviewEntry.organization_id == org,
            AccessReviewEntry.review_id.in_(closed),
            latest.c.decision == "revoke",
        )
    ):
        fates[review_id][fate(outcome, done_on, checks.get(entry_id))] += 1
    ended = _ended(session, reviews)
    return [_counted(r, counts[r.id], fates[r.id], ended) for r in reviews]


@router.get("/access-reviews/{review_id}")
def read_access_review(
    review_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> AccessReviewOut:
    return access_review(session, member.organization_id, review_id)


def access_review(session: Session, org: uuid.UUID, review_id: uuid.UUID) -> AccessReviewOut:
    review = _review(session, org, review_id)
    entries = _entries(session, org, review)
    return AccessReviewOut(**_summary(session, review, entries).model_dump(), entries=entries)


@router.post("/access-reviews/{review_id}/decisions", status_code=201)
def decide(
    review_id: uuid.UUID,
    body: DecisionIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> EntryOut:
    org = member.organization_id
    review = _review(session, org, review_id)
    if review.closed_at is not None:
        raise HTTPException(409, detail={"code": "compliance.access_review_closed"})
    entry = session.scalar(
        select(AccessReviewEntry).where(
            AccessReviewEntry.organization_id == org,
            AccessReviewEntry.review_id == review_id,
            AccessReviewEntry.id == body.entry_id,
        )
    )
    if entry is None:
        raise _error(404, "compliance.access_review_entry_not_found")
    row = AccessReviewDecision(
        organization_id=org,
        entry_id=entry.id,
        decision=body.decision,
        note=collapse(body.note),
        decided_by=member.user_id,
    )
    session.add(row)
    session.flush()
    session.refresh(row)
    record(
        session,
        organization_id=org,
        action="access_review.decided",
        target_type="access_review",
        target_id=str(review_id),
        actor_user_id=member.user_id,
        metadata={"decision": body.decision},
    )
    return EntryOut(
        id=entry.id,
        account=entry.account,
        detail=entry.detail,
        decision=body.decision,
        note=row.note,
        decided_at=row.decided_at,
    )


@router.post("/access-reviews/{review_id}/close")
def close_access_review(
    review_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> AccessReviewOut:
    org = member.organization_id
    review = _review(session, org, review_id)
    if review.closed_at is not None:
        raise HTTPException(409, detail={"code": "compliance.access_review_closed"})
    summary = _summary(session, review, _entries(session, org, review))
    if summary.pending:
        raise HTTPException(409, detail={"code": "compliance.access_review_pending"})
    now = datetime.now(UTC)
    session.execute(
        update(AccessReview)
        .where(
            AccessReview.organization_id == org,
            AccessReview.id == review_id,
            AccessReview.closed_at.is_(None),
        )
        .values(closed_at=now, closed_by=member.user_id)
    )
    who, lang = signer(session, member.organization_id, member.user_id)
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=ACCESS_CONTROL,
        title=_say(lang, "access_review_title", title=review.title),
        statement=_say(
            lang,
            "access_review_closed",
            title=review.title,
            system=review.system,
            total=summary.total,
            keep=summary.keep,
            revoke=summary.revoke,
            date=local_day(now).isoformat(),
            who=who,
        ),
    )
    record(
        session,
        organization_id=org,
        action="access_review.closed",
        target_type="access_review",
        target_id=str(review_id),
        actor_user_id=member.user_id,
        metadata={"keep": summary.keep, "revoke": summary.revoke},
    )
    session.refresh(review)
    return access_review(session, org, review_id)


def _unsettled(review: AccessReviewSummary) -> int:
    return review.removals_pending + review.removals_contradicted


def _removed(review: AccessReviewOut) -> tuple[int, int, int, int, date | None]:
    """What the evidence of the removals says."""
    days = [e.removal.done_on for e in review.entries if e.removal]
    counts = (_unsettled(review), review.removed, review.kept_after_all, len(days))
    return *counts, max(days, default=None)


@router.post("/access-reviews/{review_id}/removals", status_code=201)
def record_access_removals(
    review_id: uuid.UUID,
    body: RemovalIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> AccessReviewOut:
    """What became of accounts to remove, once the review is closed. The latest record counts. With
    none left to settle, the evidence is written, and again when a correction changes it."""
    org = member.organization_id
    review = _review(session, org, review_id)
    if review.closed_at is None:
        raise _error(409, "compliance.access_review_open")
    _lock(session, org, review_id)
    before = access_review(session, org, review_id)
    if not set(body.entry_ids) <= {e.id for e in before.entries if e.decision == "revoke"}:
        raise _error(422, "compliance.access_review_not_to_remove")
    record_removals(session, org, member.user_id, body)
    after = access_review(session, org, review_id)
    record(
        session,
        organization_id=org,
        action="access_review.removals_recorded",
        target_type="access_review",
        target_id=str(review_id),
        actor_user_id=member.user_id,
        metadata={"outcome": body.outcome, "accounts": len(body.entry_ids)},
    )
    if not _unsettled(after) and _removed(before) != _removed(after):
        who, lang = signer(session, org, member.user_id)
        record_attestation(
            session,
            organization_id=org,
            author=member.user_id,
            control_key=ACCESS_CONTROL,
            title=_say(lang, "access_review_title", title=review.title),
            statement=_say(
                lang,
                "access_removed_read" if after.removals_read else "access_removed",
                title=review.title,
                system=review.system,
                revoke=after.revoke,
                removed=after.removed,
                read=after.removals_read,
                kept=after.kept_after_all,
                date=max(e.removal.done_on for e in after.entries if e.removal).isoformat(),
                who=who,
            ),
        )
    return after


# --- what falls due ------------------------------------------------------------------------


class ClockLabel(BaseModel):
    es: str
    en: str
    framework: str


class DueItem(BaseModel):
    kind: Literal[
        "policy_review",
        "policy_unapproved",
        "access_review",
        "access_review_overdue",
        "access_removal",
        "training_open",
        "training_unclosed",
        "incident_clock",
        "supplier_unreviewed",
        "supplier_review",
        "supplier_document",
        "law_change",
        "internal_audit",
        "external_audit",
        "audit_finding",
        "audit_finding_check",
        "audit_next",
        "audit_certificate",
        "audit_step",
        "continuity_unapproved",
        "continuity_review",
        "continuity_untested",
        "continuity_test",
        "control_worsened",
        "risk_review",
        "register_risk_review",
        "register_risk_unevaluated",
        "objective",
        "objective_check",
        "meeting",
        "privacy_request",
        "privacy_register_review",
        "impact_assessment",
        "impact_review",
        "incident_breach",
        "supplier_assessment",
        "supplier_evaluation",
        "evidence_answer",
        "evidence_unanswered",
        "evidence_renewal",
        "supplier_followup",
        "client_questionnaire",
        "employee_report",
        "account_changes",
        "ai_system_assessment",
        "ai_system_stopped",
        "ai_system_review",
    ]
    id: uuid.UUID
    item_id: uuid.UUID | None = (
        None  # the supplier's document, assessment or follow-up, or the finding
    )
    title: str
    due_on: date | None
    overdue: bool
    due_at: datetime | None = None  # incident clocks run to the minute
    clock: ClockLabel | None = None
    title_en: str | None = None  # a control's title, from the catalog
    detected_on: date | None = None  # when a control stopped passing
    framework_key: str | None = None  # a measure that control supports
    requirement_code: str | None = None
    owner_user_id: uuid.UUID | None = None  # who is in charge of the record (work-plan spec)


# The record each kind belongs to; the others have their own owner or none.
RECORD_OF: dict[str, RecordKind] = {
    "policy_review": "policy",
    "policy_unapproved": "policy",
    "access_review": "access_review",
    "access_review_overdue": "access_review",
    "access_removal": "access_review",
    "training_open": "training",
    "training_unclosed": "training",
    "incident_clock": "incident",
    "supplier_unreviewed": "supplier",
    "supplier_review": "supplier",
    "supplier_document": "supplier",
    "internal_audit": "internal_audit",
    "external_audit": "internal_audit",
    "audit_finding": "internal_audit",
    "audit_finding_check": "internal_audit",
    "audit_next": "internal_audit",
    "audit_certificate": "internal_audit",
    "audit_step": "internal_audit",
    "continuity_unapproved": "continuity",
    "continuity_review": "continuity",
    "continuity_untested": "continuity",
    "continuity_test": "continuity",
    "risk_review": "risk_analysis",
    "supplier_assessment": "supplier",
    "supplier_evaluation": "supplier",
    "incident_breach": "incident",
    "meeting": "meeting",
    "privacy_request": "privacy_request",
    "impact_assessment": "processing_activity",
    "impact_review": "processing_activity",
    "client_questionnaire": "client_questionnaire",
    "ai_system_assessment": "ai_system",
    "ai_system_stopped": "ai_system",
    "ai_system_review": "ai_system",
}


@router.get("/routines/due")
def routines_due(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[DueItem]:
    return due_items(session, member.organization_id, for_staff=member.role != Role.AUDITOR)


def due_items(
    session: Session,
    org: uuid.UUID,
    clocks: list[ClockDef] | None = None,
    for_staff: bool = False,
) -> list[DueItem]:
    """What falls due in the organization, overdue first (the app and API keys share it). The
    portfolio passes the catalog's `clocks`, read once for all its organizations.
    `for_staff` adds what only people of the organization act on, not an auditor or an API key:
    clients' questionnaires, evidence asked for by link, employees' reports, the steps before an
    external audit and changes in accounts (their specs)."""
    today = local_today()
    soon = today + timedelta(days=DUE_SOON_DAYS)
    latest = latest_approvals(session, org)
    items: list[DueItem] = []
    for policy in active_policies(session, org):
        approval = latest.get(policy.id)
        if approval is None:
            items.append(
                DueItem(
                    kind="policy_unapproved",
                    id=policy.id,
                    title=policy.title,
                    due_on=None,
                    overdue=False,
                )
            )
            continue
        due = add_months(approval.approved_on, policy.review_months)
        if due <= soon:
            items.append(
                DueItem(
                    kind="policy_review",
                    id=policy.id,
                    title=policy.title,
                    due_on=due,
                    overdue=due < today,
                )
            )
    dated_reviews = session.scalars(
        select(AccessReview).where(
            AccessReview.organization_id == org,
            AccessReview.closed_at.is_(None),
            AccessReview.due_on.is_not(None),
            AccessReview.due_on <= soon,
        )
    )
    items += [
        DueItem(
            kind="access_review_overdue" if late else "access_review",
            id=r.id,
            title=r.title,
            due_on=r.due_on,
            overdue=late,
        )
        for r in dated_reviews
        for late in (r.due_on is not None and r.due_on < today,)
    ]
    since = datetime.now(UTC) - ASKED_FOR
    items += [
        DueItem(kind="access_removal", id=r.id, title=r.title, due_on=None, overdue=False)
        for r in access_reviews(session, org)
        if _unsettled(r) and r.closed_at and r.closed_at >= since
    ]
    items += [
        DueItem(
            kind="training_unclosed" if late else "training_open",
            id=c.id,
            title=c.title,
            due_on=c.closes_on,
            overdue=late,
        )
        for c in open_campaigns(session, org)
        if c.closes_on <= soon
        for late in (c.closes_on < today,)
    ]
    items += [
        DueItem(
            kind=d.kind,
            id=d.supplier_id,
            item_id=d.item_id,
            title=d.title,
            due_on=d.due_on,
            overdue=d.due_on is not None and d.due_on < today,
            owner_user_id=d.owner_user_id,
        )
        for d in supplier_dues(session, org)
        if d.due_on is None or d.due_on <= soon
    ]
    items += [
        DueItem(kind="law_change", id=c.id, title=c.title, due_on=None, overdue=False)
        for c in pending_law_changes(session, org)
    ]
    items += [
        DueItem(
            kind=a.kind,
            id=a.audit_id,
            item_id=a.finding_id,
            title=a.title,
            due_on=a.due_on,
            overdue=a.due_on is not None and a.due_on < today,
        )
        for a in audit_dues(session, org)
        if a.due_on is None or a.due_on <= soon or a.kind == "audit_finding"
    ]
    if for_staff:
        items += [
            DueItem(
                kind="audit_step",
                id=s.audit_id,
                item_id=s.id,
                title=s.title,
                due_on=s.by,
                overdue=s.by < today,
            )
            for s in step_dues(session, org)
            if s.by <= soon
        ]
    items += [
        DueItem(
            kind=c.kind,
            id=c.service_id,
            title=c.name,
            due_on=c.due_on,
            overdue=c.due_on is not None and c.due_on < today,
        )
        for c in continuity_dues(session, org)
        if c.due_on is None or c.due_on <= soon
    ]
    items += [
        DueItem(
            kind="risk_review", id=a.id, title=a.title, due_on=review_on, overdue=review_on < today
        )
        for a, review_on in current_reviews(session, org)
        if review_on <= soon
    ]
    items += [
        DueItem(
            kind="control_worsened",
            id=w.id,
            title=w.title_es,
            title_en=w.title_en,
            due_on=None,
            overdue=False,
            detected_on=local_day(w.detected_at),
            framework_key=w.framework_key,
            requirement_code=w.requirement_code,
        )
        for w in worsened_controls(session, org)
    ]
    items += [
        DueItem(
            kind="register_risk_review" if d.due_on else "register_risk_unevaluated",
            id=d.risk_id,
            title=d.title,
            due_on=d.due_on,
            overdue=d.due_on is not None and d.due_on < today,
            owner_user_id=d.owner_user_id,
        )
        for d in risk_dues(session, org)
        if d.due_on is None or d.due_on <= soon
    ]
    items += [
        DueItem(
            kind=o.kind,
            id=o.objective_id,
            title=o.title,
            due_on=o.due_on,
            overdue=o.due_on < today,
            owner_user_id=o.owner_user_id,
        )
        for o in objective_dues(session, org)
        if o.due_on <= soon
    ]
    items += [
        DueItem(
            kind="meeting",
            id=m.meeting_id,
            title=m.title,
            due_on=m.due_on,
            overdue=m.due_on < today,
        )
        for m in meeting_dues(session, org)
        if m.due_on <= soon
    ]
    items += [
        DueItem(
            kind="privacy_request",
            id=r.request_id,
            title=r.title,
            due_on=r.due_on,
            overdue=r.due_on < today,
        )
        for r in request_dues(session, org)
    ]
    items += [
        DueItem(
            kind=p.kind,
            id=p.id,
            title=p.title,
            due_on=p.due_on,
            overdue=p.due_on is not None and p.due_on < today,
        )
        for p in privacy_dues(session, org)
        if p.due_on is None or p.due_on <= soon
    ]
    items += [
        DueItem(
            kind=a.kind,
            id=a.id,
            title=a.title,
            due_on=a.due_on,
            overdue=a.due_on is not None and a.due_on < today,
        )
        for a in ai_system_dues(session, org)
        if a.due_on is None or a.due_on <= soon
    ]
    if for_staff:
        # Lazy: accounts starts access reviews, which are above.
        from atesta_api.modules.compliance.accounts import systems_with_changes  # noqa: PLC0415 - see above

        items += [
            DueItem(kind="account_changes", id=key, title=name, due_on=None, overdue=False)
            for key, name in systems_with_changes(session, org)
        ]
        items += [
            DueItem(
                kind="client_questionnaire",
                id=q.id,
                title=f"{q.client}: {q.title}",
                due_on=q.due_on,
                overdue=q.due_on < today,
            )
            for q in open_questionnaires(session, org)
            if q.due_on is not None and q.due_on <= soon
        ]
        items += [
            DueItem(
                kind="evidence_unanswered" if w.unanswered_since else "evidence_answer",
                id=w.id,
                title=w.title,
                due_on=w.unanswered_since,
                overdue=w.unanswered_since is not None,
                owner_user_id=w.asked_by,
            )
            for w in waiting_requests(session, org, today)
        ]
    items += [
        DueItem(
            kind="evidence_renewal",
            id=r.evidence_id,
            title=r.title,
            due_on=r.renew_on,
            overdue=r.renew_on < today,
            owner_user_id=r.uploaded_by,
        )
        for r in renewals(session, org)
        if r.renew_on <= soon
    ]
    reports = waiting_reports(session, org) if for_staff else []
    if reports:  # one item for all: its title is how many wait
        report_id, received_at = reports[0]
        items.append(
            DueItem(
                kind="employee_report",
                id=report_id,
                title=str(len(reports)),
                due_on=None,
                overdue=False,
                detected_on=local_day(received_at),
            )
        )
    for incident in open_incidents(session, org, clocks):
        if incident.personal_data and not incident.breach_recorded:
            items.append(
                DueItem(
                    kind="incident_breach",
                    id=incident.id,
                    title=incident.title,
                    due_on=None,
                    overdue=False,
                )
            )
        for clock in incident.clocks:
            if clock.state not in ("running", "overdue") or clock.due_at is None:
                continue
            items.append(
                DueItem(
                    kind="incident_clock",
                    id=incident.id,
                    title=incident.title,
                    due_on=local_day(clock.due_at),
                    due_at=clock.due_at,
                    overdue=clock.state == "overdue",
                    clock=ClockLabel(
                        es=clock.title_es, en=clock.title_en, framework=clock.framework_name
                    ),
                )
            )
    owners = record_owners(session, org)
    here = contributors(session, org, {i.owner_user_id for i in items if i.owner_user_id})
    for item in items:
        if kind := RECORD_OF.get(item.kind):
            item.owner_user_id = owners.get((kind, item.id))
        elif item.owner_user_id not in here:
            item.owner_user_id = None  # whoever left cannot do it: it is everybody's again
    return sorted(
        items,
        key=lambda i: (
            not i.overdue,
            i.due_at or datetime.combine(i.due_on or date.max, datetime.min.time(), UTC),
        ),
    )
