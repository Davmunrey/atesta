"""The public trust page (trust-page spec, #737, FR-21).

An admin picks, item by item, what the organization shows in public. What was picked is stored;
whether it still holds is worked out on every read, so the page never says more than the records
do. The public route reads the page through the policy trust_page_read (ADR-012 amendment 18), and
answers with what was picked and holds: never with what is missing.
"""

import secrets
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from atesta_core.controls import control_results
from atesta_core.scoring import Status
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import (
    Feature,
    entitlements,
    grants_framework,
    has_feature,
    has_plan,
    require_feature,
)
from atesta_api.modules.compliance.control_access import visible_controls
from atesta_api.modules.compliance.goals import followed_frameworks
from atesta_api.modules.compliance.models import TRUST_LISTS, Control, Policy, TrustPage
from atesta_api.modules.compliance.policies import active_policies, latest_approvals
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.compliance.scoring import (
    active_control_checks,
    active_frameworks,
    reviewed_control_results,
)
from atesta_api.modules.compliance.text import filled
from atesta_api.modules.evidence.api import refuse_credential_link
from atesta_api.modules.identity.api import (
    ContextReason,
    Member,
    Role,
    enter_org_context,
    enter_trust_address_context,
    is_stopped,
    organization_profile,
    require_role,
)
from atesta_api.modules.scanning.api import current_check_results
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession

SCAN_AGE = timedelta(days=30)  # an older pass is not leaned on
_CONTACT = r"^([^@\s]+@[^@\s]+\.[^@\s]+)?$"

router = APIRouter(prefix="/api/v1/orgs/{org_id}/trust-page", tags=["compliance"])
public_router = APIRouter(prefix="/api/v1/trust", tags=["compliance"])

Reader = Annotated[Member, Depends(require_role(Role.MEMBER))]
Admin = Annotated[Member, Depends(require_role(Role.ADMIN))]

type TrustItemKind = Literal["framework", "certificate", "policy", "control"]
type TrustLeftOutReason = Literal["not_supported", "expired", "retired", "not_followed"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class TrustCertificate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    issuer: str = Field(min_length=1, max_length=200)
    valid_until: date
    url: str | None = Field(
        default=None,
        min_length=9,
        max_length=2000,
        pattern=r"^https://[^\s\\@/?#:%<>^|\[\]]+(:\d{1,5})?([/?#]\S*)?$",
    )

    @field_validator("title", "issuer")
    @classmethod
    def tidy(cls, value: str) -> str:
        return _clean(filled(value), 200, 1)

    @field_validator("url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        return None if value is None else refuse_credential_link(value)


class TrustPicked(BaseModel):
    """What the admin wrote and picked, whether or not it holds today."""

    intro: str = ""
    contact_email: str = Field(default="", max_length=320, pattern=_CONTACT)
    frameworks: list[str] = Field(default_factory=list, max_length=TRUST_LISTS["frameworks"])
    certificates: list[TrustCertificate] = Field(
        default_factory=list, max_length=TRUST_LISTS["certificates"]
    )
    policies: list[uuid.UUID] = Field(default_factory=list, max_length=TRUST_LISTS["policies"])
    controls: list[str] = Field(default_factory=list, max_length=TRUST_LISTS["controls"])

    @field_validator("intro")
    @classmethod
    def intro_text(cls, value: str) -> str:
        return _clean(value, 2000)

    @field_validator("frameworks", "policies", "controls")
    @classmethod
    def each_once[T](cls, value: list[T]) -> list[T]:
        return list(dict.fromkeys(value))


class TrustPageIn(TrustPicked):
    version: int = Field(ge=0)  # the one it was typed over; 0 when there was none


class SeenVersion(BaseModel):
    version: int = Field(ge=1)


class PublicPolicy(BaseModel):
    title: str
    approved_on: date


class PublicControl(BaseModel):
    title_es: str
    title_en: str


class PublicFramework(BaseModel):
    name: str
    status: str  # draft: not validated yet, and the page says so


class PublicTrustPage(BaseModel):
    """What anybody with the address reads."""

    organization_name: str
    intro: str
    contact_email: str
    updated_on: datetime
    frameworks: list[PublicFramework]
    certificates: list[TrustCertificate]
    policies: list[PublicPolicy]
    controls: list[PublicControl]


class FrameworkChoice(PublicFramework):
    key: str


class PolicyChoice(PublicPolicy):
    id: uuid.UUID


class ControlChoice(PublicControl):
    key: str


class TrustLeftOut(BaseModel):
    """Something picked that the page does not show today, and why."""

    kind: TrustItemKind
    key: str  # as it was picked, to take it away; a certificate has none
    reason: TrustLeftOutReason
    title_es: str
    title_en: str


class TrustPageOut(BaseModel):
    version: int  # 0: nothing saved yet
    published: bool
    can_publish: bool  # a trial prepares the page and never publishes it
    address: str | None  # the whole link, also while it is withdrawn
    picked: TrustPicked
    frameworks: list[FrameworkChoice]  # what can be picked today
    policies: list[PolicyChoice]
    controls: list[ControlChoice]
    left_out: list[TrustLeftOut]
    preview: PublicTrustPage


# --- what holds ----------------------------------------------------------------------------


def held_controls(session: Session, org: uuid.UUID) -> set[str]:
    """The controls the records support today: the review in force of a manual one says it is met,
    or every check of an automatic one passes in the latest scans, none older than 30 days."""
    now = datetime.now(UTC)
    results = [
        *reviewed_control_results(session, org, now),
        *control_results(
            active_control_checks(session), current_check_results(session, org, now - SCAN_AGE)
        ),
    ]
    # A control that no framework in view reaches is nowhere in the console, so not here either.
    return visible_controls(session, {r.control_id for r in results if r.status is Status.PASS})


@dataclass(frozen=True, slots=True)
class _Holding:
    """Everything the organization could show today."""

    frameworks: dict[str, PublicFramework]
    policies: dict[uuid.UUID, PublicPolicy]
    controls: dict[str, PublicControl]


def _titles(session: Session, keys: Iterable[str]) -> dict[str, PublicControl]:
    rows = session.scalars(select(Control).where(Control.key.in_(set(keys))).order_by(Control.key))
    return {c.key: PublicControl(title_es=c.title_es, title_en=c.title_en) for c in rows}


def _holding(session: Session, org: uuid.UUID) -> _Holding:
    approvals = latest_approvals(session, org)
    return _Holding(
        frameworks={
            f.key: PublicFramework(name=f.name, status=f.status)
            for f in followed_frameworks(session, org)
            if grants_framework(session, org, f.key)
        },
        policies={
            p.id: PublicPolicy(title=p.title, approved_on=approvals[p.id].approved_on)
            for p in active_policies(session, org)
            if p.id in approvals
        },
        controls=_titles(session, held_controls(session, org)),
    )


def _public(
    session: Session, org: uuid.UUID, picked: TrustPicked, updated: datetime, holding: _Holding
) -> PublicTrustPage:
    today = local_today()
    return PublicTrustPage(
        organization_name=organization_profile(session, org).name,
        intro=picked.intro,
        contact_email=picked.contact_email,
        updated_on=updated,
        frameworks=[holding.frameworks[k] for k in picked.frameworks if k in holding.frameworks],
        certificates=[c for c in picked.certificates if c.valid_until >= today],
        policies=[holding.policies[k] for k in picked.policies if k in holding.policies],
        controls=[holding.controls[k] for k in picked.controls if k in holding.controls],
    )


def _left_out(
    session: Session, org: uuid.UUID, picked: TrustPicked, holding: _Holding
) -> list[TrustLeftOut]:
    def same(kind: TrustItemKind, reason: TrustLeftOutReason, key: str, title: str) -> TrustLeftOut:
        return TrustLeftOut(kind=kind, reason=reason, key=key, title_es=title, title_en=title)

    today = local_today()
    names = {f.key: f.name for f in active_frameworks(session)}
    titles = _titles(session, picked.controls)
    kept = _policy_titles(session, org, picked.policies)
    return [
        *(
            same("framework", "not_followed", k, names.get(k, k))
            for k in picked.frameworks
            if k not in holding.frameworks
        ),
        *(
            same("certificate", "expired", "", c.title)
            for c in picked.certificates
            if c.valid_until < today
        ),
        *(
            same("policy", "retired", str(k), kept[k])
            for k in picked.policies
            if k not in holding.policies and k in kept
        ),
        *(
            TrustLeftOut(
                kind="control",
                key=k,
                reason="not_supported",
                title_es=titles[k].title_es,
                title_en=titles[k].title_en,
            )
            for k in picked.controls
            if k not in holding.controls and k in titles
        ),
    ]


def _policy_titles(
    session: Session, org: uuid.UUID, ids: Iterable[uuid.UUID]
) -> Mapping[uuid.UUID, str]:
    rows = session.execute(
        select(Policy.id, Policy.title).where(
            Policy.organization_id == org, Policy.id.in_(set(ids))
        )
    )
    return {i: title for i, title in rows}


# --- the editor ----------------------------------------------------------------------------


def _saved(session: Session, org: uuid.UUID) -> TrustPage | None:
    return session.scalar(select(TrustPage).where(TrustPage.organization_id == org))


def _changing(session: Session, org: uuid.UUID, version: int | None) -> TrustPage | None:
    """The saved page; changes to it wait for each other, the first one included."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"trust:{org}"}
    )
    row = _saved(session, org)
    if version is not None and version != (row.version if row else 0):
        raise _error(409, "compliance.trust_page_changed")
    return row


def _kept(session: Session, org: uuid.UUID, version: int | None) -> TrustPage:
    row = _changing(session, org, version)
    if row is None:
        raise _error(409, "compliance.trust_page_unsaved")
    return row


def _picked(row: TrustPage | None) -> TrustPicked:
    return TrustPicked() if row is None else TrustPicked.model_validate(row, from_attributes=True)


def _out(request: Request, session: Session, org: uuid.UUID, row: TrustPage | None) -> TrustPageOut:
    picked, holding = _picked(row), _holding(session, org)
    base = request.app.state.web_base_url
    return TrustPageOut(
        version=row.version if row else 0,
        published=row is not None and row.published,
        can_publish=has_plan(session, org),
        address=f"{base}/trust?id={row.address}" if row else None,
        picked=picked,
        frameworks=[
            FrameworkChoice(key=k, **f.model_dump()) for k, f in holding.frameworks.items()
        ],
        policies=[PolicyChoice(id=k, **p.model_dump()) for k, p in holding.policies.items()],
        controls=[ControlChoice(key=k, **c.model_dump()) for k, c in holding.controls.items()],
        left_out=_left_out(session, org, picked, holding),
        preview=_public(
            session, org, picked, row.updated_at if row else datetime.now(UTC), holding
        ),
    )


def _touch(session: Session, row: TrustPage, member: Member, verb: str) -> None:
    session.flush()
    record(
        session,
        organization_id=row.organization_id,
        action=f"trust_page.{verb}",
        target_type="trust_page",
        target_id=str(row.organization_id),
        actor_user_id=member.user_id,
        metadata={name: len(getattr(row, name)) for name in TRUST_LISTS},
    )


@router.get("")
def read_trust_page(request: Request, member: Reader, session: DbSession) -> TrustPageOut:
    org = member.organization_id
    require_feature(session, org, Feature.TRUST_CENTER)
    return _out(request, session, org, _saved(session, org))


@router.put("")
def save_trust_page(
    body: TrustPageIn, request: Request, member: Admin, session: DbSession
) -> TrustPageOut:
    org = member.organization_id
    require_feature(session, org, Feature.TRUST_CENTER)
    row = _changing(session, org, body.version)
    # Something picked earlier may have stopped holding: it stays picked, and out of the page.
    before, holding = _picked(row), _holding(session, org)
    if (
        set(body.frameworks) - holding.frameworks.keys() - set(before.frameworks)
        or set(body.policies) - holding.policies.keys() - set(before.policies)
        or set(body.controls) - holding.controls.keys() - set(before.controls)
    ):
        raise _error(422, "compliance.trust_page_choice_invalid")
    if row is None:
        row = TrustPage(
            organization_id=org, address=secrets.token_urlsafe(16), published=False, version=0
        )
        session.add(row)
    for name, value in body.model_dump(mode="json", exclude={"version"}).items():
        setattr(row, name, value)
    row.version += 1
    row.updated_by, row.updated_at = member.user_id, datetime.now(UTC)
    _touch(session, row, member, "saved")
    return _out(request, session, org, row)


@router.post("/publish")
def publish_trust_page(
    body: SeenVersion, request: Request, member: Admin, session: DbSession
) -> TrustPageOut:
    """The version the person has seen, and no other."""
    org = member.organization_id
    require_feature(session, org, Feature.TRUST_CENTER)
    if not has_plan(session, org):  # publishing is part of the plans
        raise _error(403, "compliance.trust_page_needs_plan")
    row = _kept(session, org, body.version)
    if not row.published:
        row.published = True
        _touch(session, row, member, "published")
    return _out(request, session, org, row)


@router.post("/withdraw")
def withdraw_trust_page(request: Request, member: Admin, session: DbSession) -> TrustPageOut:
    row = _kept(session, member.organization_id, None)
    if row.published:
        row.published = False
        _touch(session, row, member, "withdrawn")
    return _out(request, session, member.organization_id, row)


@router.post("/address")
def change_trust_address(request: Request, member: Admin, session: DbSession) -> TrustPageOut:
    """The earlier address stops working at once."""
    row = _kept(session, member.organization_id, None)
    row.address = secrets.token_urlsafe(16)
    _touch(session, row, member, "address_changed")
    return _out(request, session, member.organization_id, row)


# --- the public page -----------------------------------------------------------------------


def _shows(session: Session, org: uuid.UUID) -> bool:
    """Neither suspended nor paused, with a plan the operator set, and one that has the page."""
    if is_stopped(session, org) or not has_plan(session, org):
        return False
    granted = entitlements(session, org)
    return has_feature(granted.plan, Feature.TRUST_CENTER, granted.feature_addons)


@public_router.get("/{address}")
def read_public_trust_page(address: str, session: DbSession) -> PublicTrustPage:
    enter_trust_address_context(session, address)
    org = session.scalar(
        select(TrustPage.organization_id).where(
            TrustPage.address == address, TrustPage.published.is_(True)
        )
    )
    if org is None:
        raise _error(404, "compliance.trust_page_not_found")
    enter_org_context(session, org, ContextReason.TRUST_PAGE)
    row = _saved(session, org)
    if row is None or not row.published or row.address != address or not _shows(session, org):
        raise _error(404, "compliance.trust_page_not_found")
    return _public(session, org, _picked(row), row.updated_at, _holding(session, org))
