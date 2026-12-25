"""Trainings (recorded-routines spec, part B; employee-training spec).

A training is Grulla's guides with their questions, policies written in Grulla, a link to the
organization's own material, or several of them. People complete it without an account, through the
shared secret link or through their own.

The token travels in the URL fragment and the request body, never in a query string. The shared
link's is kept as its SHA-256, and its campaign is read through the named policy
training_token_read (ADR-012 amendment 4). A person's own is sealed and stored nowhere: it names
their row, which says whether it still works (amendment 20). Both then write in the organization's
context.
"""

import secrets
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal, NamedTuple, cast

from atesta_core.dates import local_day
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import and_, distinct, exists, func, or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from atesta_api.modules.compliance.employee_reports import open_report_token
from atesta_api.modules.compliance.models import (
    PolicyText,
    TrainingAcknowledgement,
    TrainingAttempt,
    TrainingCampaign,
    TrainingPerson,
    TrainingRecipient,
)
from atesta_api.modules.compliance.policies import active_policies, latest_approvals
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.compliance.training_catalog import (
    GuideExample,
    TrainingGuide,
    training_guides,
)
from atesta_api.modules.compliance.training_people import (
    address,
    lock_list,
    queue_mail,
    sealed_links,
)
from atesta_api.modules.evidence.api import record_attestation, refuse_credential_link
from atesta_api.modules.identity.api import (
    ContextReason,
    Member,
    QueryFreeRoute,
    Role,
    enter_org_context,
    enter_training_link_context,
    is_stopped,
    normalize_email,
    organization_profile,
    outgoing_language,
    require_member,
    require_role,
    signer,
    token_hash,
)
from atesta_api.modules.notifications.api import SealedLinks, TokenError
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language, words
from atesta_api.platform.limits import PUBLIC_BODY_BYTES, reads_up_to

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])
public_router = APIRouter(
    prefix="/api/v1/training", tags=["compliance"], route_class=QueryFreeRoute
)

TRAINING_CONTROL = "ctl.people_awareness"
MAX_ACKNOWLEDGEMENTS = 1000  # through the shared link; the list limits the others
MAX_OPEN = timedelta(days=366)  # how long a training may write to people
PASS_PERCENT = 75
MAX_ATTEMPTS = 20  # of one person at one training
MAX_CAMPAIGN_ATTEMPTS = 10_000  # by everyone together: the shared link is open to whoever has it
_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


type Remind = Literal["never", "weekly", "monthly"]


class _TitleAndClose(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    closes_on: date

    @field_validator("title")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)

    @field_validator("closes_on")
    @classmethod
    def not_past(cls, value: date) -> date:
        if value < local_today():
            raise ValueError("the closing date has passed")
        return value


# What an API key starts: a link to material (api-keys-v2 spec).
class CampaignIn(_TitleAndClose):
    material_url: str = Field(min_length=9, max_length=2000, pattern=r"^https://\S+$")

    @field_validator("material_url")
    @classmethod
    def no_credential_link(cls, value: str) -> str:
        """Closing the campaign copies it into append-only evidence (rule 2, #256)."""
        return refuse_credential_link(value)


class TrainingIn(_TitleAndClose):
    """What a person starts in the app: any mix of guides, policies and their own material."""

    material_url: str | None = Field(
        default=None, min_length=9, max_length=2000, pattern=r"^https://\S+$"
    )
    guides: list[str] = Field(default=[], max_length=20)
    policy_ids: list[uuid.UUID] = Field(default=[], max_length=10)
    audience: Literal["link", "everyone", "teams"] = "link"
    teams: list[str] = Field(default=[], max_length=50)
    remind: Remind = "never"

    @field_validator("material_url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        return None if value is None else refuse_credential_link(value)

    @field_validator("guides")
    @classmethod
    def known_guides(cls, value: list[str]) -> list[str]:
        if not set(value) <= set(training_guides()):
            raise ValueError("unknown guide")
        return [key for key in training_guides() if key in value]  # once each, in their order

    @field_validator("teams")
    @classmethod
    def tidy_teams(cls, value: list[str]) -> list[str]:
        return sorted({collapse(v) for v in value})

    @model_validator(mode="after")
    def whole(self) -> "TrainingIn":
        if not (self.material_url or self.guides or self.policy_ids):
            raise ValueError("a training needs something to read")
        if (self.audience == "teams") != bool(self.teams):
            raise ValueError("teams are named when it is for teams, and only then")
        if self.audience == "link" and self.remind != "never":
            raise ValueError("only people on the list get reminders")
        if self.audience != "link" and self.closes_on > local_today() + MAX_OPEN:
            raise ValueError("a training for people on the list lasts a year at most")
        return self


class PolicyRef(BaseModel):
    policy_id: uuid.UUID
    title: str
    version: str


class CampaignOut(BaseModel):
    id: uuid.UUID
    title: str
    material_url: str | None
    closes_on: date
    created_at: datetime
    closed_at: datetime | None
    acknowledged: int  # everyone who completed it, whether it was addressed to them or not
    guides: list[str] = []
    policies: list[PolicyRef] = []
    addressed: bool = False
    teams: list[str] = []  # empty with `addressed`: everyone on the list
    remind: Remind = "never"
    expected: int | None = None  # how many it is addressed to; none when it is only a link
    completed: int | None = None  # how many of those completed it, each with their own link
    typed: int | None = None  # how many more only through the shared one, unverified
    # How many are still asked: whoever was sent their own link and did not use it is one of them,
    # whatever was typed in the shared one.
    missing: int | None = None


class CreatedCampaign(CampaignOut):
    link: str  # shown once; the API keeps only the SHA-256 of the token


class PersonState(BaseModel):
    """One of the people a training is addressed to."""

    full_name: str
    email: str
    team: str
    completed_at: datetime | None  # with their own link
    # Only through the shared link, where whoever answers types the name: it may not be them.
    typed_at: datetime | None
    missing: bool  # still asked to complete it
    left: bool
    mails: int
    mailed_at: datetime | None
    attempts: int
    # Only for owners and admins, the best of their attempts: a result is about a person.
    correct: int | None
    total: int | None


class GuideOut(BaseModel):
    key: str
    title: str
    summary: str
    minutes: int
    reviewed_by: str | None  # None: guidance nobody qualified has reviewed yet
    points: list[str]
    example: GuideExample
    questions: list[str]


class AcknowledgementOut(BaseModel):
    full_name: str
    email: str
    acknowledged_at: datetime


class CampaignDetail(CampaignOut):
    acknowledgements: list[AcknowledgementOut]
    people: list[PersonState]


def _counts(session: Session, org: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = session.execute(
        select(
            TrainingAcknowledgement.campaign_id,
            func.count(distinct(TrainingAcknowledgement.email)),
        )
        .where(TrainingAcknowledgement.organization_id == org)
        .group_by(TrainingAcknowledgement.campaign_id)
    )
    return {campaign: count for campaign, count in rows}


class _Reach(NamedTuple):
    """How many people a training is addressed to, how many of them completed it with their own
    link, how many more only through the shared one, and how many are still asked."""

    expected: int = 0
    completed: int = 0
    typed: int = 0
    missing: int = 0


_NOBODY = _Reach()


def _reach(session: Session, org: uuid.UUID) -> dict[uuid.UUID, _Reach]:
    """Someone who left without completing it is no longer expected to."""

    def confirmed(own: bool) -> ColumnElement[bool]:
        return exists().where(
            TrainingAcknowledgement.organization_id == org,
            TrainingAcknowledgement.campaign_id == TrainingRecipient.campaign_id,
            TrainingAcknowledgement.email == TrainingPerson.email,
            TrainingAcknowledgement.own_link == own,
        )

    own, shared, here = confirmed(True), confirmed(False), TrainingPerson.left_at.is_(None)
    rows = session.execute(
        select(
            TrainingRecipient.campaign_id,
            func.count().filter(or_(here, own, shared)),
            func.count().filter(own),
            func.count().filter(and_(shared, ~own)),
            func.count().filter(
                and_(here, ~own, or_(~shared, TrainingRecipient.mailed_at.is_not(None)))
            ),
        )
        .join(
            TrainingPerson,
            and_(
                TrainingPerson.organization_id == org,
                TrainingPerson.id == TrainingRecipient.person_id,
            ),
        )
        .where(TrainingRecipient.organization_id == org)
        .group_by(TrainingRecipient.campaign_id)
    )
    return {campaign: _Reach(*counts) for campaign, *counts in rows}


def _out(row: TrainingCampaign, count: int, reach: _Reach = _NOBODY) -> CampaignOut:
    return CampaignOut(
        id=row.id,
        title=row.title,
        material_url=row.material_url,
        closes_on=row.closes_on,
        created_at=row.created_at,
        closed_at=row.closed_at,
        acknowledged=count,
        guides=row.guides,
        policies=[PolicyRef.model_validate(p) for p in row.policies],
        addressed=row.addressed,
        teams=row.teams,
        remind=cast(Remind, row.remind),
        expected=reach.expected if row.addressed else None,
        completed=reach.completed if row.addressed else None,
        typed=reach.typed if row.addressed else None,
        missing=reach.missing if row.addressed else None,
    )


def _campaign(session: Session, org: uuid.UUID, campaign_id: uuid.UUID) -> TrainingCampaign:
    row = session.scalar(
        select(TrainingCampaign).where(
            TrainingCampaign.organization_id == org, TrainingCampaign.id == campaign_id
        )
    )
    if row is None:
        raise _error(404, "compliance.training_not_found")
    return row


def _acknowledgements(
    session: Session, org: uuid.UUID, campaign_id: uuid.UUID
) -> list[TrainingAcknowledgement]:
    return list(
        session.scalars(
            select(TrainingAcknowledgement)
            .where(
                TrainingAcknowledgement.organization_id == org,
                TrainingAcknowledgement.campaign_id == campaign_id,
            )
            .order_by(TrainingAcknowledgement.acknowledged_at, TrainingAcknowledgement.id)
        )
    )


def _people(
    session: Session,
    org: uuid.UUID,
    campaign_id: uuid.UUID,
    confirmed: Sequence[TrainingAcknowledgement],
    *,
    results: bool,
) -> list[PersonState]:
    done = {(a.email, a.own_link): a.acknowledged_at for a in confirmed}
    tries = {
        (email, own): (attempts, best, total)
        for email, own, attempts, best, total in session.execute(
            select(
                TrainingAttempt.email,
                TrainingAttempt.own_link,
                func.count(),
                func.max(TrainingAttempt.correct),
                func.max(TrainingAttempt.total),
            )
            .where(
                TrainingAttempt.organization_id == org, TrainingAttempt.campaign_id == campaign_id
            )
            .group_by(TrainingAttempt.email, TrainingAttempt.own_link)
        )
    }
    rows = session.execute(
        select(TrainingRecipient, TrainingPerson)
        .join(
            TrainingPerson,
            and_(
                TrainingPerson.organization_id == org,
                TrainingPerson.id == TrainingRecipient.person_id,
            ),
        )
        .where(
            TrainingRecipient.organization_id == org, TrainingRecipient.campaign_id == campaign_id
        )
        .order_by(TrainingPerson.full_name, TrainingPerson.id)
    )
    people = []
    for recipient, person in rows:
        completed_at = done.get((person.email, True))
        typed_at = None if completed_at else done.get((person.email, False))
        # What is tried in the shared link is shown for someone only while it is their one way in:
        # nobody sees a result that a person who has their own link never got.
        own = recipient.mailed_at is not None or (person.email, True) in tries
        attempts, best, total = tries.get((person.email, own), (0, None, None))
        done_or_left = completed_at is not None or person.left_at is not None
        missing = not done_or_left and (typed_at is None or recipient.mailed_at is not None)
        people.append(
            PersonState(
                full_name=person.full_name,
                email=person.email,
                team=person.team,
                completed_at=completed_at,
                typed_at=typed_at,
                missing=missing,
                left=person.left_at is not None,
                mails=recipient.mails,
                mailed_at=recipient.mailed_at,
                attempts=attempts,
                correct=best if results else None,
                total=total if results else None,
            )
        )
    return people


def _detail(session: Session, member: Member, campaign: TrainingCampaign) -> CampaignDetail:
    org = member.organization_id
    confirmed = _acknowledgements(session, org, campaign.id)
    results = member.role in (Role.OWNER, Role.ADMIN)
    people = _people(session, org, campaign.id, confirmed, results=results)
    reach = _Reach(
        expected=sum(
            not (p.left and p.completed_at is None and p.typed_at is None) for p in people
        ),
        completed=sum(p.completed_at is not None for p in people),
        typed=sum(p.typed_at is not None for p in people),
        missing=sum(p.missing for p in people),
    )
    # One line for each email: with their own link when they used both.
    once = {a.email: a for a in sorted(confirmed, key=lambda a: a.own_link)}
    return CampaignDetail(
        **_out(campaign, len(once), reach).model_dump(),
        acknowledgements=[
            AcknowledgementOut.model_validate(a, from_attributes=True)
            for a in confirmed
            if once[a.email] is a
        ],
        people=people,
    )


@router.get("/training-guides")
def list_training_guides(
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> list[GuideOut]:
    """Grulla's guides, in the language the organization's employees read."""
    language = outgoing_language(session, member.organization_id)
    return [
        GuideOut(
            key=g.key,
            minutes=g.minutes,
            reviewed_by=g.reviewed_by,
            title=g.text(language).title,
            summary=g.text(language).summary,
            points=list(g.text(language).points),
            example=g.text(language).example,
            questions=[q.text for q in g.text(language).questions],
        )
        for g in training_guides().values()
    ]


def _policy_refs(
    session: Session, org: uuid.UUID, ids: Sequence[uuid.UUID]
) -> list[dict[str, Any]]:
    """The approved text of each policy, as it is now: what people accept never changes after."""
    policies = {p.id: p for p in active_policies(session, org)}
    approvals = latest_approvals(session, org)
    refs = []
    for policy_id in dict.fromkeys(ids):
        approval = approvals.get(policy_id)
        if policy_id not in policies or approval is None or approval.text_number is None:
            raise _error(409, "compliance.training_policy_unapproved")
        refs.append(
            {
                "policy_id": str(policy_id),
                "title": policies[policy_id].title,
                "version": approval.version,
                "text_number": approval.text_number,
            }
        )
    return refs


@router.post("/training-campaigns", status_code=201)
def create_campaign(
    body: TrainingIn,
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CreatedCampaign:
    org = member.organization_id
    base = request.app.state.web_base_url
    if body.audience != "link":
        lock_list(session, org)
    created = start_campaign(session, org, member.user_id, body, base)
    if body.audience == "link":
        return created
    campaign = _campaign(session, org, created.id)
    expected = address(session, campaign)
    if expected == 0:
        raise _error(409, "compliance.training_nobody")
    if sealed_links(request) is not None:
        queue_mail(session, org, campaign.id)
    return created.model_copy(
        update={"expected": expected, "completed": 0, "typed": 0, "missing": expected}
    )


def start_campaign(
    session: Session,
    org: uuid.UUID,
    author: uuid.UUID,
    body: CampaignIn | TrainingIn,
    web_base_url: str,
    via: Mapping[str, str] | None = None,
) -> CreatedCampaign:
    token = secrets.token_urlsafe(32)
    campaign = TrainingCampaign(
        organization_id=org,
        title=body.title,
        material_url=body.material_url,
        closes_on=body.closes_on,
        token_sha256=token_hash(token),
        created_by=author,
    )
    if isinstance(body, TrainingIn):
        campaign.guides = body.guides
        campaign.policies = _policy_refs(session, org, body.policy_ids)
        campaign.addressed = body.audience != "link"
        campaign.teams = body.teams
        campaign.remind = body.remind
    session.add(campaign)
    session.flush()
    session.refresh(campaign)
    record(
        session,
        organization_id=org,
        action="training.created",
        target_type="training_campaign",
        target_id=str(campaign.id),
        actor_user_id=author,
        metadata=via,
    )
    link = f"{web_base_url}/training#token={token}"  # fragment: never logged
    return CreatedCampaign(**_out(campaign, 0).model_dump(), link=link)


@router.get("/training-campaigns")
def list_campaigns(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[CampaignOut]:
    return campaigns(session, member.organization_id)


def campaigns(session: Session, org: uuid.UUID) -> list[CampaignOut]:
    counts, reach = _counts(session, org), _reach(session, org)
    rows = session.scalars(
        select(TrainingCampaign)
        .where(TrainingCampaign.organization_id == org)
        .order_by(TrainingCampaign.created_at.desc(), TrainingCampaign.id)
    )
    return [_out(r, counts.get(r.id, 0), reach.get(r.id, _NOBODY)) for r in rows]


@router.get("/training-campaigns/{campaign_id}")
def read_campaign(
    campaign_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> CampaignDetail:
    return _detail(session, member, _campaign(session, member.organization_id, campaign_id))


def _closing_words(
    session: Session, campaign: TrainingCampaign, detail: CampaignDetail, lang: Language
) -> str:
    """What the evidence adds: who it was for, what they read and how the questions went."""

    def say(key: str, **values: object) -> str:
        return words(lang, f"routines.{key}").format(**values)

    parts = ""
    guides = [training_guides()[k].text(lang).title for k in campaign.guides]
    if guides:
        parts += say("training_guides", titles="; ".join(guides))
    if detail.policies:
        named = [say("training_policy", title=p.title, version=p.version) for p in detail.policies]
        parts += say("training_policies", titles="; ".join(named))
    if detail.expected is not None:
        parts += say("training_reach", expected=detail.expected, done=detail.completed)
    shared = detail.acknowledged - (detail.completed or 0)
    if shared:
        parts += say("training_shared", count=shared)
    if guides:
        attempts = session.scalar(
            select(func.count()).where(
                TrainingAttempt.organization_id == campaign.organization_id,
                TrainingAttempt.campaign_id == campaign.id,
            )
        )
        parts += say("training_test", percent=PASS_PERCENT, attempts=attempts)
    return parts


@router.post("/training-campaigns/{campaign_id}/close")
def close_campaign(
    campaign_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CampaignDetail:
    org = member.organization_id
    campaign = _campaign(session, org, campaign_id)
    if campaign.closed_at is not None:
        raise _error(409, "compliance.training_closed")
    now = datetime.now(UTC)
    session.execute(
        update(TrainingCampaign)
        .where(
            TrainingCampaign.organization_id == org,
            TrainingCampaign.id == campaign_id,
            TrainingCampaign.closed_at.is_(None),
        )
        .values(closed_at=now, closed_by=member.user_id)
    )
    session.refresh(campaign)
    detail = _detail(session, member, campaign)
    email, lang = signer(session, member.organization_id, member.user_id)
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=TRAINING_CONTROL,
        title=words(lang, "routines.training_title").format(title=campaign.title),
        statement=words(lang, "routines.training_closed").format(
            title=campaign.title,
            count=detail.acknowledged,
            date=local_day(now).isoformat(),
            email=email,
        )
        + _closing_words(session, campaign, detail, lang),
        reference_url=campaign.material_url,
    )
    record(
        session,
        organization_id=org,
        action="training.closed",
        target_type="training_campaign",
        target_id=str(campaign_id),
        actor_user_id=member.user_id,
        metadata={"acknowledged": detail.acknowledged},
    )
    return detail


# --- the public link ------------------------------------------------------------------------


class LinkIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class AcknowledgeIn(LinkIn):
    # Whoever has the shared link says who they are; a person's own link already says it.
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    email: str | None = Field(default=None, min_length=3, max_length=320, pattern=_EMAIL)
    answers: dict[str, list[int]] = Field(default={}, max_length=20)  # by guide, in order

    @field_validator("full_name")
    @classmethod
    def tidy(cls, value: str | None) -> str | None:
        return None if value is None else filled(value)

    @field_validator("email")
    @classmethod
    def fold(cls, value: str | None) -> str | None:
        return None if value is None else normalize_email(value)


class TrainingQuestion(BaseModel):
    text: str
    options: list[str]


class TrainingGuideText(BaseModel):
    key: str
    title: str
    summary: str
    points: list[str]
    example: GuideExample
    questions: list[TrainingQuestion]


class TrainingPolicyText(BaseModel):
    title: str
    version: str
    body: str


class TrainingLinkPerson(BaseModel):
    full_name: str
    email: str


class PublicCampaign(BaseModel):
    lang: Language  # what the organization's employees read
    organization: str
    title: str
    material_url: str | None
    closes_on: date
    minutes: int
    guides: list[TrainingGuideText]
    policies: list[TrainingPolicyText]
    person: TrainingLinkPerson | None  # whose own link it is; none for the shared one
    completed: bool
    report_token: str | None  # to tell the organization about something odd


class AnswerReview(BaseModel):
    guide: str
    question: int
    right: bool
    why: str


class Acknowledged(BaseModel):
    recorded: bool  # false when this email had already confirmed, or the questions did not pass
    passed: bool
    correct: int
    total: int
    review: list[AnswerReview]


@dataclass(frozen=True, slots=True)
class _Opened:
    campaign: TrainingCampaign
    person: TrainingPerson | None


def _by_person(
    session: Session, links: SealedLinks | None, token: str
) -> tuple[uuid.UUID, TrainingPerson] | None:
    """The campaign and the person that a person's own link names, in their organization's
    context; None when it is not one."""
    if links is None:
        return None
    try:
        org, recipient_id = links.open("training", token)
    except TokenError:
        return None
    enter_org_context(session, org, ContextReason.TRAINING_LINK)
    found = session.execute(
        select(TrainingRecipient.campaign_id, TrainingPerson)
        .join(TrainingPerson, TrainingPerson.id == TrainingRecipient.person_id)
        .where(
            TrainingRecipient.organization_id == org,
            TrainingPerson.organization_id == org,
            TrainingRecipient.id == recipient_id,
            TrainingPerson.left_at.is_(None),
        )
    ).one_or_none()
    if found is None:
        raise _error(404, "compliance.training_link_invalid")
    return found[0], found[1]


def _open_by_token(session: Session, links: SealedLinks | None, token: str) -> _Opened:
    person = None
    own = _by_person(session, links, token) if len(token) == SealedLinks.LENGTH else None
    if own is not None:
        person = own[1]
        campaign = _campaign(session, person.organization_id, own[0])
    else:
        enter_training_link_context(session, token_hash(token))
        found = session.scalar(
            select(TrainingCampaign).where(TrainingCampaign.token_sha256 == token_hash(token))
        )
        if found is None:
            raise _error(404, "compliance.training_link_invalid")
        campaign = found
        enter_org_context(session, campaign.organization_id, ContextReason.TRAINING_LINK)
    # A suspended organization's link answers as a closed campaign (operator-portal spec).
    closed = campaign.closed_at is not None or campaign.closes_on < local_today()
    if closed or is_stopped(session, campaign.organization_id):
        raise _error(410, "compliance.training_closed")
    return _Opened(campaign, person)


def _guides(campaign: TrainingCampaign) -> list[TrainingGuide]:
    return [training_guides()[key] for key in campaign.guides]


def _policy_texts(session: Session, campaign: TrainingCampaign) -> list[TrainingPolicyText]:
    out = []
    for ref in campaign.policies:
        body = session.scalars(
            select(PolicyText.body).where(
                PolicyText.organization_id == campaign.organization_id,
                PolicyText.policy_id == uuid.UUID(ref["policy_id"]),
                PolicyText.number == ref["text_number"],
            )
        ).one()
        out.append(TrainingPolicyText(title=ref["title"], version=ref["version"], body=body))
    return out


def _confirmed(session: Session, campaign: TrainingCampaign, email: str, *, own: bool) -> bool:
    """Through that kind of link: what is typed in the shared one does not answer for the person."""
    found = session.scalar(
        select(TrainingAcknowledgement.id).where(
            TrainingAcknowledgement.organization_id == campaign.organization_id,
            TrainingAcknowledgement.campaign_id == campaign.id,
            TrainingAcknowledgement.email == email,
            TrainingAcknowledgement.own_link == own,
        )
    )
    return found is not None


@public_router.post("/link")
@reads_up_to(PUBLIC_BODY_BYTES)
def read_link(body: LinkIn, request: Request, session: DbSession) -> PublicCampaign:
    links = sealed_links(request)
    opened = _open_by_token(session, links, body.token)
    campaign, person = opened.campaign, opened.person
    profile = organization_profile(session, campaign.organization_id)
    guides = _guides(campaign)
    return PublicCampaign(
        lang=profile.locale,
        organization=profile.name,
        title=campaign.title,
        material_url=campaign.material_url,
        closes_on=campaign.closes_on,
        minutes=sum(g.minutes for g in guides),
        guides=[
            TrainingGuideText(
                key=g.key,
                title=text.title,
                summary=text.summary,
                points=list(text.points),
                example=text.example,
                questions=[
                    TrainingQuestion(text=q.text, options=list(q.options)) for q in text.questions
                ],
            )
            for g in guides
            for text in (g.text(profile.locale),)
        ],
        policies=_policy_texts(session, campaign),
        person=TrainingLinkPerson(full_name=person.full_name, email=person.email)
        if person
        else None,
        completed=person is not None and _confirmed(session, campaign, person.email, own=True),
        report_token=open_report_token(session, links, campaign.organization_id),
    )


def _mark(
    guides: Sequence[TrainingGuide], answers: Mapping[str, list[int]], language: Language
) -> list[AnswerReview]:
    if set(answers) != {g.key for g in guides} or any(
        len(answers[g.key]) != len(g.answers) for g in guides
    ):
        raise _error(422, "compliance.training_answers_missing")
    return [
        AnswerReview(
            guide=g.key,
            question=number,
            right=answers[g.key][number] == right,
            why=g.text(language).questions[number].why,
        )
        for g in guides
        for number, right in enumerate(g.answers)
    ]


@public_router.post("/acknowledge")
@reads_up_to(PUBLIC_BODY_BYTES)
def acknowledge(body: AcknowledgeIn, request: Request, session: DbSession) -> Acknowledged:
    opened = _open_by_token(session, sealed_links(request), body.token)
    campaign = opened.campaign
    org = campaign.organization_id
    person = opened.person
    name, email = (person.full_name, person.email) if person else (body.full_name, body.email)
    if name is None or email is None:
        raise _error(422, "compliance.training_name_missing")
    own = person is not None
    # Lock the campaign so concurrent confirmations cannot pass the cap together, and look again:
    # closing it meanwhile already wrote the count into the evidence.
    closed_at = session.scalar(
        select(TrainingCampaign.closed_at)
        .where(TrainingCampaign.organization_id == org, TrainingCampaign.id == campaign.id)
        .with_for_update()
    )
    if closed_at is not None:
        raise _error(410, "compliance.training_closed")
    if _confirmed(session, campaign, email, own=own):
        return Acknowledged(recorded=False, passed=True, correct=0, total=0, review=[])
    count = session.scalar(
        select(func.count()).where(
            TrainingAcknowledgement.organization_id == org,
            TrainingAcknowledgement.campaign_id == campaign.id,
            TrainingAcknowledgement.own_link.is_(False),
        )
    )
    if not own and (count or 0) >= MAX_ACKNOWLEDGEMENTS:
        raise _error(409, "compliance.training_full")
    review = _mark(_guides(campaign), body.answers, outgoing_language(session, org))
    correct, total = sum(r.right for r in review), len(review)
    passed = correct * 100 >= PASS_PERCENT * total
    if total:
        _record_attempt(session, opened, email, correct, total)
    if passed:
        session.add(
            TrainingAcknowledgement(
                organization_id=org,
                campaign_id=campaign.id,
                full_name=name,
                email=email,
                own_link=own,
            )
        )
        session.flush()
        record(
            session,
            organization_id=org,
            action="training.acknowledged",
            target_type="training_campaign",
            target_id=str(campaign.id),
        )
    return Acknowledged(recorded=passed, passed=passed, correct=correct, total=total, review=review)


def _record_attempt(
    session: Session,
    opened: _Opened,
    email: str,
    correct: int,
    total: int,
) -> None:
    """How many were right, never which: enough to help someone, and nothing more about them.
    Anyone can type a colleague's email in the shared link, so what is tried there does not use up
    the attempts of the colleague's own link."""
    campaign, own = opened.campaign, opened.person is not None
    everyone, theirs = session.execute(
        select(
            func.count().filter(TrainingAttempt.own_link == own),
            func.count().filter(TrainingAttempt.email == email, TrainingAttempt.own_link == own),
        ).where(
            TrainingAttempt.organization_id == campaign.organization_id,
            TrainingAttempt.campaign_id == campaign.id,
        )
    ).one()
    if theirs >= MAX_ATTEMPTS or everyone >= MAX_CAMPAIGN_ATTEMPTS:
        raise _error(409, "compliance.training_attempts")
    session.add(
        TrainingAttempt(
            organization_id=campaign.organization_id,
            campaign_id=campaign.id,
            email=email,
            correct=correct,
            total=total,
            passed=correct * 100 >= PASS_PERCENT * total,
            own_link=own,
        )
    )
    session.flush()


def open_campaigns(session: Session, org: uuid.UUID) -> list[TrainingCampaign]:
    """Not closed yet: closing one records its evidence, also after its closing date."""
    return list(
        session.scalars(
            select(TrainingCampaign).where(
                TrainingCampaign.organization_id == org, TrainingCampaign.closed_at.is_(None)
            )
        )
    )
