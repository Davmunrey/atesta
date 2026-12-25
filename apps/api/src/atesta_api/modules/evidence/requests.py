"""Evidence asked for through a link, without an account (evidence-requests spec).

A contributor asks; whoever has the secret link answers once; a contributor then records the answer
as evidence or discards it. The token travels in the URL fragment and in request bodies, never in a
query string, and the API keeps only its SHA-256. The public endpoints read the request through the
named policy evidence_request_token_read, then write in the organization's context (ADR-012
amendment 18). What a stranger writes is untrusted (rule 5): it is shown as text, never logged, and
it is not evidence until a person of the organization says so (ADR-005).
"""

import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from atesta_core.dates import local_day
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.api import control_is_visible, control_titles
from atesta_api.modules.evidence.api import record_attestation, refuse_credential_link
from atesta_api.modules.evidence.models import EvidenceRequest, EvidenceRequestAnswer
from atesta_api.modules.evidence.schemas import CONTROL_CHARACTERS
from atesta_api.modules.identity.api import (
    ContextReason,
    Member,
    Role,
    bounded_route,
    enter_evidence_request_context,
    enter_org_context,
    is_stopped,
    normalize_email,
    organization_profile,
    require_role,
    signer,
    token_hash,
)
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import words

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["evidence"])
public_router = APIRouter(
    prefix="/api/v1/evidence-request",
    tags=["evidence"],
    route_class=bounded_route(
        64 * 1024,
        missing={"code": "evidence.request_length_required"},
        too_large={"code": "evidence.request_too_large"},
    ),
)

MAX_DAYS = 90
MAX_OPEN = 200
_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _clean(value: str, *, required: bool = True) -> str:
    text = value.replace("\r\n", "\n").strip()
    if (required and not text) or CONTROL_CHARACTERS.search(text):
        raise ValueError("this text is empty or has control characters")
    return text


def _one_line(value: str) -> str:
    """A name or a title: with line breaks it could pose as another part of the statement."""
    return _clean(" ".join(value.split()))


class EvidenceLinkDateIn(BaseModel):
    expires_on: date

    @field_validator("expires_on")
    @classmethod
    def within_reach(cls, value: date) -> date:
        if not 0 <= (value - local_today()).days <= MAX_DAYS:
            raise ValueError(f"the answer date is from today to {MAX_DAYS} days ahead")
        return value


class EvidenceRequestIn(EvidenceLinkDateIn):
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(default="", max_length=2000)

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _one_line(value)

    @field_validator("detail")
    @classmethod
    def detail_text(cls, value: str) -> str:
        return _clean(value, required=False)


class EvidenceAnswerOut(BaseModel):
    """What the person wrote, as text: nobody has checked it."""

    full_name: str
    email: str
    statement: str
    reference_url: str | None
    answered_at: datetime


class EvidenceRequestOut(BaseModel):
    id: uuid.UUID
    control_key: str
    control_title_es: str
    control_title_en: str
    title: str
    detail: str
    expires_on: date
    created_by: uuid.UUID
    created_at: datetime
    answer: EvidenceAnswerOut | None


class CreatedEvidenceRequest(EvidenceRequestOut):
    link: str  # shown once; the API keeps only the SHA-256 of the token


def _out(
    session: Session, rows: Sequence[EvidenceRequest], org: uuid.UUID
) -> list[EvidenceRequestOut]:
    titles = control_titles(session, {r.control_key for r in rows})
    answers = {
        a.request_id: EvidenceAnswerOut.model_validate(a, from_attributes=True)
        for a in session.scalars(
            select(EvidenceRequestAnswer).where(
                EvidenceRequestAnswer.organization_id == org,
                EvidenceRequestAnswer.request_id.in_([r.id for r in rows]),
            )
        )
    }
    return [
        EvidenceRequestOut(
            id=r.id,
            control_key=r.control_key,
            control_title_es=titles.get(r.control_key, (r.control_key, r.control_key))[0],
            control_title_en=titles.get(r.control_key, (r.control_key, r.control_key))[1],
            title=r.title,
            detail=r.detail,
            expires_on=r.expires_on,
            created_by=r.created_by,
            created_at=r.created_at,
            answer=answers.get(r.id),
        )
        for r in rows
    ]


def _audit(session: Session, row: EvidenceRequest, verb: str, actor: uuid.UUID | None) -> None:
    record(
        session,
        organization_id=row.organization_id,
        action=f"evidence_request.{verb}",
        target_type="evidence_request",
        target_id=str(row.id),
        actor_user_id=actor,
        metadata={"control_key": row.control_key},
    )


@router.post("/controls/{control_key}/evidence-requests", status_code=201)
def create_evidence_request(
    control_key: str,
    body: EvidenceRequestIn,
    request: Request,
    member: Contributor,
    session: DbSession,
) -> CreatedEvidenceRequest:
    if not control_is_visible(session, control_key):
        raise _error(404, "evidence.control_not_found")
    org = member.organization_id
    waiting = session.scalar(
        select(func.count()).where(
            EvidenceRequest.organization_id == org, EvidenceRequest.outcome.is_(None)
        )
    )
    if (waiting or 0) >= MAX_OPEN:
        raise _error(409, "evidence.requests_full")
    token = secrets.token_urlsafe(32)
    row = EvidenceRequest(
        organization_id=org,
        control_key=control_key,
        title=body.title,
        detail=body.detail,
        expires_on=body.expires_on,
        token_sha256=token_hash(token),
        created_by=member.user_id,
    )
    session.add(row)
    session.flush()
    session.refresh(row)
    _audit(session, row, "created", member.user_id)
    return _with_link(request, session, row, token)


def _with_link(
    request: Request, session: Session, row: EvidenceRequest, token: str
) -> CreatedEvidenceRequest:
    link = f"{request.app.state.web_base_url}/evidence#token={token}"  # fragment: never logged
    out = _out(session, [row], row.organization_id)[0]
    return CreatedEvidenceRequest(**out.model_dump(), link=link)


@router.post("/evidence-requests/{request_id}/link", status_code=201)
def replace_evidence_request_link(
    request_id: uuid.UUID,
    body: EvidenceLinkDateIn,
    request: Request,
    member: Contributor,
    session: DbSession,
) -> CreatedEvidenceRequest:
    """A new link with a new date; the earlier one stops working at once."""
    row = _open(session, member.organization_id, request_id)
    if _answer(session, row) is not None:
        raise _error(409, "evidence.request_already_answered")
    token = secrets.token_urlsafe(32)
    row.token_sha256, row.expires_on = token_hash(token), body.expires_on
    session.flush()
    _audit(session, row, "link_replaced", member.user_id)
    return _with_link(request, session, row, token)


@router.get("/evidence-requests")
def list_evidence_requests(
    member: Contributor, session: DbSession, control_key: str | None = None
) -> list[EvidenceRequestOut]:
    """The open ones: answered first, the one that has waited longest before, then those nobody has
    answered, soonest date first. An accepted answer is evidence and is read there."""
    query = select(EvidenceRequest).where(
        EvidenceRequest.organization_id == member.organization_id,
        EvidenceRequest.outcome.is_(None),
    )
    if control_key is not None:
        query = query.where(EvidenceRequest.control_key == control_key)
    rows = session.scalars(query.order_by(EvidenceRequest.expires_on, EvidenceRequest.id)).all()
    out = _out(session, rows, member.organization_id)
    answered = [(r.answer.answered_at, r) for r in out if r.answer]
    answered.sort(key=lambda pair: pair[0])
    return [r for _, r in answered] + [r for r in out if r.answer is None]


def _open(session: Session, org: uuid.UUID, request_id: uuid.UUID) -> EvidenceRequest:
    """An open request, locked: an answer and a decision on it run one at a time."""
    row = session.scalar(
        select(EvidenceRequest)
        .where(EvidenceRequest.organization_id == org, EvidenceRequest.id == request_id)
        .with_for_update()
    )
    if row is None:
        raise _error(404, "evidence.request_not_found")
    if row.outcome is not None:
        raise _error(409, "evidence.request_closed")
    return row


def _answer(session: Session, row: EvidenceRequest) -> EvidenceRequestAnswer | None:
    return session.scalar(
        select(EvidenceRequestAnswer).where(
            EvidenceRequestAnswer.organization_id == row.organization_id,
            EvidenceRequestAnswer.request_id == row.id,
        )
    )


def _close(
    session: Session,
    row: EvidenceRequest,
    member: Member,
    outcome: Literal["accepted", "discarded"],
    evidence_id: uuid.UUID | None = None,
) -> None:
    row.outcome, row.evidence_id = outcome, evidence_id
    row.closed_at, row.closed_by = datetime.now(UTC), member.user_id
    session.flush()
    _audit(session, row, outcome, member.user_id)


@router.post("/evidence-requests/{request_id}/accept", status_code=204)
def accept_evidence_answer(request_id: uuid.UUID, member: Contributor, session: DbSession) -> None:
    """The answer becomes a statement on the control, signed by who accepts it."""
    org = member.organization_id
    row = _open(session, org, request_id)
    answer = _answer(session, row)
    if answer is None:
        raise _error(409, "evidence.request_unanswered")
    if not control_is_visible(session, row.control_key):  # recorded, it would show nowhere
        raise _error(404, "evidence.control_not_found")
    email, lang = signer(session, org, member.user_id)
    evidence_id = record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=row.control_key,
        title=row.title,
        statement=words(lang, "evidence_request.statement").format(
            name=answer.full_name,
            email=answer.email,
            date=local_day(answer.answered_at).isoformat(),
            by=email,
            answer=answer.statement,
        ),
        reference_url=answer.reference_url,
    )
    _close(session, row, member, "accepted", evidence_id)


class EvidenceDiscardIn(BaseModel):
    answered: bool = Field(description="Whether the person has seen an answer and discards it")


@router.post("/evidence-requests/{request_id}/discard", status_code=204)
def discard_evidence_request(
    request_id: uuid.UUID, body: EvidenceDiscardIn, member: Contributor, session: DbSession
) -> None:
    """Cancels a request nobody has answered, or leaves out an answer that does not serve."""
    row = _open(session, member.organization_id, request_id)
    if not body.answered and _answer(session, row) is not None:
        raise _error(409, "evidence.request_already_answered")  # it arrived after they looked
    _close(session, row, member, "discarded")


# --- the public link ------------------------------------------------------------------------


class EvidenceRequestLinkIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class EvidenceAnswerIn(EvidenceRequestLinkIn):
    full_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320, pattern=_EMAIL)
    statement: str = Field(min_length=1, max_length=4000)
    reference_url: str | None = Field(
        default=None,
        min_length=9,
        max_length=2000,
        pattern=r"^https://[^\s\\@/?#:%<>^|\[\]]+(:\d{1,5})?([/?#]\S*)?$",
    )

    @field_validator("full_name")
    @classmethod
    def name(cls, value: str) -> str:
        return _one_line(value)

    @field_validator("statement")
    @classmethod
    def text(cls, value: str) -> str:
        return _clean(value)

    @field_validator("email")
    @classmethod
    def fold(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("reference_url")
    @classmethod
    def no_credential_link(cls, value: str | None) -> str | None:
        """Accepting the answer copies it into append-only evidence (rule 2, #256)."""
        return None if value is None else refuse_credential_link(value)


class PublicEvidenceRequest(BaseModel):
    organization_name: str
    title: str
    detail: str
    expires_on: date


def _by_token(session: Session, token: str, *, lock: bool) -> EvidenceRequest:
    """The request a valid link opens, in its organization's context."""
    digest = token_hash(token)
    enter_evidence_request_context(session, digest)
    found = session.execute(
        select(EvidenceRequest.id, EvidenceRequest.organization_id).where(
            EvidenceRequest.token_sha256 == digest
        )
    ).first()
    if found is None:
        raise _error(404, "evidence.request_link_invalid")
    enter_org_context(session, found.organization_id, ContextReason.EVIDENCE_REQUEST_LINK)
    query = select(EvidenceRequest).where(
        EvidenceRequest.organization_id == found.organization_id, EvidenceRequest.id == found.id
    )
    row = session.scalars(query.with_for_update() if lock else query).one()
    if row.token_sha256 != digest:  # replaced while this request waited for the lock
        raise _error(404, "evidence.request_link_invalid")
    if is_stopped(session, row.organization_id):
        raise _error(410, "evidence.request_link_closed")
    if _answer(session, row) is not None:
        raise _error(410, "evidence.request_answered")
    if row.outcome is not None or row.expires_on < local_today():
        raise _error(410, "evidence.request_link_closed")
    return row


@public_router.post("/link")
def read_evidence_request_link(
    body: EvidenceRequestLinkIn, session: DbSession
) -> PublicEvidenceRequest:
    row = _by_token(session, body.token, lock=False)
    return PublicEvidenceRequest(
        organization_name=organization_profile(session, row.organization_id).name,
        title=row.title,
        detail=row.detail,
        expires_on=row.expires_on,
    )


@public_router.post("/answer", status_code=204)
def answer_evidence_request(body: EvidenceAnswerIn, session: DbSession) -> None:
    """Writes once; the answer is never shown again to whoever has the link."""
    row = _by_token(session, body.token, lock=True)
    session.add(
        EvidenceRequestAnswer(
            organization_id=row.organization_id,
            request_id=row.id,
            full_name=body.full_name,
            email=body.email,
            statement=body.statement,
            reference_url=body.reference_url,
        )
    )
    session.flush()
    _audit(session, row, "answered", None)
