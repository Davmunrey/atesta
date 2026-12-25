"""The delivery log: one row per person, type and dedupe key (notifications spec, PR 1).

A row committed as `queued` is an email that mail could not take yet: a later job claims it again
and tries, until `give_up_after`. Every other outcome is final.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from atesta_api.modules.notifications.kinds import Kind
from atesta_api.modules.notifications.models import NotificationDelivery
from atesta_api.platform.queue import defer

GIVE_UP_AFTER = timedelta(hours=24)
MONTHLY_GIVE_UP = timedelta(days=3)  # the report is owed until the third day of the month
FIRST_RETRY = timedelta(minutes=5)
LONGEST_WAIT = timedelta(hours=4)


def give_up_after(kind: Kind) -> timedelta:
    return MONTHLY_GIVE_UP if kind == Kind.MONTHLY_REPORT else GIVE_UP_AFTER


@dataclass(frozen=True, slots=True)
class Claim:
    id: uuid.UUID
    again: bool  # an earlier job already tried: mail was down then


def claim_delivery(
    session: Session, organization_id: uuid.UUID, user_id: uuid.UUID, kind: Kind, dedupe_key: str
) -> Claim | None:
    """The delivery to send, new or still queued; None when this one already ended.

    A job writes its rows and their outcome in one transaction, so no other job ever sees a row
    it has not finished with: a concurrent claim waits here and then reads the outcome."""
    statement = (
        pg_insert(NotificationDelivery)
        .values(
            organization_id=organization_id,
            user_id=user_id,
            kind=kind.value,
            dedupe_key=dedupe_key,
        )
        .on_conflict_do_update(
            index_elements=["organization_id", "user_id", "kind", "dedupe_key"],
            set_={"status": "queued"},
            where=NotificationDelivery.status == "queued",
        )
        # created_at is the start of the transaction that inserted the row: this one, or an earlier.
        .returning(NotificationDelivery.id, NotificationDelivery.created_at < func.now())
    )
    row = session.execute(statement).one_or_none()
    return None if row is None else Claim(row[0], again=row[1])


def retry_in(
    session: Session,
    organization_id: uuid.UUID,
    kind: Kind,
    keys: set[str],
    *,
    now: datetime,
    longest: timedelta = LONGEST_WAIT,
) -> timedelta | None:
    """How long to wait before trying the queued ones again; None when none is left.

    The wait equals the age of the oldest, so it doubles: 5, 10, 20 minutes, up to `longest`."""
    oldest = session.scalar(
        select(func.min(NotificationDelivery.created_at)).where(
            NotificationDelivery.organization_id == organization_id,
            NotificationDelivery.kind == kind.value,
            NotificationDelivery.dedupe_key.in_(keys),
            NotificationDelivery.status == "queued",
            NotificationDelivery.created_at
            > now - give_up_after(kind),  # someone who left stays queued
        )
    )
    if oldest is None:
        return None
    return min(max(now - oldest, FIRST_RETRY), longest)


def defer_retry(session: Session, task: str, wait: timedelta, **ids: str) -> None:
    """The same job again after `wait`; one retry at a time waits per job."""
    lock = f"retry:{task}:{':'.join(ids[k] for k in sorted(ids))}"
    try:
        with session.begin_nested():  # a refused insert must not abort the caller's transaction
            defer(
                session,
                task,
                queue="notifications",
                queueing_lock=lock,
                schedule_in_seconds=int(wait.total_seconds()),
                priority=0,
                **ids,
            )
    except AlreadyEnqueued:
        return
