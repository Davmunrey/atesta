"""Who a training is for: the people who work for the organization (employee-training spec).

They need no account. An administrator pastes the list; a name, a work email and a team are all
Grulla keeps. Someone who leaves is asked for nothing more, and what they completed stays.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import exists, func, select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import has_plan
from atesta_api.modules.compliance.models import (
    TrainingAcknowledgement,
    TrainingCampaign,
    TrainingPerson,
    TrainingRecipient,
)
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.identity.api import Member, Role, normalize_email, require_role
from atesta_api.modules.notifications.api import SealedLinks
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.queue import defer

router = APIRouter(prefix="/api/v1/orgs/{org_id}/training-people", tags=["compliance"])

MAX_PEOPLE = 1000
TRIAL_PEOPLE = 25  # without a plan: nobody uses a trial to write to strangers
MAIL_TASK = "atesta:email_training"  # the worker's namespaced name; a worker test pins it


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class PersonIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    # As an invitation: mail carries ASCII addresses only.
    email: str = Field(max_length=320, pattern=r"^\s*[!-?A-~]+@[!-?A-~]+\.[!-?A-~]+\s*$")
    team: str = Field(default="", max_length=100)

    @field_validator("full_name")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)

    @field_validator("email")
    @classmethod
    def fold(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("team")
    @classmethod
    def tidy_team(cls, value: str) -> str:
        return collapse(value)


class PeopleIn(BaseModel):
    people: list[PersonIn] = Field(min_length=1, max_length=MAX_PEOPLE)


class PersonOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    team: str
    added_at: datetime
    pending: int  # open trainings they have not completed


class PeopleOut(BaseModel):
    people: list[PersonOut]
    limit: int
    by_email: bool  # whether Grulla can write to them from here


class PeopleAdded(BaseModel):
    added: int
    updated: int  # already on the list: their name or team is now this one


def sealed_links(request: Request) -> SealedLinks | None:
    return getattr(request.app.state, "sealed_links", None)


def _limit(session: Session, org: uuid.UUID) -> int:
    return MAX_PEOPLE if has_plan(session, org) else TRIAL_PEOPLE


def lock_list(session: Session, org: uuid.UUID) -> None:
    """One change at a time to who is on the list and to what they are asked: two lists at once
    cannot pass the limit together, and nobody joins unseen by a training that is starting."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"training-people:{org}"))))


def queue_mail(session: Session, org: uuid.UUID, campaign_id: uuid.UUID) -> None:
    defer(
        session,
        MAIL_TASK,
        queue="notifications",
        organization_id=str(org),
        campaign_id=str(campaign_id),
    )


def address(session: Session, campaign: TrainingCampaign) -> int:
    """Put the training in the name of everyone it is for and does not have it yet."""
    org = campaign.organization_id
    people = select(TrainingPerson.id).where(
        TrainingPerson.organization_id == org,
        TrainingPerson.left_at.is_(None),
        ~exists().where(
            TrainingRecipient.organization_id == org,
            TrainingRecipient.campaign_id == campaign.id,
            TrainingRecipient.person_id == TrainingPerson.id,
        ),
    )
    if campaign.teams:
        people = people.where(TrainingPerson.team.in_(campaign.teams))
    rows = [
        {
            "id": uuid.uuid4(),
            "organization_id": org,
            "campaign_id": campaign.id,
            "person_id": person,
        }
        for person in session.scalars(people)
    ]
    if rows:
        session.execute(
            insert(TrainingRecipient)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["organization_id", "campaign_id", "person_id"])
        )
    return len(rows)


def running_campaigns(session: Session, org: uuid.UUID, today: date) -> list[TrainingCampaign]:
    """The ones addressed to people that still take answers."""
    return list(
        session.scalars(
            select(TrainingCampaign).where(
                TrainingCampaign.organization_id == org,
                TrainingCampaign.addressed,
                TrainingCampaign.closed_at.is_(None),
                TrainingCampaign.closes_on >= today,
            )
        )
    )


@router.get("")
def list_training_people(
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> PeopleOut:
    org = member.organization_id
    by_email = sealed_links(request) is not None
    done = exists().where(
        TrainingAcknowledgement.organization_id == org,
        TrainingAcknowledgement.campaign_id == TrainingRecipient.campaign_id,
        TrainingAcknowledgement.email == TrainingPerson.email,
        # Without mail nobody gets a link of their own, so the shared one is all there is.
        TrainingAcknowledgement.own_link if by_email else true(),
    )
    pending = dict(
        session.execute(
            select(TrainingRecipient.person_id, func.count())
            .join(TrainingCampaign, TrainingCampaign.id == TrainingRecipient.campaign_id)
            .join(TrainingPerson, TrainingPerson.id == TrainingRecipient.person_id)
            .where(
                TrainingRecipient.organization_id == org,
                TrainingCampaign.organization_id == org,
                TrainingPerson.organization_id == org,
                TrainingCampaign.closed_at.is_(None),
                ~done,
            )
            .group_by(TrainingRecipient.person_id)
        ).all()
    )
    rows = session.scalars(
        select(TrainingPerson)
        .where(TrainingPerson.organization_id == org, TrainingPerson.left_at.is_(None))
        .order_by(TrainingPerson.full_name, TrainingPerson.id)
    )
    return PeopleOut(
        people=[
            PersonOut(
                id=p.id,
                full_name=p.full_name,
                email=p.email,
                team=p.team,
                added_at=p.added_at,
                pending=pending.get(p.id, 0),
            )
            for p in rows
        ],
        limit=_limit(session, org),
        by_email=by_email,
    )


@router.post("", status_code=201)
def add_training_people(
    body: PeopleIn,
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> PeopleAdded:
    """Adds, or updates by email. Whoever joins gets the open trainings that are for them."""
    org = member.organization_id
    lock_list(session, org)
    wanted = {p.email: p for p in body.people}
    known = {
        p.email: p
        for p in session.scalars(
            select(TrainingPerson).where(TrainingPerson.organization_id == org)
        )
    }
    active = {email for email, p in known.items() if p.left_at is None}
    # Without a plan, whoever was ever on it counts: taking people off never makes room for more.
    counted = active if has_plan(session, org) else set(known)
    if len(counted | set(wanted)) > _limit(session, org):
        raise _error(409, "compliance.training_people_limit")
    updated = 0
    for email, person in wanted.items():
        row = known.get(email)
        if row is None:
            session.add(
                TrainingPerson(
                    organization_id=org,
                    full_name=person.full_name,
                    email=email,
                    team=person.team,
                    added_by=member.user_id,
                )
            )
            continue
        updated += email in active
        row.full_name, row.team, row.left_at = person.full_name, person.team, None
    session.flush()
    for campaign in running_campaigns(session, org, local_today()):
        if address(session, campaign) and sealed_links(request) is not None:
            queue_mail(session, org, campaign.id)
    added = len(wanted) - updated
    record(
        session,
        organization_id=org,
        action="training_people.added",
        target_type="organization",
        target_id=str(org),
        actor_user_id=member.user_id,
        metadata={"added": added, "updated": updated},
    )
    return PeopleAdded(added=added, updated=updated)


@router.delete("/{person_id}", status_code=204)
def remove_training_person(
    person_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> None:
    """They left: no more emails, and their links stop working."""
    org = member.organization_id
    left = session.scalar(
        update(TrainingPerson)
        .where(
            TrainingPerson.organization_id == org,
            TrainingPerson.id == person_id,
            TrainingPerson.left_at.is_(None),
        )
        .values(left_at=datetime.now(UTC))
        .returning(TrainingPerson.id)
    )
    if left is None:
        raise _error(404, "compliance.training_person_not_found")
    record(
        session,
        organization_id=org,
        action="training_people.removed",
        target_type="training_person",
        target_id=str(person_id),
        actor_user_id=member.user_id,
    )
