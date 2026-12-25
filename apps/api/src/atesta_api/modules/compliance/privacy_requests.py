"""Requests to exercise data protection rights, with their deadline (privacy-register spec, #610).

The register holds a reference, never who the person is. The deadline comes from the official time
limits in `privacy_rules.yaml` and is stored with the request.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal, cast

from atesta_core.dates import add_months
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.privacy import PRIVACY_CONTROL, activity_row
from atesta_api.modules.compliance.privacy_models import PrivacyRequest, PrivacyRequestUpdate
from atesta_api.modules.compliance.privacy_rules import find, privacy_rules
from atesta_api.modules.compliance.suppliers import _not_future
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, person, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(prefix="/api/v1/orgs/{org_id}/privacy/requests", tags=["compliance"])

type EntryKind = Literal["note", "identity_asked", "identity_confirmed", "extended", "answered"]
type RequestOutcome = Literal["granted", "partial", "refused", "no_data", "forwarded"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class PrivacyRequestIn(BaseModel):
    reference: str = Field(min_length=1, max_length=100)
    right: str = Field(max_length=50)
    received_on: date
    channel: str = Field(default="", max_length=200)
    activity_id: uuid.UUID | None = None

    _required = field_validator("reference")(filled)
    _optional = field_validator("channel")(collapse)
    _past = field_validator("received_on")(_not_future)

    @field_validator("right")
    @classmethod
    def official(cls, value: str) -> str:
        if find(privacy_rules().rights, value) is None:
            raise ValueError("unknown right")
        return value


class RequestEntryIn(BaseModel):
    kind: EntryKind
    happened_on: date
    note: str = Field(default="", max_length=2000)
    outcome: RequestOutcome | None = None

    _optional = field_validator("note")(collapse)
    _past = field_validator("happened_on")(_not_future)

    @model_validator(mode="after")
    def coherent(self) -> "RequestEntryIn":
        if (self.kind == "answered") != (self.outcome is not None):
            raise ValueError("an answer has its outcome, and only it does")
        explained = self.kind in ("identity_asked", "identity_confirmed")
        if not self.note and not explained and self.outcome != "granted":
            raise ValueError("this entry needs text")
        return self


class RequestEntryOut(BaseModel):
    kind: EntryKind
    happened_on: date
    note: str
    outcome: RequestOutcome | None
    due_on: date | None
    recorded_at: datetime


class PrivacyRequestSummary(BaseModel):
    id: uuid.UUID
    reference: str
    right: str
    received_on: date
    due_on: date  # after the extension, when there is one
    extended: bool
    waiting_identity: bool  # asked for and not confirmed yet
    answered_on: date | None
    outcome: RequestOutcome | None
    late: bool | None  # None until it is answered


class PrivacyRequestOut(PrivacyRequestSummary):
    channel: str
    activity_id: uuid.UUID | None
    activity_name: str | None
    extendable_until: date | None  # None once extended or answered
    entries: list[RequestEntryOut]  # in the order they happened


def _entries(
    session: Session, org: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[PrivacyRequestUpdate]]:
    out: dict[uuid.UUID, list[PrivacyRequestUpdate]] = defaultdict(list)
    for row in session.scalars(
        select(PrivacyRequestUpdate)
        .where(
            PrivacyRequestUpdate.organization_id == org, PrivacyRequestUpdate.request_id.in_(ids)
        )
        .order_by(
            PrivacyRequestUpdate.happened_on,
            PrivacyRequestUpdate.recorded_at,
            PrivacyRequestUpdate.id,
        )
    ):
        out[row.request_id].append(row)
    return out


def _summary(request: PrivacyRequest, entries: list[PrivacyRequestUpdate]) -> PrivacyRequestSummary:
    extension = next((e for e in entries if e.kind == "extended"), None)
    answer = next((e for e in entries if e.kind == "answered"), None)
    due = extension.due_on if extension is not None and extension.due_on else request.due_on
    identity = [e.kind for e in entries if e.kind in ("identity_asked", "identity_confirmed")]
    return PrivacyRequestSummary(
        id=request.id,
        reference=request.reference,
        right=request.right,
        received_on=request.received_on,
        due_on=due,
        extended=extension is not None,
        waiting_identity=answer is None and identity[-1:] == ["identity_asked"],
        answered_on=answer.happened_on if answer else None,
        outcome=cast(RequestOutcome, answer.outcome) if answer else None,
        late=answer.happened_on > due if answer else None,
    )


def _request(session: Session, org: uuid.UUID, request_id: uuid.UUID) -> PrivacyRequest:
    row = session.scalar(
        select(PrivacyRequest).where(
            PrivacyRequest.organization_id == org, PrivacyRequest.id == request_id
        )
    )
    if row is None:
        raise _error(404, "compliance.privacy_request_not_found")
    return row


def _out(session: Session, org: uuid.UUID, request_id: uuid.UUID) -> PrivacyRequestOut:
    request = _request(session, org, request_id)
    entries = _entries(session, org, [request_id])[request_id]
    summary = _summary(request, entries)
    activity = activity_row(session, org, request.activity_id) if request.activity_id else None
    return PrivacyRequestOut(
        **summary.model_dump(),
        channel=request.channel,
        activity_id=request.activity_id,
        activity_name=activity.version.name if activity else None,
        extendable_until=None if summary.extended or summary.answered_on else request.due_on,
        entries=[RequestEntryOut.model_validate(e, from_attributes=True) for e in entries],
    )


def privacy_request_summaries(session: Session, org: uuid.UUID) -> list[PrivacyRequestSummary]:
    """Open requests first by deadline, then the answered ones, latest answer first."""
    requests = session.scalars(
        select(PrivacyRequest).where(PrivacyRequest.organization_id == org)
    ).all()
    entries = _entries(session, org, [r.id for r in requests])
    summaries = [_summary(r, entries[r.id]) for r in requests]
    pending = sorted((s for s in summaries if s.answered_on is None), key=lambda s: s.due_on)
    answered = [s for s in summaries if s.answered_on is not None]
    return pending + sorted(answered, key=lambda s: s.answered_on or s.due_on, reverse=True)


@dataclass(frozen=True, slots=True)
class RequestDue:
    request_id: uuid.UUID
    title: str
    due_on: date


def request_dues(session: Session, org: uuid.UUID) -> list[RequestDue]:
    return [
        RequestDue(s.id, s.reference, s.due_on)
        for s in privacy_request_summaries(session, org)
        if s.answered_on is None
    ]


@router.get("")
def list_privacy_requests(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[PrivacyRequestSummary]:
    return privacy_request_summaries(session, member.organization_id)


@router.post("", status_code=201)
def create_privacy_request(
    body: PrivacyRequestIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> PrivacyRequestOut:
    org = member.organization_id
    if body.activity_id is not None:
        activity_row(session, org, body.activity_id)
    request = PrivacyRequest(
        organization_id=org,
        recorded_by=member.user_id,
        due_on=add_months(body.received_on, privacy_rules().response.months),
        **body.model_dump(),
    )
    session.add(request)
    session.flush()
    record(
        session,
        organization_id=org,
        action="privacy_request.created",
        target_type="privacy_request",
        target_id=str(request.id),
        actor_user_id=member.user_id,
        metadata={"right": body.right},
    )
    return _out(session, org, request.id)


@router.get("/{request_id}")
def read_privacy_request(
    request_id: uuid.UUID, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> PrivacyRequestOut:
    return _out(session, member.organization_id, request_id)


def _attest(
    session: Session, member: Member, request: PrivacyRequest, summary: PrivacyRequestSummary
) -> None:
    """The answer as evidence: the right, the dates and the outcome, and no detail of the person."""
    email, locale = person(session, member.user_id)
    lang: Locale = "en" if locale == "en" else "es"

    def say(key: str, **values: object) -> str:
        return message(lang, f"privacy.{key}").format(**values)

    rule = find(privacy_rules().rights, request.right)
    label = request.right if rule is None else rule.title_en if lang == "en" else rule.title_es
    record_attestation(
        session,
        organization_id=member.organization_id,
        author=member.user_id,
        control_key=PRIVACY_CONTROL,
        title=say("request_title", reference=request.reference),
        statement=say(
            "request_answered",
            reference=request.reference,
            right=label,
            received=summary.received_on.isoformat(),
            due=summary.due_on.isoformat(),
            answered=(summary.answered_on or summary.due_on).isoformat(),
            timing=say("late" if summary.late else "on_time"),
            outcome=say(f"request_outcome.{summary.outcome}"),
            email=email,
        ),
    )


@router.post("/{request_id}/entries", status_code=201)
def add_request_entry(
    request_id: uuid.UUID,
    body: RequestEntryIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> PrivacyRequestOut:
    org = member.organization_id
    request = _request(session, org, request_id)
    before = _summary(request, _entries(session, org, [request_id])[request_id])
    if before.answered_on is not None:
        raise _error(409, "compliance.privacy_request_answered")
    if body.happened_on < request.received_on:
        raise _error(422, "compliance.privacy_entry_before_request")
    due = None
    if body.kind == "extended":
        if before.extended:
            raise _error(409, "compliance.privacy_request_extended")
        if body.happened_on > request.due_on:
            raise _error(422, "compliance.privacy_extension_late")
        times = privacy_rules().response
        due = add_months(request.received_on, times.months + times.extension_months)
    # Two people answering at once: the unique partial index keeps the first (append-only tables
    # give no row to lock).
    saved = session.execute(
        insert(PrivacyRequestUpdate)
        .values(
            id=uuid.uuid4(),
            organization_id=org,
            request_id=request_id,
            due_on=due,
            recorded_by=member.user_id,
            **body.model_dump(),
        )
        .on_conflict_do_nothing(
            index_elements=["organization_id", "request_id", "kind"],
            index_where=text("kind IN ('extended', 'answered')"),
        )
        .returning(PrivacyRequestUpdate.id)
    ).first()
    if saved is None and body.kind == "extended":
        raise _error(409, "compliance.privacy_request_extended")
    if saved is None:
        raise _error(409, "compliance.privacy_request_answered")
    if body.kind == "answered":
        _attest(
            session,
            member,
            request,
            _summary(request, _entries(session, org, [request_id])[request_id]),
        )
    record(
        session,
        organization_id=org,
        action=f"privacy_request.{body.kind}",
        target_type="privacy_request",
        target_id=str(request_id),
        actor_user_id=member.user_id,
        metadata={"outcome": body.outcome} if body.outcome else {},
    )
    return _out(session, org, request_id)
