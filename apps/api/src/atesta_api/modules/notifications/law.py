"""One email per amendment nobody has reviewed (law-watch spec), from the daily job.

Compliance supplies the facts; the delivery's dedupe key makes each person get each one once.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from atesta_core.dates import local_day
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import Role, organization_profile, recipients
from atesta_api.modules.notifications.config import mail_config
from atesta_api.modules.notifications.kinds import Kind
from atesta_api.modules.notifications.send import deliver
from atesta_api.modules.notifications.texts import day, text


@dataclass(frozen=True, slots=True)
class LawNotice:
    id: uuid.UUID
    act: str  # official titles, always in the language they were published in
    amended_by: str
    published_on: date


def law_key(change: uuid.UUID) -> str:
    return f"law:{change}"


def send_law_notices(
    session: Session, organization_id: uuid.UUID, notices: Sequence[LawNotice], *, now: datetime
) -> None:
    if not notices:
        return
    profile = organization_profile(session, organization_id)
    locale = profile.locale
    config = mail_config()
    url = (config.web_base_url if config else "") + f"/app/law-changes?org={organization_id}"
    people = recipients(session, organization_id, frozenset({Role.OWNER, Role.ADMIN}))
    for notice in notices:
        lines = [
            text(locale, "law_change.body", org=profile.name, act=notice.act),
            "",
            text(
                locale,
                "law_change.amended_by",
                title=notice.amended_by,
                date=day(notice.published_on, locale),
            ),
            "",
            text(locale, "law_change.limits"),
            "",
            text(locale, "open", url=url),
        ]
        for person in people:
            deliver(
                session,
                organization_id,
                person,
                Kind.LAW_CHANGE,
                law_key(notice.id),
                profile=profile,
                subject=text(locale, "law_change.subject"),
                lines=lines,
                today=local_day(now),
            )
