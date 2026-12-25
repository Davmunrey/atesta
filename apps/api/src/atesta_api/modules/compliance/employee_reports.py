"""Something odd, reported by anyone who works there (employee-training spec).

One open link for the organization, without an account. What arrives is a person's own words:
untrusted text (rule 5), in no log, email or audit event (rule 2). Someone in the organization reads
it and decides, once, whether it is an incident; Grulla decides nothing (ADR-005).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, func, select, update
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.incidents import IncidentIn, IncidentOut, record_incident
from atesta_api.modules.compliance.models import (
    EmployeeReport,
    EmployeeReportDecision,
    EmployeeReportLink,
)
from atesta_api.modules.compliance.text import collapse, filled, filled_lines
from atesta_api.modules.identity.api import (
    ContextReason,
    Member,
    QueryFreeRoute,
    Role,
    current_emails,
    enter_org_context,
    is_stopped,
    organization_profile,
    require_role,
)
from atesta_api.modules.notifications.api import SealedLinks, TokenError, queue_event
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language
from atesta_api.platform.limits import PUBLIC_BODY_BYTES, reads_up_to

router = APIRouter(prefix="/api/v1/orgs/{org_id}/employee-reports", tags=["compliance"])
public_router = APIRouter(
    prefix="/api/v1/employee-reports", tags=["compliance"], route_class=QueryFreeRoute
)

MAX_WAITING = 200  # reports nobody has read: past this the link refuses, and says to call
MAX_AN_HOUR = 60
SHOWN = 200
CLOCK_SKEW = timedelta(minutes=5)
OLDEST = timedelta(days=3653)  # ten years: a report is about something recent
RECEIVED = "employee_report.received"


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# --- the link -------------------------------------------------------------------------------


def _open_link(session: Session, org: uuid.UUID) -> EmployeeReportLink | None:
    return session.scalar(
        select(EmployeeReportLink).where(
            EmployeeReportLink.organization_id == org, EmployeeReportLink.closed_at.is_(None)
        )
    )


def open_report_token(session: Session, links: SealedLinks | None, org: uuid.UUID) -> str | None:
    """For a page that offers to report something: the organization's open link, if it has one."""
    link = _open_link(session, org) if links is not None else None
    return links.seal("employee_report", org, link.id) if links and link else None


class EmployeeReportLinkOut(BaseModel):
    url: str | None  # none while the organization has not opened one
    available: bool  # false when this installation cannot make links


class ReportDecisionOut(BaseModel):
    incident_id: uuid.UUID | None  # none: nothing more to do, and the note says why
    note: str
    decided_by: str | None  # none: someone who has left the organization
    decided_at: datetime


class EmployeeReportOut(BaseModel):
    id: uuid.UUID
    what: str
    noticed_at: datetime
    received_at: datetime
    name: str
    contact: str
    decision: ReportDecisionOut | None


class EmployeeReportsOut(BaseModel):
    link: EmployeeReportLinkOut
    waiting: int
    reports: list[EmployeeReportOut]  # waiting first, then the latest


def _links(request: Request) -> SealedLinks | None:
    return getattr(request.app.state, "sealed_links", None)


def _link_out(request: Request, session: Session, org: uuid.UUID) -> EmployeeReportLinkOut:
    links = _links(request)
    token = open_report_token(session, links, org)
    base = request.app.state.web_base_url
    # The fragment is never logged.
    url = f"{base}/report#token={token}" if token else None
    return EmployeeReportLinkOut(url=url, available=links is not None)


def waiting_reports(session: Session, org: uuid.UUID) -> list[tuple[uuid.UUID, datetime]]:
    """Those nobody has decided about, oldest first."""
    rows = session.execute(
        select(EmployeeReport.id, EmployeeReport.received_at)
        .outerjoin(
            EmployeeReportDecision,
            and_(
                EmployeeReportDecision.organization_id == org,
                EmployeeReportDecision.report_id == EmployeeReport.id,
            ),
        )
        .where(EmployeeReport.organization_id == org, EmployeeReportDecision.report_id.is_(None))
        .order_by(EmployeeReport.received_at, EmployeeReport.id)
    )
    return [(report_id, at) for report_id, at in rows]


def _reports(session: Session, org: uuid.UUID) -> list[EmployeeReportOut]:
    rows = session.execute(
        select(EmployeeReport, EmployeeReportDecision)
        .outerjoin(
            EmployeeReportDecision,
            and_(
                EmployeeReportDecision.organization_id == org,
                EmployeeReportDecision.report_id == EmployeeReport.id,
            ),
        )
        .where(EmployeeReport.organization_id == org)
        .order_by(
            EmployeeReportDecision.report_id.is_not(None),
            EmployeeReport.received_at.desc(),
            EmployeeReport.id,
        )
        .limit(SHOWN)
    ).all()
    emails = current_emails(session, {d.decided_by for _, d in rows if d is not None})
    return [
        EmployeeReportOut(
            id=report.id,
            what=report.what,
            noticed_at=report.noticed_at,
            received_at=report.received_at,
            name=report.name,
            contact=report.contact,
            decision=ReportDecisionOut(
                incident_id=decision.incident_id,
                note=decision.note,
                decided_by=emails.get(decision.decided_by),
                decided_at=decision.decided_at,
            )
            if decision
            else None,
        )
        for report, decision in rows
    ]


@router.get("")
def list_employee_reports(
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> EmployeeReportsOut:
    org = member.organization_id
    return EmployeeReportsOut(
        link=_link_out(request, session, org),
        waiting=len(waiting_reports(session, org)),
        reports=_reports(session, org),
    )


def _close_link(session: Session, member: Member) -> bool:
    closed = session.scalar(
        update(EmployeeReportLink)
        .where(
            EmployeeReportLink.organization_id == member.organization_id,
            EmployeeReportLink.closed_at.is_(None),
        )
        .values(closed_at=datetime.now(UTC), closed_by=member.user_id)
        .returning(EmployeeReportLink.id)
    )
    return closed is not None


def _audit(session: Session, member: Member, action: str, target: uuid.UUID) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"employee_report.{action}",
        target_type="employee_report",
        target_id=str(target),
        actor_user_id=member.user_id,
    )


@router.post("/link", status_code=201)
def open_employee_report_link(
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> EmployeeReportLinkOut:
    """The first one, or a new one in place of it: the earlier one stops working at once."""
    org = member.organization_id
    if _links(request) is None:
        raise _error(503, "compliance.links_unavailable")
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"report-link:{org}"))))
    _close_link(session, member)
    link = EmployeeReportLink(organization_id=org, created_by=member.user_id)
    session.add(link)
    session.flush()
    _audit(session, member, "link_opened", link.id)
    return _link_out(request, session, org)


@router.delete("/link", status_code=204)
def close_employee_report_link(
    member: Annotated[Member, Depends(require_role(Role.ADMIN))], session: DbSession
) -> None:
    if _close_link(session, member):
        _audit(session, member, "link_closed", member.organization_id)


# --- deciding -------------------------------------------------------------------------------


class ReportDismissalIn(BaseModel):
    note: str = Field(min_length=1, max_length=1000)

    @field_validator("note")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)


def _undecided(session: Session, org: uuid.UUID, report_id: uuid.UUID) -> None:
    """Two people at once cannot decide it twice. Reports are append-only for the application,
    so the lock is by name, not on the row."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"report:{report_id}"))))
    found = session.scalar(
        select(EmployeeReport.id).where(
            EmployeeReport.organization_id == org, EmployeeReport.id == report_id
        )
    )
    if found is None:
        raise _error(404, "compliance.report_not_found")
    decided = session.scalar(
        select(EmployeeReportDecision.report_id).where(
            EmployeeReportDecision.organization_id == org,
            EmployeeReportDecision.report_id == report_id,
        )
    )
    if decided is not None:
        raise _error(409, "compliance.report_decided")


@router.post("/{report_id}/incident", status_code=201)
def report_is_incident(
    report_id: uuid.UUID,
    body: IncidentIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> IncidentOut:
    org = member.organization_id
    _undecided(session, org, report_id)
    incident = record_incident(session, org, member.user_id, body)
    session.add(
        EmployeeReportDecision(
            organization_id=org,
            report_id=report_id,
            incident_id=incident.id,
            decided_by=member.user_id,
        )
    )
    session.flush()
    _audit(session, member, "became_incident", report_id)
    return incident


@router.post("/{report_id}/dismissal", status_code=201)
def dismiss_report(
    report_id: uuid.UUID,
    body: ReportDismissalIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> None:
    org = member.organization_id
    _undecided(session, org, report_id)
    session.add(
        EmployeeReportDecision(
            organization_id=org, report_id=report_id, note=body.note, decided_by=member.user_id
        )
    )
    session.flush()
    _audit(session, member, "dismissed", report_id)


# --- the public link ------------------------------------------------------------------------


class EmployeeReportLinkIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class EmployeeReportPage(BaseModel):
    lang: Language  # what the organization's employees read
    organization: str


class EmployeeReportIn(EmployeeReportLinkIn):
    what: str = Field(min_length=1, max_length=4000)
    noticed_at: datetime
    name: str = Field(default="", max_length=200)
    contact: str = Field(default="", max_length=320)

    @field_validator("what")
    @classmethod
    def tidy_text(cls, value: str) -> str:
        return filled_lines(value)

    @field_validator("name", "contact")
    @classmethod
    def tidy(cls, value: str) -> str:
        return collapse(value)

    @field_validator("noticed_at")
    @classmethod
    def past(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("the time needs a time zone")
        if value > datetime.now(UTC) + CLOCK_SKEW:
            raise ValueError("the time is in the future")
        if value < datetime.now(UTC) - OLDEST:
            raise ValueError("the time is too long ago")
        return value


class EmployeeReportReceived(BaseModel):
    received_at: datetime


def _enter(session: Session, links: SealedLinks | None, token: str) -> EmployeeReportLink:
    if links is None:
        raise _error(503, "compliance.links_unavailable")
    try:
        org, link_id = links.open("employee_report", token)
    except TokenError:
        raise _error(404, "compliance.report_link_invalid") from None
    enter_org_context(session, org, ContextReason.REPORT_LINK)
    link = _open_link(session, org)
    if link is None or link.id != link_id or is_stopped(session, org):
        raise _error(404, "compliance.report_link_invalid")
    return link


@public_router.post("/link")
@reads_up_to(PUBLIC_BODY_BYTES)
def read_report_link(
    body: EmployeeReportLinkIn, request: Request, session: DbSession
) -> EmployeeReportPage:
    link = _enter(session, _links(request), body.token)
    profile = organization_profile(session, link.organization_id)
    return EmployeeReportPage(lang=profile.locale, organization=profile.name)


@public_router.post("", status_code=201)
@reads_up_to(PUBLIC_BODY_BYTES)
def send_employee_report(
    body: EmployeeReportIn, request: Request, session: DbSession
) -> EmployeeReportReceived:
    link = _enter(session, _links(request), body.token)
    org = link.organization_id
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"report-link:{org}"))))
    recent = session.scalar(
        select(func.count()).where(
            EmployeeReport.organization_id == org,
            EmployeeReport.received_at > datetime.now(UTC) - timedelta(hours=1),
        )
    )
    if (recent or 0) >= MAX_AN_HOUR or len(waiting_reports(session, org)) >= MAX_WAITING:
        raise _error(409, "compliance.report_full")
    report = EmployeeReport(
        organization_id=org,
        link_id=link.id,
        what=body.what,
        noticed_at=body.noticed_at,
        name=body.name,
        contact=body.contact,
    )
    session.add(report)
    session.flush()
    session.refresh(report)
    event = record(
        session,
        organization_id=org,
        action=RECEIVED,
        target_type="employee_report",
        target_id=str(report.id),
    )
    queue_event(session, org, event, RECEIVED)
    return EmployeeReportReceived(received_at=report.received_at)
