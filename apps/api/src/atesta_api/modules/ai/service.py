"""One draft: who may ask, what it may cost, the call and the checks on what comes back
(ai-drafts spec, ADR-010).

The caller chooses the passages, and what comes back is a proposal that the caller never records.
"""

import json
import logging
import secrets
import threading
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from atesta_core.ai_text import Part, Passage, frame, invalid_sources, redact, unsupported
from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from atesta_api.modules.ai.models import AiRequest, AiSetting
from atesta_api.modules.ai.prompts import RULES, TASKS, VERSIONS, Purpose
from atesta_api.modules.ai.provider import Provider, ProviderError, Reply, current_provider
from atesta_api.modules.billing.api import has_plan
from atesta_api.modules.identity.api import (
    ContextReason,
    Member,
    can_contribute,
    enter_org_context,
)
from atesta_api.platform.audit import record

log = logging.getLogger("atesta.ai")

MAX_PASSAGE = 4000  # characters
MAX_SENT = 24_000
AT_ONCE = 4  # drafts being written per process: each one holds a thread
NEAR_LIMIT = 80  # percent
_slots = threading.BoundedSemaphore(AT_ONCE)
_writing: set[uuid.UUID] = set()  # who has one being written: one person never fills the places
_guard = threading.Lock()


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class AiDraftPart(BaseModel):
    kind: str
    text: str
    sources: list[str]  # ids of AiDraftSource


class AiDraftSource(BaseModel):
    """A passage the draft rests on, as it was sent."""

    id: str
    about: str
    text: str


class AiDraft(BaseModel):
    """A proposal: nothing of it is recorded."""

    enough: bool  # False: the records do not say enough, and there is no draft
    parts: list[AiDraftPart]
    sources: list[AiDraftSource]  # those that the parts cite
    to_check: list[str]  # figures and links of the draft that no source has

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.parts)


@dataclass(frozen=True, slots=True)
class Ask:
    purpose: Purpose
    target_id: uuid.UUID
    passages: Sequence[Passage]
    kinds: tuple[str, ...] = ("text",)
    language: str = "English"
    question: str | None = None  # what is asked: framed as data, and never a source
    refuses: Callable[[str], bool] | None = None  # what the whole text may not say
    max_length: int = 6000


# --- what an organization decided and has used -----------------------------------------------


def latest_setting(session: Session, org: uuid.UUID) -> AiSetting | None:
    return session.scalar(
        select(AiSetting)
        .where(AiSetting.organization_id == org)
        .order_by(AiSetting.set_at.desc(), AiSetting.id.desc())
        .limit(1)
    )


def turned_on(session: Session, org: uuid.UUID, provider: Provider) -> AiSetting | None:
    """The decision in force. It was about one provider: another one needs a new decision."""
    setting = latest_setting(session, org)
    return setting if setting and setting.enabled and setting.provider == provider.name else None


def in_plan(session: Session, org: uuid.UUID, provider: Provider) -> bool:
    """A trial spends nothing: anybody can open one, and the provider's account is one for all."""
    return provider.free or has_plan(session, org)


def require_ai(session: Session, member: Member) -> Provider:
    """The provider, or why there is no draft. A route calls it before it reads any record."""
    org = member.organization_id
    provider = current_provider()
    if provider is None:
        raise _error(409, "ai.unavailable")
    if not in_plan(session, org, provider):
        raise _error(409, "ai.needs_plan")
    if turned_on(session, org, provider) is None:
        raise _error(409, "ai.off")
    return provider


@contextmanager
def _place(person: uuid.UUID) -> Iterator[None]:
    """One of the places of this process, and only one for each person."""
    with _guard:
        if person in _writing or not _slots.acquire(blocking=False):
            raise _error(503, "ai.busy")
        _writing.add(person)
    try:
        yield
    finally:
        with _guard:
            _writing.discard(person)
            _slots.release()


def used_micros(session: Session, org: uuid.UUID) -> int:
    """Spent or reserved since the month began, in UTC."""
    spent = session.scalar(
        select(func.sum(AiRequest.cost_micros)).where(
            AiRequest.organization_id == org,
            AiRequest.created_at >= func.date_trunc("month", func.now(), "UTC"),
        )
    )
    return int(spent or 0)


# --- one draft ---------------------------------------------------------------------------------


def _within(passages: Sequence[Passage]) -> list[Passage]:
    """Without personal data and within what is sent, the first ones first."""
    out, room = [], MAX_SENT
    for passage in passages:
        cut = redact(passage.text).strip()[: min(MAX_PASSAGE, room)]
        if cut:
            out.append(replace(passage, about=redact(passage.about), text=cut))
            room -= len(cut)
    return out


def _schema(kinds: tuple[str, ...]) -> dict[str, Any]:
    part = {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(kinds)},
            "sources": {"type": "array", "items": {"type": "string"}},
            "text": {"type": "string"},
        },
        "required": ["kind", "sources", "text"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"parts": {"type": "array", "items": part}},
        "required": ["parts"],
        "additionalProperties": False,
    }


class _RejectedError(Exception):
    """The reason is one word of ours, for the log."""


def _printable(value: str) -> str:
    """Any space is a space, and what cannot be seen is left out."""
    seen = (c if c == "\n" or c.isprintable() else " " if c.isspace() else "" for c in value)
    return "".join(seen).strip()


def _checked(ask: Ask, passages: Sequence[Passage], answer: str) -> list[Part]:
    """The parts, or `_RejectedError`: one bad part rejects them all (ADR-010)."""
    try:
        parts = [
            Part(p["kind"], _printable(p["text"]), tuple(p["sources"]))
            for p in json.loads(answer)["parts"]
        ]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise _RejectedError("format") from None
    if any(not isinstance(s, str) for p in parts for s in p.sources):
        raise _RejectedError("format")
    if any(p.kind not in ask.kinds for p in parts):
        raise _RejectedError("kind")
    if invalid_sources(parts, len(passages)):
        raise _RejectedError("sources")
    whole = "\n\n".join(p.text for p in parts)
    if len(whole) > ask.max_length:
        raise _RejectedError("length")
    if ask.refuses and ask.refuses(whole):
        raise _RejectedError("verdict")
    return parts


def _draft(passages: Sequence[Passage], parts: Sequence[Part]) -> AiDraft:
    cited = {s for p in parts for s in p.sources}
    return AiDraft(
        enough=bool(parts),
        parts=[
            AiDraftPart(kind=p.kind, text=p.text, sources=list(dict.fromkeys(p.sources)))
            for p in parts
        ],
        sources=[
            AiDraftSource(id=f"S{n}", about=p.about, text=p.text)
            for n, p in enumerate(passages, start=1)
            if f"S{n}" in cited
        ],
        to_check=unsupported(
            "\n".join(p.text for p in parts), [t for p in passages for t in (p.about, p.text)]
        ),
    )


def _reserve(session: Session, org: uuid.UUID, provider: Provider, row: AiRequest) -> None:
    """Add the request with the most it can cost, unless that goes over the month's limit. One at a
    time per organization: the lock lasts until the commit."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"ai:{org}"}
    )
    used = used_micros(session, org) + row.cost_micros
    if used > provider.limit_micros:
        raise _error(409, "ai.limit_reached")
    session.add(row)
    session.flush()
    if used * 100 > provider.limit_micros * NEAR_LIMIT:
        log.warning("ai.near_limit organization=%s request=%s", org, row.id)


def _settle(session: Session, member: Member, row_id: uuid.UUID, state: str, **spent: int) -> bool:
    """Close the request in a transaction of its own, and say whether the person may still see it:
    the access may have ended meanwhile."""
    org = member.organization_id
    enter_org_context(session, org, ContextReason.MEMBERSHIP)
    row = session.get_one(AiRequest, row_id)
    row.state, row.settled_at = state, _now(session)
    for key, value in spent.items():
        setattr(row, key, value)
    record(
        session,
        organization_id=org,
        action="ai.drafted",
        target_type="ai_request",
        target_id=str(row.id),
        actor_user_id=member.user_id,
        metadata={"purpose": row.purpose, "outcome": state},
    )
    may_see = can_contribute(session, org, member.user_id)
    session.commit()
    return may_see


def _now(session: Session) -> datetime:
    now: datetime = session.execute(select(func.clock_timestamp())).scalar_one()
    return now


def draft(session: Session, member: Member, ask: Ask) -> AiDraft:
    """Ask for a draft. It commits: no transaction stays open while the model writes, so the caller
    reads what it needs before and records nothing after."""
    org = member.organization_id
    provider = require_ai(session, member)
    passages = _within(ask.passages)
    mark = secrets.token_hex(8)
    system = RULES.format(mark=mark) + "\n" + TASKS[ask.purpose].format(language=ask.language)
    framed = frame(passages, mark)
    if ask.question is not None:
        asked = Passage("question", "What the client asks", redact(ask.question)[:MAX_PASSAGE])
        framed = f"{frame([asked], mark, 'Q')}\n\n{framed}"
    schema = _schema(ask.kinds)
    row = AiRequest(
        id=uuid.uuid4(),
        organization_id=org,
        purpose=ask.purpose,
        target_id=ask.target_id,
        prompt_version=VERSIONS[ask.purpose],
        model=provider.model,
        passage_keys=[p.key for p in passages],
        state="started",
        cost_micros=provider.most_micros(system, framed, json.dumps(schema)) if passages else 0,
        requested_by=member.user_id,
    )
    if not passages:  # nothing to write from: the model is not called
        session.add(row)
        session.commit()
        _settle(session, member, row.id, "insufficient")
        return _draft([], [])
    with _place(member.user_id):
        _reserve(session, org, provider, row)
        session.commit()
        reply = _call(session, member, provider, row.id, (system, framed, schema))
    return _read(session, member, provider, row.id, ask, passages, reply)


def _call(
    session: Session,
    member: Member,
    provider: Provider,
    row_id: uuid.UUID,
    sent: tuple[str, str, dict[str, Any]],
) -> Reply:
    try:
        return provider.ask(*sent)
    except ProviderError as failed:
        log.warning("ai.failed request=%s reason=%s", row_id, failed)
        # Without its count of tokens, the reservation stays: it may have been billed.
        _settle(
            session, member, row_id, "failed", **({"cost_micros": 0} if failed.unbilled else {})
        )
        raise _error(503, "ai.provider_unavailable") from None


def _read(
    session: Session,
    member: Member,
    provider: Provider,
    row_id: uuid.UUID,
    ask: Ask,
    passages: Sequence[Passage],
    reply: Reply,
) -> AiDraft:
    spent = {
        "tokens_in": reply.tokens_in,
        "tokens_out": reply.tokens_out,
        "cost_micros": provider.cost_micros(reply.tokens_in, reply.tokens_out),
    }
    try:
        parts = _checked(ask, passages, reply.text)
    except _RejectedError as why:
        log.warning("ai.rejected request=%s reason=%s", row_id, why)
        _settle(session, member, row_id, "rejected", **spent)
        raise _error(422, "ai.rejected") from None
    if not _settle(session, member, row_id, "answered" if parts else "insufficient", **spent):
        raise _error(403, "identity.forbidden")
    return _draft(passages, parts)
