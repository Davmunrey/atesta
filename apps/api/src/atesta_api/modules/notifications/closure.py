"""What owners are told when their organization closes (customer-experience spec, #719).

- **Started or cancelled by an owner:** `email_closure`, a job of that same request. A closure
  Grulla starts or cancels goes through the service notice outbox instead (service.py).
- **7 days and 1 day before the erasure:** `remind_closure`, in the daily job. A day without mail
  is caught up on the next one, and a closure that was cancelled reminds nobody.
- **After the erasure:** `send_certificate`, from the erasure command. The organization and its
  members are gone, so nothing is recorded: the caller drops each address once it is sent.

These are service notices: nobody can turn them off.
"""

import uuid
from datetime import datetime
from typing import Literal

from atesta_core.dates import local_day
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import (
    Certificate,
    OrganizationMetadata,
    Role,
    organization_metadata,
    organization_profile,
    recipients,
)
from atesta_api.modules.notifications.config import MailConfig, mail_config
from atesta_api.modules.notifications.kinds import Kind
from atesta_api.modules.notifications.mail import compose_to_outsider
from atesta_api.modules.notifications.send import deliver
from atesta_api.modules.notifications.service import SUPPORT_ADDRESS
from atesta_api.modules.notifications.texts import day, text
from atesta_api.platform.audit import AuditEvent

type Step = Literal["started", "cancelled", "week", "tomorrow"]
WEEK = 7  # days before the erasure
_STEPS: dict[str, Step] = {
    "organization.closure_requested": "started",
    "organization.closure_cancelled": "cancelled",
}


def email_closure(
    session: Session, org_id: uuid.UUID, event_id: uuid.UUID, *, now: datetime
) -> bool:
    """What an owner's own closure event says, in the organization's context, unless a later one
    has overtaken it. False when mail is down for somebody: call it again."""
    latest = session.execute(
        select(AuditEvent.id, AuditEvent.action)
        .where(AuditEvent.organization_id == org_id, AuditEvent.action.in_(_STEPS))
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id)
        .limit(1)
    ).one_or_none()
    org = organization_metadata(session, org_id)
    if org is None or latest is None or latest.id != event_id:
        return True
    return _send(session, org, _STEPS[latest.action], str(event_id), now)


def remind_closure(session: Session, org_id: uuid.UUID, *, now: datetime) -> None:
    org = organization_metadata(session, org_id)
    if org is None or org.closure_requested_at is None or org.erase_after is None:
        return
    left = (local_day(org.erase_after) - local_day(now)).days
    if 0 <= left <= WEEK:
        step: Step = "week" if left > 1 else "tomorrow"
        _send(session, org, step, org.closure_requested_at.isoformat(), now)


def _send(
    session: Session, org: OrganizationMetadata, step: Step, closure: str, now: datetime
) -> bool:
    config = mail_config()
    profile = organization_profile(session, org.id)
    erased = day(local_day(org.erase_after)) if org.erase_after else ""
    values = {"org": profile.name, "date": erased, "email": SUPPORT_ADDRESS}
    url = f"{config.web_base_url if config else ''}/app/settings?org={org.id}"
    lines = [text(f"closure.{step}.body", **values)]
    if step != "cancelled":
        origin = "by_atesta" if org.closure_origin == "operator" else "by_owner"
        lines.append(text(f"closure.{origin}", **values))
    done = True
    owners = recipients(session, org.id, frozenset({Role.OWNER}), even_shut_out=True)
    for person in owners:
        outcome = deliver(
            session,
            org.id,
            person,
            Kind.SERVICE_NOTICE,
            f"closure:{closure}:{step}",
            profile=profile,
            subject=text(f"closure.{step}.subject", **values),
            lines=[*lines, "", text("open", url=url)],
            today=local_day(now),
        )
        done = done and outcome != "queued"
    return done


def send_certificate(config: MailConfig, certificate: Certificate, recipient: str) -> None:
    """One owner's copy. Raises what the mailer raises: the address stays for the next run."""
    values = {
        "org": certificate.organization_name,
        "requested": day(local_day(certificate.closure_requested_at)),
        "erased": day(local_day(certificate.erased_at)),
        "confirmed": day(local_day(certificate.confirmed_at)),
        "rows": str(certificate.rows),
        "files": str(certificate.files),
        "receipt": str(certificate.receipt_id),
        "email": SUPPORT_ADDRESS,
    }
    facts = ("org", "requested", "erased", "confirmed", "rows", "files", "receipt")
    config.mailer.send(
        compose_to_outsider(
            to=recipient,
            sender=f"Grulla <{config.sender_address}>",
            subject=text("certificate.subject", **values),
            lines=[
                text("certificate.intro", **values),
                "",
                *(text(f"certificate.{fact}", **values) for fact in facts),
                "",
                text("certificate.backups", **values),
                text("certificate.keep", **values),
            ],
            why=text("certificate.why", **values),
        )
    )
