"""Who is owed a training email, and sending it (employee-training spec).

A first email to everyone a training is for, and a reminder each week or month to whoever has not
completed it. Each is sent in a transaction of its own that marks it, so a job that is retried
writes only to those still missing it. No address, name or title is logged (rule 2).
"""

import logging
import uuid
from datetime import datetime, time, timedelta

from atesta_core.dates import MADRID, local_day
from sqlalchemy import ColumnElement, exists, func, or_, select, true
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import has_plan
from atesta_api.modules.compliance.models import (
    TrainingAcknowledgement,
    TrainingCampaign,
    TrainingPerson,
    TrainingRecipient,
)
from atesta_api.modules.compliance.training_catalog import training_guides
from atesta_api.modules.compliance.training_people import (
    TRIAL_PEOPLE,
    queue_mail,
    running_campaigns,
)
from atesta_api.modules.identity.api import may_write_to_outsiders, organization_profile
from atesta_api.modules.notifications.api import (
    MailSendError,
    TrainingMail,
    mail_config,
    send_training,
)

log = logging.getLogger(__name__)

# What SES says of one message or address, or an answer that was lost (it may have been sent). Any
# other refusal is about the account: nobody got anything, so nothing is written down.
ABOUT_ONE = {
    "MessageRejected",
    "BadRequestException",
    "ReadTimeoutError",
    "ConnectionClosedError",
}
# Emails to people without an account, for one organization in a day: nobody uses Grulla to write to
# strangers. The rest wait for the next day's job.
MAILS_A_DAY = 2000
TRIAL_MAILS_A_DAY = TRIAL_PEOPLE
# An hour short of the days: the daily job runs at the same hour, never at the same second.
EVERY = {
    "weekly": timedelta(days=7) - timedelta(hours=1),
    "monthly": timedelta(days=30) - timedelta(hours=1),
}


def _owed(
    session: Session, campaign: TrainingCampaign, now: datetime, only: uuid.UUID | None = None
) -> list[uuid.UUID]:
    """The recipients with nothing sent yet, or a reminder due, who have not completed it."""
    org = campaign.organization_id
    due: ColumnElement[bool] = TrainingRecipient.mailed_at.is_(None)
    if campaign.remind in EVERY:
        due = or_(due, TrainingRecipient.mailed_at <= now - EVERY[campaign.remind])
    one = TrainingRecipient.id == only if only is not None else true()
    return list(
        session.scalars(
            select(TrainingRecipient.id)
            .join(TrainingPerson, TrainingPerson.id == TrainingRecipient.person_id)
            .where(
                TrainingRecipient.organization_id == org,
                TrainingPerson.organization_id == org,
                TrainingRecipient.campaign_id == campaign.id,
                TrainingPerson.left_at.is_(None),
                due,
                one,
                ~exists().where(
                    TrainingAcknowledgement.organization_id == org,
                    TrainingAcknowledgement.campaign_id == campaign.id,
                    TrainingAcknowledgement.email == TrainingPerson.email,
                    TrainingAcknowledgement.own_link,
                ),
            )
            .order_by(TrainingRecipient.added_at, TrainingRecipient.id)
        )
    )


def _can_send(session: Session, org: uuid.UUID) -> bool:
    config = mail_config()
    return config is not None and config.links is not None and may_write_to_outsiders(session, org)


def _left_today(session: Session, org: uuid.UUID, now: datetime) -> int:
    """How many more emails fit in the day. Nobody is written to twice in one, so the people last
    written to today are the emails sent today."""
    midnight = datetime.combine(local_day(now), time(), MADRID)
    sent = session.scalar(
        select(func.count()).where(
            TrainingRecipient.organization_id == org, TrainingRecipient.mailed_at >= midnight
        )
    )
    limit = MAILS_A_DAY if has_plan(session, org) else TRIAL_MAILS_A_DAY
    return max(0, limit - (sent or 0))


def owed_training_mail(
    session: Session, org: uuid.UUID, campaign_id: uuid.UUID, *, now: datetime
) -> list[uuid.UUID]:
    if not _can_send(session, org):
        return []
    running = running_campaigns(session, org, local_day(now))
    owed = [r for c in running if c.id == campaign_id for r in _owed(session, c, now)]
    return owed[: _left_today(session, org, now)]


def queue_training_reminders(session: Session, org: uuid.UUID, *, now: datetime) -> None:
    """From the daily job: one job for each training that owes somebody an email."""
    if _can_send(session, org):
        for campaign in running_campaigns(session, org, local_day(now)):
            if _owed(session, campaign, now):
                queue_mail(session, org, campaign.id)


def mail_training(
    session: Session, org: uuid.UUID, recipient_id: uuid.UUID, *, now: datetime
) -> bool:
    """One email, decided again with the row locked: another job may have sent it meanwhile."""
    recipient = session.scalar(
        select(TrainingRecipient)
        .where(TrainingRecipient.organization_id == org, TrainingRecipient.id == recipient_id)
        .with_for_update()
    )
    if recipient is None or not _can_send(session, org):
        return False
    running = running_campaigns(session, org, local_day(now))
    campaign = next((c for c in running if c.id == recipient.campaign_id), None)
    if campaign is None or not _owed(session, campaign, now, recipient_id):
        return False
    # One email at a time for the organization: two trainings cannot pass the day's limit together.
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"training-mail:{org}"))))
    if not _left_today(session, org, now):
        return False
    person = session.scalars(
        select(TrainingPerson).where(
            TrainingPerson.organization_id == org, TrainingPerson.id == recipient.person_id
        )
    ).one()
    guides = training_guides()
    mail = TrainingMail(
        recipient_id=recipient.id,
        to=person.email,
        title=campaign.title,
        closes_on=campaign.closes_on,
        minutes=sum(guides[k].minutes for k in campaign.guides if k in guides),
        reminder=recipient.mails > 0,
    )
    try:
        sent = send_training(org, organization_profile(session, org), mail)
    except MailSendError as problem:
        if problem.retry or problem.code not in ABOUT_ONE:
            raise
        # The answer was lost or the address refused: written down as sent, so that nobody gets it
        # twice and one bad address does not stop the rest. A reminder tries it again.
        log.warning("training mail not confirmed: %s", problem.code)
        sent = True
    if not sent:
        return False
    recipient.mails += 1
    recipient.mailed_at = now
    return True
