"""The end of the trial, by email (customer-experience spec, #720): to owners and administrators,
3 days before and once it has ended. In the daily job, so a day without mail is caught up on the
next one; an extension moves both. Service notices: nobody can turn them off."""

import uuid
from datetime import datetime

from atesta_core.dates import local_day
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import (
    Role,
    is_suspended,
    organization_metadata,
    organization_profile,
    recipients,
    trial,
)
from atesta_api.modules.notifications.config import mail_config
from atesta_api.modules.notifications.kinds import Kind
from atesta_api.modules.notifications.send import deliver
from atesta_api.modules.notifications.service import SUPPORT_ADDRESS
from atesta_api.modules.notifications.texts import day, text

TELL_FOR = 7  # days: an end older than this is no news


def remind_trial(session: Session, org_id: uuid.UUID, *, now: datetime) -> None:
    """Nothing to an organization that is closing or suspended: it has its own notices."""
    found = trial(session, org_id, now=now)
    org = organization_metadata(session, org_id)
    if found is None or org is None or org.closure_requested_at or is_suspended(session, org_id):
        return
    left = (local_day(found.ends_at) - local_day(now)).days
    if not -TELL_FOR <= left <= 3:  # by the calendar: the job runs once a day, at 08:00
        return
    step = "ended" if found.ended else "ending"
    config = mail_config()
    profile = organization_profile(session, org_id)
    locale = profile.locale
    values = {
        "org": profile.name,
        "date": day(local_day(found.ends_at), locale),
        "email": SUPPORT_ADDRESS,
    }
    lines = [
        text(locale, f"trial.{step}.body", **values),
        "",
        text(locale, "trial.go_on", **values),
    ]
    if not found.extended:
        lines.append(text(locale, "trial.more_time", **values))
    lines.append(text(locale, "trial.nothing", **values))
    url = f"{config.web_base_url if config else ''}/app/org?org={org_id}"
    for person in recipients(session, org_id, frozenset({Role.OWNER, Role.ADMIN})):
        deliver(
            session,
            org_id,
            person,
            Kind.SERVICE_NOTICE,
            f"trial:{found.ends_at.isoformat()}:{step}",
            profile=profile,
            subject=text(locale, f"trial.{step}.subject", **values),
            lines=[*lines, "", text(locale, "open", url=url)],
            today=local_day(now),
        )
