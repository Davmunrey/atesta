"""Deliver one notice to one person (notifications spec; issue 386).

Claim the delivery first, so a retried job never sends twice. A notice that mail could not take
(throttled or down) stays queued for a later job. After the claim, apply the person's choice,
compose and send. Nothing here logs an address, a token or a
body (rule 2): a failure is logged by type only.
"""

import logging
import random
import time
import uuid
from datetime import UTC, date, datetime
from email.headerregistry import Address

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import OrganizationProfile, Recipient, is_stopped
from atesta_api.modules.notifications.config import mail_config
from atesta_api.modules.notifications.deliveries import claim_delivery, give_up_after
from atesta_api.modules.notifications.kinds import OPTIONAL, SERVICE, UNTIL_DONE, Kind
from atesta_api.modules.notifications.mail import MailSendError, UnsubscribeLinks, compose
from atesta_api.modules.notifications.models import NotificationDelivery, NotificationPreference
from atesta_api.platform.i18n import Language

SEND_ATTEMPTS = 5  # waits of 1, 2, 4 and 8 seconds, plus up to a second each
_log = logging.getLogger("atesta.notifications")


def enabled(session: Session, organization_id: uuid.UUID, user_id: uuid.UUID, kind: Kind) -> bool:
    if kind not in OPTIONAL:
        return True
    stored = session.scalar(
        select(NotificationPreference.enabled).where(
            NotificationPreference.organization_id == organization_id,
            NotificationPreference.user_id == user_id,
            NotificationPreference.kind == kind.value,
        )
    )
    return True if stored is None else bool(stored)


def _finish(
    session: Session,
    organization_id: uuid.UUID,
    delivery_id: uuid.UUID,
    status: str,
    message_id: str | None = None,
) -> str:
    session.execute(
        update(NotificationDelivery)
        .where(
            NotificationDelivery.organization_id == organization_id,
            NotificationDelivery.id == delivery_id,
        )
        .values(
            status=status,
            provider_message_id=message_id,
            sent_at=datetime.now(UTC) if status == "sent" else None,
        )
    )
    return status


def _too_old(
    session: Session, organization_id: uuid.UUID, delivery_id: uuid.UUID, kind: Kind
) -> bool:
    created = session.scalar(
        select(NotificationDelivery.created_at).where(
            NotificationDelivery.organization_id == organization_id,
            NotificationDelivery.id == delivery_id,
        )
    )
    return created is not None and datetime.now(UTC) - created > give_up_after(kind)


def sender(profile: OrganizationProfile, address: str) -> str:
    """ "Atesta · <organization>": quoted as RFC 5322 needs, so a name cannot break the header."""
    return str(Address(display_name=f"Grulla · {profile.name}", addr_spec=address))


def deliver(  # noqa: PLR0913 - one notice: who, what, where and its words
    session: Session,
    organization_id: uuid.UUID,
    recipient: Recipient,
    kind: Kind,
    dedupe_key: str,
    *,
    profile: OrganizationProfile,
    subject: str,
    lines: list[str],
    today: date,
    language: Language = "en",
) -> str:
    """`sent`, `suppressed`, `failed`, `queued` when mail was down and a later job must try again,
    or `duplicate` when this one already ended.

    Nothing goes to a suspended or paused organization but a service notice (operator-portal and
    customer-experience specs), and nothing is claimed, so a notice still due once it is back can
    go then."""
    if kind not in SERVICE and is_stopped(session, organization_id):
        return "suppressed"
    claim = claim_delivery(session, organization_id, recipient.user_id, kind, dedupe_key)
    if claim is None:
        return "duplicate"
    delivery = claim.id
    config = mail_config()
    optional = kind in OPTIONAL
    if not enabled(session, organization_id, recipient.user_id, kind):
        return _finish(session, organization_id, delivery, "suppressed")
    if config is None or (optional and config.tokens is None):
        return _finish(session, organization_id, delivery, "suppressed")
    links = None
    if optional and config.tokens is not None:
        token = config.tokens.issue(organization_id, recipient.user_id, kind, today=today)
        links = UnsubscribeLinks.for_token(config.web_base_url, token)
    message = compose(
        to=recipient.email,
        sender=sender(profile, config.sender_address),
        kind=kind,
        subject=subject,
        lines=lines,
        unsubscribe=links,
        prepared_with=profile.prepared_with,
        language=language,
    )
    outage = False  # the last error is one that a later attempt may not meet
    # Mail was down the last time: one attempt tells whether it is back, and the worker moves on.
    attempts = 1 if claim.again else SEND_ATTEMPTS
    for attempt in range(1, attempts + 1):
        try:
            message_id = config.mailer.send(message)
        except Exception as error:  # noqa: BLE001 - any provider error; logged by type, never content
            reason = error.code if isinstance(error, MailSendError) else type(error).__name__
            _log.warning(
                "notification send failed: kind=%s attempt=%d error=%s", kind.value, attempt, reason
            )
            outage = isinstance(error, MailSendError) and error.retry
            if isinstance(error, MailSendError) and not error.retry:
                break
            if attempt < attempts:
                time.sleep(2 ** (attempt - 1) + random.random())  # noqa: S311 - spreads retries
            continue
        return _finish(session, organization_id, delivery, "sent", message_id)
    if outage and (kind in UNTIL_DONE or not _too_old(session, organization_id, delivery, kind)):
        return "queued"
    return _finish(session, organization_id, delivery, "failed")
