"""What became of the accounts that an access review decided to remove (recorded-routines spec,
issue 815). Atesta removes nothing in the customer's systems (rule 1): it keeps what a person
recorded, and asks until every account has a record or is gone from the system (removal_checks.py).
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import ColumnElement, Select, Subquery, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import (
    AccessRemoval,
    AccessReviewDecision,
    AccessReviewEntry,
)
from atesta_api.modules.compliance.text import filled
from atesta_api.modules.evidence.api import refuse_credential_link
from atesta_api.platform.clock import local_today

# An older review keeps its records and still takes them, but no longer asks: the dossier does not
# show it either.
ASKED_FOR = timedelta(days=365)

type RemovalOutcome = Literal["removed", "kept"]


class RemovalIn(BaseModel):
    """One record for one or more accounts: often one person removes several at once."""

    entry_ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)
    outcome: RemovalOutcome
    done_on: date  # when it was removed, or when it was decided to keep it
    note: str = Field(min_length=1, max_length=1000)  # how it was checked, or why it stays
    reference_url: str | None = Field(
        default=None, min_length=9, max_length=2000, pattern=r"^https://\S+$"
    )

    @field_validator("entry_ids")
    @classmethod
    def each_once(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        return list(dict.fromkeys(value))

    @field_validator("done_on")
    @classmethod
    def not_ahead(cls, value: date) -> date:
        if value > local_today():
            raise ValueError("done_on cannot be in the future")
        return value

    @field_validator("note")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)

    @field_validator("reference_url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        return None if value is None else refuse_credential_link(value)


class RemovalOut(BaseModel):
    outcome: RemovalOutcome
    done_on: date
    note: str
    reference_url: str | None
    recorded_by: uuid.UUID
    recorded_at: datetime


def latest_decisions(org: uuid.UUID, *entries: ColumnElement[bool]) -> Subquery:
    """The latest decision of each entry that `entries` selects."""
    return (
        select(AccessReviewDecision)
        .join(AccessReviewEntry, AccessReviewEntry.id == AccessReviewDecision.entry_id)
        .where(
            AccessReviewDecision.organization_id == org,
            AccessReviewEntry.organization_id == org,
            *entries,
        )
        .ext(distinct_on(AccessReviewDecision.entry_id))
        .order_by(
            AccessReviewDecision.entry_id,
            AccessReviewDecision.decided_at.desc(),
            AccessReviewDecision.id.desc(),
        )
        .subquery()
    )


def latest_removals(org: uuid.UUID) -> Select[AccessRemoval]:
    """The latest record of each account."""
    return (
        select(AccessRemoval)
        .where(AccessRemoval.organization_id == org)
        .ext(distinct_on(AccessRemoval.entry_id))
        .order_by(AccessRemoval.entry_id, AccessRemoval.recorded_at.desc(), AccessRemoval.id.desc())
    )


def removals_of(
    session: Session, org: uuid.UUID, review_id: uuid.UUID
) -> dict[uuid.UUID, RemovalOut]:
    """By entry, the ones of one review."""
    of_review = select(AccessReviewEntry.id).where(
        AccessReviewEntry.organization_id == org, AccessReviewEntry.review_id == review_id
    )
    rows = session.scalars(latest_removals(org).where(AccessRemoval.entry_id.in_(of_review)))
    return {r.entry_id: RemovalOut.model_validate(r, from_attributes=True) for r in rows}


def record_removals(session: Session, org: uuid.UUID, author: uuid.UUID, body: RemovalIn) -> None:
    session.add_all(
        AccessRemoval(
            organization_id=org,
            entry_id=entry,
            outcome=body.outcome,
            done_on=body.done_on,
            note=body.note,
            reference_url=body.reference_url,
            recorded_by=author,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last one counts
        )
        for entry in body.entry_ids
    )
    session.flush()
