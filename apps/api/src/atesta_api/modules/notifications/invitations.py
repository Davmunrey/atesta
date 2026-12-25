"""Invitations by email (customer-experience spec, issue 716).

The email holds no secret: it leads to the sign-in page, and the invited address, verified there,
does the rest. It goes to somebody who never asked for it, so a name that reads as an address or a
link is left out, and identity limits how many an organization sends in a day.
"""

import re
import uuid
from datetime import datetime
from email.headerregistry import Address

from atesta_core.dates import local_day
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import (
    invitation_emailed,
    invitation_to_email,
    organization_profile,
)
from atesta_api.modules.notifications.config import mail_config
from atesta_api.modules.notifications.mail import compose_to_outsider
from atesta_api.modules.notifications.texts import day, text

INVITATION_TASK = "atesta:email_invitation"
_NAME_MAX = 80
_LINK = re.compile(r"[/@]|\w\.\w{2,}")


def plain_name(value: str) -> str | None:
    """A name to show to a stranger, or None when mail programs would turn it into a link."""
    name = " ".join(value.split())
    return None if _LINK.search(name) or len(name) > _NAME_MAX else name


def send_invitation(
    session: Session, organization_id: uuid.UUID, invitation_id: uuid.UUID, *, now: datetime
) -> bool:
    """Once per invitation; a mail error is raised, so the job tries again. False when there was
    nothing to send: no mail here, or revoked, accepted or already sent."""
    config = mail_config()
    found = invitation_to_email(session, organization_id, invitation_id)
    if config is None or found is None:
        return False
    profile = organization_profile(session, organization_id)
    locale = profile.locale
    org = plain_name(profile.name) or text(locale, "invitation.some_organization")
    # An email address names the inviter better than nothing, and it is theirs, verified.
    who = found.invited_by if "@" in found.invited_by else plain_name(found.invited_by)
    values = {"org": org, "who": who or text(locale, "invitation.somebody")}
    lines = [
        text(locale, "invitation.body", **values),
        text(locale, f"invitation.role.{found.role.value}"),
        "",
        text(locale, "invitation.how", email=found.to, url=f"{config.web_base_url}/app"),
        text(locale, "invitation.until", date=day(local_day(found.expires_at), locale)),
    ]
    config.mailer.send(
        compose_to_outsider(
            to=found.to,
            sender=str(Address(display_name="Atesta", addr_spec=config.sender_address)),
            subject=text(locale, "invitation.subject", org=org),
            lines=lines,
            why=text(locale, "invitation.why"),
        )
    )
    invitation_emailed(session, organization_id, invitation_id, now)
    return True
