"""Training emails to employees (employee-training spec).

They go to people without an account, whom an administrator put on the list, in the language the
organization speaks to its employees. A name that a mail program would turn into a link is left
out, as in an invitation: nobody uses Grulla to send strangers a link of their own.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from email.headerregistry import Address

from atesta_api.modules.identity.api import OrganizationProfile
from atesta_api.modules.notifications.config import mail_config
from atesta_api.modules.notifications.invitations import plain_name
from atesta_api.modules.notifications.mail import compose_to_outsider
from atesta_api.modules.notifications.texts import text_in


@dataclass(frozen=True, slots=True)
class TrainingMail:
    recipient_id: uuid.UUID  # the row its own link names
    to: str
    title: str
    closes_on: date
    minutes: int  # 0 when the organization's own material says nothing
    reminder: bool


def _day(value: date, language: str) -> str:
    """Numbers in Spanish, where a month's name has its own words; as elsewhere in English."""
    return f"{value:%d/%m/%Y}" if language == "es" else f"{value.day} {value:%B %Y}"


def send_training(
    organization_id: uuid.UUID, profile: OrganizationProfile, mail: TrainingMail
) -> bool:
    """False when no mail is configured here. A mail error is raised and says nothing of whom."""
    config = mail_config()
    if config is None or config.links is None:
        return False
    language = profile.locale

    def say(key: str, **values: str) -> str:
        return text_in(language, f"training.{key}", **values)

    org = plain_name(profile.name) or say("your_organization")
    token = config.links.seal("training", organization_id, mail.recipient_id)
    lines = [
        say("again" if mail.reminder else "body", org=org),
        "",
        *([mail.title] if plain_name(mail.title) else []),
        *([say("minutes", minutes=str(mail.minutes))] if mail.minutes else []),
        say("until", date=_day(mail.closes_on, language)),
        "",
        say("open", url=f"{config.web_base_url}/training#token={token}"),
        say("own_link"),
    ]
    config.mailer.send(
        compose_to_outsider(
            to=mail.to,
            sender=str(Address(display_name="Grulla", addr_spec=config.sender_address)),
            subject=say("subject_again" if mail.reminder else "subject", org=org),
            lines=lines,
            why=say("why", org=org),
        )
    )
    return True
