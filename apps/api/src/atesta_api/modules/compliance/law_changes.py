"""Amendments of the acts behind an organization's frameworks (law-watch spec).

Facts from the reviewed record, next to what the organization recorded on the requirements that
cite the amended provisions. Nothing here interprets an amendment or touches an assessment
(ADR-005): a person records what the organization decided. When they say something has to be done,
it becomes a corrective action of the framework, followed up like any other.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal, cast

from atesta_core.dates import local_day
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import entitlements, has_framework
from atesta_api.modules.compliance import law_catalog
from atesta_api.modules.compliance.corrective import ActionIn, open_corrective_action
from atesta_api.modules.compliance.crosswalks import RelatedState, recorded_state
from atesta_api.modules.compliance.goals import followed_frameworks
from atesta_api.modules.compliance.law_catalog import (
    LawChange,
    ProvisionChange,
    TitleLanguage,
    official_page,
    title_language,
)
from atesta_api.modules.compliance.models import CorrectiveAction, LawChangeReview, Requirement
from atesta_api.modules.compliance.register import _assessments, _clean
from atesta_api.modules.compliance.scoring import FrameworkInfo
from atesta_api.modules.compliance.text import collapse
from atesta_api.modules.identity.api import (
    Member,
    Role,
    organization_created_at,
    outgoing_language,
    require_member,
    require_role,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import words

router = APIRouter(prefix="/api/v1/orgs/{org_id}/law-changes", tags=["compliance"])

ACTION_TITLE = 200  # what a corrective action allows; official titles can be longer

type Affected = Literal["listed", "none", "unknown", "elsewhere"]
type Outcome = Literal["no_action", "action_needed"]


class LawChangeReviewIn(BaseModel):
    outcome: Outcome
    note: str = Field(default="", max_length=2000)

    reviews_seen: int = Field(default=0, ge=0)  # how many the person had in front of them

    @field_validator("note")
    @classmethod
    def note_text(cls, value: str) -> str:
        return _clean(collapse(value), 2000)  # what a corrective action accepts as its detail

    @model_validator(mode="after")
    def note_when_needed(self) -> "LawChangeReviewIn":
        if self.outcome == "action_needed" and not self.note:
            raise ValueError("this outcome needs a note")
        return self


class LawChangeActionOut(BaseModel):
    framework_key: str
    framework_name: str


class LawChangeReviewOut(BaseModel):
    outcome: Outcome
    note: str
    recorded_at: datetime
    action: LawChangeActionOut | None  # the corrective action the review opened


class ProvisionOut(BaseModel):
    name: str
    change: ProvisionChange
    url: str
    in_force_on: date | None  # when it differs from the change's own date


class AffectedRequirement(BaseModel):
    code: str
    title_es: str
    title_en: str | None
    state: RelatedState | None  # the organization's own record; None when there is none


class AffectedFramework(BaseModel):
    framework_key: str
    framework_name: str
    requirements: list[AffectedRequirement]


class LawChangeOut(BaseModel):
    id: uuid.UUID
    act_title: str
    act_language: TitleLanguage  # of the official title and of the names of its provisions
    act_url: str
    title: str
    title_language: TitleLanguage
    url: str
    published_on: date
    in_force_on: date | None
    provisions: list[ProvisionOut]
    affected: Affected
    frameworks: list[AffectedFramework]
    pending: bool
    reviews: list[LawChangeReviewOut]  # latest first


class WatchedActOut(BaseModel):
    title: str
    title_language: TitleLanguage
    url: str
    frameworks: list[str]
    checked_through: date


class LawChangesOut(BaseModel):
    acts: list[WatchedActOut]
    unwatched: list[str]  # followed frameworks with no act watched
    changes: list[LawChangeOut]  # latest publication first


def _frameworks(session: Session, org: uuid.UUID) -> dict[str, FrameworkInfo]:
    """Those it follows and its plan opens: a change in one it left asks for nothing."""
    held = entitlements(session, org)
    return {
        f.key: f
        for f in followed_frameworks(session, org)
        if has_framework(held.plan, f.key, addons=held.addons)
    }


def _visible(session: Session, org: uuid.UUID) -> tuple[dict[str, FrameworkInfo], list[LawChange]]:
    frameworks = _frameworks(session, org)
    watch = law_catalog.law_watch()
    acts = {a.id for a in watch.acts if not frameworks.keys().isdisjoint(a.frameworks)}
    changes = [c for c in watch.changes if c.act in acts]
    return frameworks, sorted(changes, key=lambda c: (c.published_on, c.amended_by), reverse=True)


def _reviewed(session: Session, org: uuid.UUID) -> set[uuid.UUID]:
    return set(
        session.scalars(
            select(LawChangeReview.change_id)
            .where(LawChangeReview.organization_id == org)
            .ext(distinct_on(LawChangeReview.change_id))
        )
    )


# A change is recorded when its draft is checked and reaches customers with the next release. Who
# joined in between is told too: a notice too many beats an amendment nobody mentions.
RELEASE_MARGIN = timedelta(days=30)


def _is_pending(change: LawChange, since: date, reviewed: set[uuid.UUID]) -> bool:
    return (
        not change.history
        and change.recorded_on + RELEASE_MARGIN >= since
        and change.id not in reviewed
    )


def _since(session: Session, org: uuid.UUID) -> date:
    return local_day(organization_created_at(session, org))


def pending_law_changes(session: Session, org: uuid.UUID) -> list[LawChange]:
    """Recorded since the organization exists, and nobody in it has reviewed them yet."""
    if all(c.history for c in law_catalog.law_watch().changes):
        return []  # the usual day: no read, however many organizations a person has
    since, reviewed = _since(session, org), _reviewed(session, org)
    if not any(_is_pending(c, since, reviewed) for c in law_catalog.law_watch().changes):
        return []
    return [c for c in _visible(session, org)[1] if _is_pending(c, since, reviewed)]


def _reviews(
    session: Session, org: uuid.UUID, frameworks: dict[str, FrameworkInfo]
) -> dict[uuid.UUID, list[LawChangeReviewOut]]:
    found: dict[uuid.UUID, list[LawChangeReviewOut]] = {}
    for row, key in session.execute(
        select(LawChangeReview, CorrectiveAction.framework_key)
        .outerjoin(
            CorrectiveAction,
            (CorrectiveAction.organization_id == LawChangeReview.organization_id)
            & (CorrectiveAction.id == LawChangeReview.action_id),
        )
        .where(LawChangeReview.organization_id == org)
        .order_by(LawChangeReview.recorded_at.desc(), LawChangeReview.id.desc())
    ):
        action = (
            LawChangeActionOut(framework_key=key, framework_name=frameworks[key].name)
            if key in frameworks
            else None
        )
        found.setdefault(row.change_id, []).append(
            LawChangeReviewOut(
                outcome=cast("Outcome", row.outcome),
                note=row.note,
                recorded_at=row.recorded_at,
                action=action,
            )
        )
    return found


def _affected(
    session: Session, org: uuid.UUID, frameworks: dict[str, FrameworkInfo], changes: list[LawChange]
) -> dict[tuple[str, str], AffectedRequirement]:
    """Each listed requirement still in the catalog, with the organization's record on it."""
    wanted = {k for c in changes for k in c.requirements or {} if k in frameworks}
    found: dict[tuple[str, str], AffectedRequirement] = {}
    for key in wanted:
        recorded = _assessments(session, org, key)
        for row in session.scalars(
            select(Requirement).where(
                Requirement.framework_key == key, Requirement.retired_at.is_(None)
            )
        ):
            found[key, row.code] = AffectedRequirement(
                code=row.code,
                title_es=row.title_es,
                title_en=row.title_en,
                state=recorded_state(recorded.get(row.code)),
            )
    return found


def _affects(change: LawChange, frameworks: dict[str, FrameworkInfo]) -> Affected:
    """`none` only when a person checked it; a framework the plan does not open is not `none`."""
    if change.requirements is None:
        return "unknown"
    if not change.requirements:
        return "none"
    return "listed" if any(k in frameworks for k in change.requirements) else "elsewhere"


def _out(session: Session, org: uuid.UUID) -> LawChangesOut:
    frameworks, changes = _visible(session, org)
    watch = law_catalog.law_watch()
    acts = {a.id: a for a in watch.acts if not frameworks.keys().isdisjoint(a.frameworks)}
    reviews = _reviews(session, org, frameworks)
    since = _since(session, org)
    affected = _affected(session, org, frameworks, changes)
    watched = {k for a in acts.values() for k in a.frameworks}
    return LawChangesOut(
        acts=[
            WatchedActOut(
                title=a.title,
                title_language=title_language(a.id),
                url=a.url,
                frameworks=[frameworks[k].name for k in a.frameworks if k in frameworks],
                checked_through=a.checked_through,
            )
            for a in acts.values()
        ],
        unwatched=[f.name for k, f in frameworks.items() if k not in watched],
        changes=[
            LawChangeOut(
                id=c.id,
                act_title=acts[c.act].title,
                act_language=title_language(c.act),
                act_url=acts[c.act].url,
                title=c.title,
                title_language=c.language,
                url=official_page(c.amended_by),
                published_on=c.published_on,
                in_force_on=c.in_force_on,
                provisions=[
                    ProvisionOut(
                        name=p.name,
                        change=p.change,
                        url=acts[c.act].url + (f"#{p.block}" if p.block else ""),
                        in_force_on=p.in_force_on,
                    )
                    for p in c.provisions
                ],
                affected=_affects(c, frameworks),
                frameworks=[
                    AffectedFramework(
                        framework_key=k,
                        framework_name=frameworks[k].name,
                        requirements=[affected[k, r] for r in codes if (k, r) in affected],
                    )
                    for k, codes in (c.requirements or {}).items()
                    if k in frameworks
                ],
                pending=_is_pending(c, since, set(reviews)),
                reviews=reviews.get(c.id, []),
            )
            for c in changes
        ],
    )


def _open_action(
    session: Session,
    member: Member,
    change: LawChange,
    frameworks: dict[str, FrameworkInfo],
    note: str,
) -> uuid.UUID:
    """One action, in the first framework the change touches; its owner and date are set there."""
    act = next(a for a in law_catalog.law_watch().acts if a.id == change.act)
    key = next(k for k in (*(change.requirements or {}), *act.frameworks) if k in frameworks)
    codes = (change.requirements or {}).get(key, [])
    language = outgoing_language(session, member.organization_id)
    title = words(language, "law_changes.action").format(title=change.title)
    if len(title) > ACTION_TITLE:
        title = title[: ACTION_TITLE - 1].rstrip() + "…"
    code = codes[0] if len(codes) == 1 else None
    if code is not None and (key, code) not in _affected(
        session, member.organization_id, frameworks, [change]
    ):
        code = None  # retired since the change was recorded
    body = ActionIn(title=title, detail=note, requirement_code=code)
    return open_corrective_action(session, member, key, body).id


@router.get("")
def list_law_changes(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> LawChangesOut:
    return _out(session, member.organization_id)


@router.post("/{change_id}/reviews", status_code=201)
def review_law_change(
    change_id: uuid.UUID,
    body: LawChangeReviewIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> LawChangesOut:
    org = member.organization_id
    frameworks, changes = _visible(session, org)
    change = next((c for c in changes if c.id == change_id), None)
    if change is None:
        raise HTTPException(404, detail={"code": "compliance.law_change_not_found"})
    session.execute(  # two people deciding at once open one corrective action, not two
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"law_change:{org}:{change_id}"},
    )
    if len(_reviews(session, org, frameworks).get(change_id, [])) != body.reviews_seen:
        raise HTTPException(409, detail={"code": "compliance.law_change_reviewed"})
    action_id = (
        _open_action(session, member, change, frameworks, body.note)
        if body.outcome == "action_needed"
        else None
    )
    session.add(
        LawChangeReview(
            organization_id=org,
            change_id=change_id,
            action_id=action_id,
            recorded_by=member.user_id,
            outcome=body.outcome,
            note=body.note,
        )
    )
    session.flush()
    record(
        session,
        organization_id=org,
        action="law_change.reviewed",
        target_type="law_change",
        target_id=str(change_id),
        actor_user_id=member.user_id,
        metadata={"outcome": body.outcome},
    )
    return _out(session, org)
