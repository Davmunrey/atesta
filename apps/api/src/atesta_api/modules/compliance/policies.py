"""Policies: kept as a link or written in Atesta, approved by a person, versioned and retired
(written-policies spec; recorded-routines spec, part A).

A text is append-only: an edit is the next number, and an approval names one number, so what was
approved never changes afterwards. An approval records that a person approved a text; it never says
that a requirement is met (ADR-005). Policy text is customer content: it reaches no log, audit
event. It reaches a model only when the organization has turned AI drafts on and a person asks
for one (ai-drafts spec).
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Annotated

from atesta_core.ai_text import sections
from atesta_core.dates import add_months
from atesta_core.policy_text import MAX_LENGTH, digest, gaps, normalize
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import (
    Control,
    Policy,
    PolicyApproval,
    PolicyRetirement,
    PolicyText,
)
from atesta_api.modules.compliance.policy_catalog import body_for, policy_templates
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.evidence.api import record_attestation, refuse_credential_link
from atesta_api.modules.identity.api import (
    Member,
    Role,
    current_emails,
    organization_profile,
    require_member,
    require_role,
    signer,
)
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language, words

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

POLICY_CONTROL = "ctl.security_governance"


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _say(lang: Language, key: str, **values: object) -> str:
    return words(lang, f"routines.{key}").format(**values)


# --- what goes in and out ------------------------------------------------------------------


class ControlTitle(BaseModel):
    key: str
    title_es: str
    title_en: str | None


class PolicyTemplateOut(BaseModel):
    key: str
    title: str
    purpose: str
    body: str
    review_months: int
    reviewed_by: str | None  # None: guidance nobody qualified has reviewed yet
    controls: list[ControlTitle]


class PolicyIn(BaseModel):
    """A template, a link, or neither: an empty policy to write in Atesta."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    location_url: str | None = Field(
        default=None, min_length=9, max_length=2000, pattern=r"^https://\S+$"
    )
    template_key: str | None = Field(default=None, max_length=64)
    locale: Language | None = None  # of the template's text; none is the organization's
    review_months: int = Field(default=12, ge=1, le=36)

    @field_validator("title")
    @classmethod
    def tidy(cls, value: str | None) -> str | None:
        return None if value is None else filled(value)

    @field_validator("location_url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        """Approval copies it into append-only evidence (rule 2, #256)."""
        return None if value is None else refuse_credential_link(value)

    @model_validator(mode="after")
    def one_start(self) -> "PolicyIn":
        if self.template_key is not None and self.location_url is not None:
            raise ValueError("a policy starts from a template or from a link, not both")
        if self.template_key is None and self.title is None:
            raise ValueError("a policy without a template needs a title")
        return self


class TextIn(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_LENGTH)
    based_on: int = Field(ge=0)  # the number the writer started from; 0 for the first text
    note: str = Field(default="", max_length=500)

    @field_validator("body")
    @classmethod
    def one_form(cls, value: str) -> str:
        body = normalize(value)
        if not body:
            raise ValueError("the text is empty")
        return body

    @field_validator("note")
    @classmethod
    def tidy(cls, value: str) -> str:
        return collapse(value)


class ApprovalIn(BaseModel):
    version: str = Field(min_length=1, max_length=50)
    approver_name: str = Field(min_length=1, max_length=200)
    approved_on: date
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")  # links only
    text_number: int | None = Field(default=None, ge=1)  # required once written in Atesta

    @field_validator("version", "approver_name")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)


class RetirementIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def tidy(cls, value: str) -> str:
        return filled(value)


class ApprovalOut(BaseModel):
    version: str
    approver_name: str
    approved_on: date
    sha256: str | None
    text_number: int | None
    recorded_at: datetime


class RecordedApproval(ApprovalOut):
    recorded_by: str | None  # None: someone who has left the organization


class RetirementOut(BaseModel):
    reason: str
    retired_at: datetime


class PolicyOut(BaseModel):
    id: uuid.UUID
    title: str
    location_url: str | None
    template_key: str | None
    review_months: int
    created_at: datetime
    text_number: int | None  # the latest text; None while the policy is a link or empty
    latest: ApprovalOut | None
    next_review_on: date | None
    retired: RetirementOut | None


class TextInfo(BaseModel):
    number: int
    sha256: str
    note: str
    written_by: str | None  # None: someone who has left the organization
    written_at: datetime


class TextOut(TextInfo):
    body: str
    gaps: list[str]
    sections: list[str]  # headings in order; "" is what comes before the first one


class PolicyDetail(PolicyOut):
    text: TextOut | None  # the latest text
    texts: list[TextInfo]  # newest first
    approvals: list[RecordedApproval]  # newest first
    template_reviewed_by: str | None
    controls: list[ControlTitle]


# --- reads shared by the register, reminders, notices and the dossier ----------------------


def active_policies(session: Session, org: uuid.UUID) -> Sequence[Policy]:
    """Every policy of the organization that is not retired, by title."""
    return session.scalars(
        select(Policy)
        .outerjoin(
            PolicyRetirement,
            (PolicyRetirement.organization_id == Policy.organization_id)
            & (PolicyRetirement.policy_id == Policy.id),
        )
        .where(Policy.organization_id == org, PolicyRetirement.policy_id.is_(None))
        .order_by(Policy.title, Policy.id)
    ).all()


def latest_approvals(session: Session, org: uuid.UUID) -> dict[uuid.UUID, PolicyApproval]:
    """The approval in force for each policy: the last one recorded."""
    rows = session.scalars(
        select(PolicyApproval)
        .where(PolicyApproval.organization_id == org)
        .ext(distinct_on(PolicyApproval.policy_id))
        .order_by(
            PolicyApproval.policy_id, PolicyApproval.recorded_at.desc(), PolicyApproval.id.desc()
        )
    )
    return {r.policy_id: r for r in rows}


def _latest_numbers(session: Session, org: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = session.execute(
        select(PolicyText.policy_id, func.max(PolicyText.number))
        .where(PolicyText.organization_id == org)
        .group_by(PolicyText.policy_id)
    )
    return {policy_id: number for policy_id, number in rows}


def _policy(session: Session, org: uuid.UUID, policy_id: uuid.UUID) -> Policy:
    row = session.scalar(
        select(Policy).where(Policy.organization_id == org, Policy.id == policy_id)
    )
    if row is None:
        raise _error(404, "compliance.policy_not_found")
    return row


def _retirement(session: Session, org: uuid.UUID, policy_id: uuid.UUID) -> PolicyRetirement | None:
    return session.scalar(
        select(PolicyRetirement).where(
            PolicyRetirement.organization_id == org, PolicyRetirement.policy_id == policy_id
        )
    )


def _open_policy(session: Session, org: uuid.UUID, policy_id: uuid.UUID) -> Policy:
    """The policy, for a write: a retired one takes no more."""
    policy = _policy(session, org, policy_id)
    if _retirement(session, org, policy_id) is not None:
        raise _error(409, "compliance.policy_retired")
    return policy


def _latest_text(session: Session, org: uuid.UUID, policy_id: uuid.UUID) -> PolicyText | None:
    return session.scalar(
        select(PolicyText)
        .where(PolicyText.organization_id == org, PolicyText.policy_id == policy_id)
        .order_by(PolicyText.number.desc())
        .limit(1)
    )


def _controls_of(policy: Policy) -> tuple[str, ...]:
    template = policy_templates().get(policy.template_key or "")
    return (POLICY_CONTROL, *(template.controls if template else ()))


def _titles(session: Session, keys: Sequence[str]) -> list[ControlTitle]:
    found = {c.key: c for c in session.scalars(select(Control).where(Control.key.in_(keys)))}
    return [
        ControlTitle(key=k, title_es=found[k].title_es, title_en=found[k].title_en)
        for k in keys
        if k in found
    ]


def _policy_out(
    policy: Policy,
    latest: PolicyApproval | None,
    text_number: int | None,
    retirement: PolicyRetirement | None = None,
) -> PolicyOut:
    return PolicyOut(
        id=policy.id,
        title=policy.title,
        location_url=policy.location_url,
        template_key=policy.template_key,
        review_months=policy.review_months,
        created_at=policy.created_at,
        text_number=text_number,
        latest=ApprovalOut.model_validate(latest, from_attributes=True) if latest else None,
        next_review_on=add_months(latest.approved_on, policy.review_months) if latest else None,
        retired=RetirementOut.model_validate(retirement, from_attributes=True)
        if retirement
        else None,
    )


# --- templates and the register ------------------------------------------------------------


@router.get("/policy-templates")
def list_policy_templates(
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
    locale: Language | None = None,
) -> list[PolicyTemplateOut]:
    """The templates in the language asked for, or in the organization's."""
    profile = organization_profile(session, member.organization_id)
    name, locale = profile.name, locale or profile.locale
    return [
        PolicyTemplateOut(
            key=t.key,
            title=t.text(locale).title,
            purpose=t.text(locale).purpose,
            body=body_for(t, locale, name),
            review_months=t.review_months,
            reviewed_by=t.reviewed_by,
            controls=_titles(session, (POLICY_CONTROL, *t.controls)),
        )
        for t in policy_templates().values()
    ]


@router.post("/policies", status_code=201)
def create_policy(
    body: PolicyIn, member: Annotated[Member, Depends(require_role(Role.ADMIN))], session: DbSession
) -> PolicyOut:
    org = member.organization_id
    template = None
    if body.template_key is not None:
        template = policy_templates().get(body.template_key)
        if template is None:
            raise _error(404, "compliance.policy_template_not_found")
    profile = organization_profile(session, org)
    language = body.locale or profile.locale
    title = body.title or (template.text(language).title if template else "")
    policy = Policy(
        organization_id=org,
        title=title,
        location_url=body.location_url,
        template_key=body.template_key,
        review_months=body.review_months,
        created_by=member.user_id,
    )
    session.add(policy)
    session.flush()
    session.refresh(policy)
    record(
        session,
        organization_id=org,
        action="policy.created",
        target_type="policy",
        target_id=str(policy.id),
        actor_user_id=member.user_id,
        metadata={"template": body.template_key} if body.template_key else None,
    )
    number = None
    if template is not None:
        text = body_for(template, language, profile.name)
        number = _save(session, member, policy.id, text, 1, "")
    return _policy_out(policy, None, number)


@router.get("/policies")
def list_policies(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[PolicyOut]:
    return policies(session, member.organization_id)


def policies(session: Session, org: uuid.UUID) -> list[PolicyOut]:
    """The register, for the app and for API keys."""
    latest = latest_approvals(session, org)
    numbers = _latest_numbers(session, org)
    return [
        _policy_out(p, latest.get(p.id), numbers.get(p.id)) for p in active_policies(session, org)
    ]


@router.get("/retired-policies")
def list_retired_policies(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[PolicyOut]:
    org = member.organization_id
    latest = latest_approvals(session, org)
    numbers = _latest_numbers(session, org)
    rows = session.execute(
        select(Policy, PolicyRetirement)
        .join(
            PolicyRetirement,
            (PolicyRetirement.organization_id == Policy.organization_id)
            & (PolicyRetirement.policy_id == Policy.id),
        )
        .where(Policy.organization_id == org)
        .order_by(PolicyRetirement.retired_at.desc(), Policy.id)
    )
    return [_policy_out(p, latest.get(p.id), numbers.get(p.id), r) for p, r in rows]


# --- one policy ----------------------------------------------------------------------------


@router.get("/policies/{policy_id}")
def read_policy(
    policy_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> PolicyDetail:
    return _detail(session, member.organization_id, policy_id)


def _detail(session: Session, org: uuid.UUID, policy_id: uuid.UUID) -> PolicyDetail:
    policy = _policy(session, org, policy_id)
    # Bodies stay in the database: only the latest is read, the rest one at a time.
    texts = session.execute(
        select(
            PolicyText.number,
            PolicyText.sha256,
            PolicyText.note,
            PolicyText.written_by,
            PolicyText.written_at,
        )
        .where(PolicyText.organization_id == org, PolicyText.policy_id == policy_id)
        .order_by(PolicyText.number.desc())
    ).all()
    approvals = session.scalars(
        select(PolicyApproval)
        .where(PolicyApproval.organization_id == org, PolicyApproval.policy_id == policy_id)
        .order_by(PolicyApproval.recorded_at.desc(), PolicyApproval.id.desc())
    ).all()
    emails = current_emails(
        session, {t.written_by for t in texts} | {a.recorded_by for a in approvals}
    )
    latest = _latest_text(session, org, policy_id)
    base = _policy_out(
        policy,
        approvals[0] if approvals else None,
        latest.number if latest else None,
        _retirement(session, org, policy_id),
    )
    template = policy_templates().get(policy.template_key or "")
    return PolicyDetail(
        **base.model_dump(),
        text=_text_out(latest, emails.get(latest.written_by)) if latest else None,
        texts=[
            TextInfo(
                number=t.number,
                sha256=t.sha256,
                note=t.note,
                written_by=emails.get(t.written_by),
                written_at=t.written_at,
            )
            for t in texts
        ],
        approvals=[
            RecordedApproval(
                **ApprovalOut.model_validate(a, from_attributes=True).model_dump(),
                recorded_by=emails.get(a.recorded_by),
            )
            for a in approvals
        ],
        template_reviewed_by=template.reviewed_by if template else None,
        controls=_titles(session, _controls_of(policy)),
    )


def _text_out(row: PolicyText, author: str | None) -> TextOut:
    return TextOut(
        number=row.number,
        sha256=row.sha256,
        note=row.note,
        written_by=author,
        written_at=row.written_at,
        body=row.body,
        gaps=gaps(row.body),
        sections=[s.heading for s in sections(row.body)],
    )


@router.get("/policies/{policy_id}/texts/{number}")
def read_policy_text(
    policy_id: uuid.UUID,
    number: int,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> TextOut:
    row = session.scalar(
        select(PolicyText).where(
            PolicyText.organization_id == member.organization_id,
            PolicyText.policy_id == policy_id,
            PolicyText.number == min(number, 2**31 - 1),
        )
    )
    if row is None:
        raise _error(404, "compliance.policy_text_not_found")
    return _text_out(row, current_emails(session, [row.written_by]).get(row.written_by))


def _save(
    session: Session, member: Member, policy_id: uuid.UUID, body: str, number: int, note: str
) -> int:
    """Store the text under this number, or 409 when someone else took it first."""
    org = member.organization_id
    stored = session.scalar(
        insert(PolicyText)
        .values(
            id=uuid.uuid4(),
            organization_id=org,
            policy_id=policy_id,
            number=number,
            body=body,
            sha256=digest(body),
            note=note,
            written_by=member.user_id,
        )
        .on_conflict_do_nothing(index_elements=["organization_id", "policy_id", "number"])
        .returning(PolicyText.number)
    )
    if stored is None:
        raise _error(409, "compliance.policy_text_stale")
    record(
        session,
        organization_id=org,
        action="policy.text_saved",
        target_type="policy",
        target_id=str(policy_id),
        actor_user_id=member.user_id,
        metadata={"number": number},
    )
    return number


@router.post("/policies/{policy_id}/texts", status_code=201)
def save_policy_text(
    policy_id: uuid.UUID,
    body: TextIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> PolicyDetail:
    org = member.organization_id
    _open_policy(session, org, policy_id)
    latest = _latest_text(session, org, policy_id)
    if body.based_on != (latest.number if latest else 0):
        raise _error(409, "compliance.policy_text_stale")
    if latest is None or latest.body != body.body:
        _save(session, member, policy_id, body.body, body.based_on + 1, body.note)
    return _detail(session, org, policy_id)


@router.post("/policies/{policy_id}/approvals", status_code=201)
def approve_policy(
    policy_id: uuid.UUID,
    body: ApprovalIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> PolicyOut:
    org = member.organization_id
    policy = _open_policy(session, org, policy_id)
    # A day of margin: the approver's calendar may be ahead of the server's.
    if body.approved_on > local_today() + timedelta(days=1):
        raise _error(422, "compliance.policy_approval_future")
    text = _latest_text(session, org, policy_id)
    if body.text_number != (text.number if text else None):
        raise _error(409, "compliance.policy_text_stale")
    sha256 = body.sha256
    if text is not None:
        if gaps(text.body):
            raise _error(409, "compliance.policy_has_gaps")
        used = session.scalar(
            select(PolicyApproval.id)
            .where(
                PolicyApproval.organization_id == org,
                PolicyApproval.policy_id == policy_id,
                PolicyApproval.version == body.version,
            )
            .limit(1)
        )
        if used is not None:
            raise _error(409, "compliance.policy_version_used")
        sha256 = text.sha256
    approval = PolicyApproval(
        organization_id=org,
        policy_id=policy.id,
        version=body.version,
        sha256=sha256,
        text_number=text.number if text else None,
        approver_name=body.approver_name,
        approved_on=body.approved_on,
        recorded_by=member.user_id,
    )
    session.add(approval)
    session.flush()
    session.refresh(approval)
    email, lang = signer(session, member.organization_id, member.user_id)
    statement = _say(
        lang,
        "policy_approved",
        title=policy.title,
        version=body.version,
        approver=body.approver_name,
        date=body.approved_on.isoformat(),
        email=email,
    )
    if text is not None:
        statement += _say(lang, "policy_text", number=text.number)
    if sha256:
        statement += _say(lang, "policy_hash", sha256=sha256)
    control, *more = _controls_of(policy)
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=control,
        more_controls=more,
        title=_say(lang, "policy_title", title=policy.title),
        statement=statement,
        reference_url=policy.location_url if text is None else None,
    )
    record(
        session,
        organization_id=org,
        action="policy.approved",
        target_type="policy",
        target_id=str(policy.id),
        actor_user_id=member.user_id,
        metadata={"version": body.version, **({"number": text.number} if text else {})},
    )
    return _policy_out(policy, approval, text.number if text else None)


@router.post("/policies/{policy_id}/retirement", status_code=201)
def retire_policy(
    policy_id: uuid.UUID,
    body: RetirementIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> PolicyDetail:
    org = member.organization_id
    _open_policy(session, org, policy_id)
    retired = session.scalar(
        insert(PolicyRetirement)
        .values(
            organization_id=org,
            policy_id=policy_id,
            reason=body.reason,
            retired_by=member.user_id,
        )
        .on_conflict_do_nothing(index_elements=["organization_id", "policy_id"])
        .returning(PolicyRetirement.policy_id)
    )
    if retired is None:  # someone else retired it a moment ago
        raise _error(409, "compliance.policy_retired")
    record(
        session,
        organization_id=org,
        action="policy.retired",
        target_type="policy",
        target_id=str(policy_id),
        actor_user_id=member.user_id,
    )
    return _detail(session, org, policy_id)
