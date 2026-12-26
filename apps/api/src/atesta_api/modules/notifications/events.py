"""Immediate notices from audit events (notifications spec PR 2; issue 386).

Connections, scanning, compliance and the worker's malware results (evidence-malware-scanning spec)
call queue_event in the transaction that records the event, so the job exists only if the event
does.
The job reads the event back by id: job arguments hold ids only (ADR-012 amendment 2).
"""

import uuid
from datetime import UTC, datetime

from atesta_core.dates import local_day
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import Role, organization_profile, recipients
from atesta_api.modules.notifications.config import mail_config
from atesta_api.modules.notifications.deliveries import defer_retry, retry_in
from atesta_api.modules.notifications.kinds import Kind
from atesta_api.modules.notifications.send import deliver
from atesta_api.modules.notifications.texts import provider, text, text_in
from atesta_api.platform.audit import AuditEvent
from atesta_api.platform.i18n import Language
from atesta_api.platform.queue import defer

TASK = "atesta:notify_event"
QUEUE = "notifications"
CONNECTION_ALERTS = {"connection.revoked": "revoked", "connection.over_privileged": "extra"}
SCAN_PROBLEMS = frozenset({"scan.failed", "scan.blocked"})
CONTROLS_WORSENED = "scan.controls_worsened"
EVIDENCE_MALWARE = "evidence.file_malware_found"
WEBHOOK_PAUSED = "webhook.paused"  # a connection alert: Atesta stopped telling another system
AUDITOR_QUESTION = "audit_question.asked"
EMPLOYEE_REPORT = "employee_report.received"
CHAT_PAUSED = "chat.paused"  # the same, for a Slack or Teams channel
CHAT_NAMES = {"slack": "Slack", "teams": "Microsoft Teams"}
# Someone gave this work to another person, whom the event names (work-plan spec).
WORK_ASSIGNED = frozenset(
    {
        "corrective_action.created",
        "corrective_action.planned",
        "requirement.assigned",
        "record.owner_set",
    }
)
NOTIFIABLE = (
    frozenset(CONNECTION_ALERTS)
    | SCAN_PROBLEMS
    | WORK_ASSIGNED
    | {EVIDENCE_MALWARE, WEBHOOK_PAUSED, CHAT_PAUSED, CONTROLS_WORSENED, AUDITOR_QUESTION}
    | {EMPLOYEE_REPORT}
)
OWNERS_AND_ADMINS = frozenset({Role.OWNER, Role.ADMIN})
CONTRIBUTORS = OWNERS_AND_ADMINS | {Role.MEMBER}


def queue_event(
    session: Session, organization_id: uuid.UUID, event_id: uuid.UUID, action: str
) -> None:
    """Defer notify_event for an action that notifies; any other action is ignored."""
    if action in NOTIFIABLE:
        defer(
            session,
            TASK,
            queue=QUEUE,
            organization_id=str(organization_id),
            event_id=str(event_id),
        )


def handle_event(
    session: Session, organization_id: uuid.UUID, event_id: uuid.UUID, *, now: datetime
) -> None:
    """The notify_event job: one notice per owner and admin, or only to the person who was given
    work, at most once. While mail is down it defers itself again for whoever still misses it."""
    event = session.scalar(
        select(AuditEvent).where(
            AuditEvent.organization_id == organization_id, AuditEvent.id == event_id
        )
    )
    if event is None or event.action not in NOTIFIABLE:
        return
    details = event.details or {}
    profile = organization_profile(session, organization_id)
    language: Language = "en"
    base = f"/app/connections?org={organization_id}"
    only: str | None = None  # the one person it is for
    if event.action in CONNECTION_ALERTS:
        kind, key = Kind.CONNECTION_ALERT, f"event:{event.id}"
        reason = CONNECTION_ALERTS[event.action]
        link = f"{base}&connection={event.target_id}"
        subject = text(f"connection_alert.{reason}.subject")
        body = text(
            f"connection_alert.{reason}.body",
            org=profile.name,
            provider=provider(details.get("provider")),
        )
    elif event.action == EVIDENCE_MALWARE:  # no file name or title: rule 2
        kind, key = Kind.EVIDENCE_MALWARE, f"event:{event.id}"
        link = f"/app/activity?org={organization_id}"
        subject = text("evidence_malware.subject")
        body = text("evidence_malware.body", org=profile.name)
    elif event.action == WEBHOOK_PAUSED:
        kind, key = Kind.CONNECTION_ALERT, f"event:{event.id}"
        link = f"/app/integrations?org={organization_id}"
        subject = text("connection_alert.webhook.subject")
        body = text(
            "connection_alert.webhook.body",
            org=profile.name,
            host=str(details.get("host")),
        )
    elif event.action in WORK_ASSIGNED:  # one a day however much they are given, without titles
        only = str(details.get("assigned_to"))
        day = local_day(event.occurred_at)
        kind, key = Kind.WORK_ASSIGNED, f"work_assigned:{day.isoformat()}"
        link = f"/app/plan?org={organization_id}"  # it lists all of it, however far its date
        language = profile.locale  # the one an employee gets: in what the organization speaks
        subject = text_in(language, "work_assigned.subject")
        body = text_in(language, "work_assigned.body", org=profile.name)
    elif event.action == AUDITOR_QUESTION:  # one a day however many they ask, without the text
        day = local_day(event.occurred_at)
        kind, key = Kind.AUDITOR_QUESTION, f"auditor_question:{day.isoformat()}"
        link = f"/app/audit-questions?org={organization_id}"
        subject = text("auditor_question.subject")
        body = text("auditor_question.body", org=profile.name)
    elif event.action == EMPLOYEE_REPORT:  # one an hour however many come, without the text
        kind = Kind.EMPLOYEE_REPORT
        key = f"employee_report:{event.occurred_at.astimezone(UTC):%Y-%m-%dT%H}"
        link = f"/app/incidents?org={organization_id}"
        subject = text("employee_report.subject")
        body = text("employee_report.body", org=profile.name)
    elif event.action == CONTROLS_WORSENED:  # a count, never which ones: it says where to attack
        kind, key = Kind.CONTROL_WORSENED, f"event:{event.id}"
        link = f"/app/org?org={organization_id}"
        many = "one" if details.get("controls") == 1 else "many"
        subject = text("control_worsened.subject")
        body = text(
            f"control_worsened.body.{many}",
            org=profile.name,
            provider=provider(details.get("provider")),
            count=str(details.get("controls")),
        )
    elif event.action == CHAT_PAUSED:
        kind, key = Kind.CONNECTION_ALERT, f"event:{event.id}"
        link = f"/app/integrations?org={organization_id}"
        platform = CHAT_NAMES.get(str(details.get("platform")), "")
        subject = text("connection_alert.chat.subject", platform=platform)
        body = text("connection_alert.chat.body", org=profile.name, platform=platform)
    else:
        if details.get("trigger") == "activation":
            return  # the admin is on the connections page, verifying
        connection = str(details.get("connection_id") or event.target_id)
        day = local_day(event.occurred_at)  # the event's day, so a retry keeps its key
        kind, key = Kind.SCAN_PROBLEM, f"scan:{connection}:{day.isoformat()}"
        link = base
        subject = text("scan_problem.subject")
        body = text(
            "scan_problem.body",
            org=profile.name,
            provider=provider(details.get("provider")),
        )
    url = _url(link)
    people = recipients(session, organization_id, CONTRIBUTORS if only else OWNERS_AND_ADMINS)
    for person in people:
        if only and str(person.user_id) != only:
            continue
        deliver(
            session,
            organization_id,
            person,
            kind,
            key,
            profile=profile,
            subject=subject,
            lines=[body, "", text_in(language, "open", url=url)],
            today=local_day(now),
            language=language,
        )
    wait = retry_in(session, organization_id, kind, {key}, now=now)
    if wait is not None:
        org = str(organization_id)
        defer_retry(session, TASK, wait, organization_id=org, event_id=str(event_id))


def _url(path: str) -> str:
    config = mail_config()
    return (config.web_base_url if config else "") + path
