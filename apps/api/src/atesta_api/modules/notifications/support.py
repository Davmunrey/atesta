"""A conversation with the Atesta team (customer-experience spec, issue 718; ADR-017 amendment 1).

A person writes from the app and the team answers in the operator portal. Whoever wrote last says
who it waits for, and only the customer marks it as solved. The person who opened it, the owners
and the administrators read it. The team reads what customers write here and nothing else of
theirs: beside the message it gets the page's path, without its parameters, and an error's code.
Messages are customer content: never logged, emailed or copied into an audit event.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.headerregistry import Address
from typing import Annotated, Literal, cast

from atesta_core.dates import local_day, next_workday
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import column, func, insert, select, table, text
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import Member, Role, require_member_in_dialogue
from atesta_api.modules.notifications.config import mail_config
from atesta_api.modules.notifications.mail import compose_to_outsider
from atesta_api.modules.notifications.models import SupportMessage, SupportThread
from atesta_api.modules.notifications.service import (
    SUPPORT_ADDRESS,
    ServiceNoticeKind,
    queue_service_notice,
)
from atesta_api.modules.notifications.texts import day
from atesta_api.modules.notifications.texts import text as words
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.queue import defer

router = APIRouter(prefix="/api/v1/orgs/{org_id}/support", tags=["notifications"])

SUPPORT_TASK = "atesta:email_support_team"
MAX_BODY = 4000
DAILY = 30  # messages an organization writes in 24 hours
type Turn = Literal["question", "answer", "solved"]
type ThreadStatus = Literal["waiting", "answered", "solved"]
STATUS: dict[Turn, ThreadStatus] = {
    "question": "waiting",
    "answer": "answered",
    "solved": "solved",
}
VERBS: dict[Turn, str] = {"question": "asked", "solved": "solved"}
Reader = Annotated[Member, Depends(require_member_in_dialogue)]


class SupportReplyIn(BaseModel):
    body: str

    @field_validator("body")
    @classmethod
    def body_text(cls, value: str) -> str:
        value = value.replace("\x00", "").strip()
        if not 1 <= len(value) <= MAX_BODY:
            raise ValueError(f"between 1 and {MAX_BODY} characters")
        return value


class SupportMessageIn(SupportReplyIn):
    page: Annotated[str, Field(pattern=r"^/[a-z0-9/_-]{0,199}$")] | None = None
    error_code: Annotated[str, Field(pattern=r"^[a-z0-9_.]{1,100}$")] | None = None


class SupportMessageOut(BaseModel):
    id: uuid.UUID
    turn: Turn
    body: str
    written_by: uuid.UUID | None  # nobody's name: the Atesta team
    written_at: datetime


class SupportThreadOut(BaseModel):
    id: uuid.UUID
    page: str | None
    error_code: str | None
    opened_by: uuid.UUID
    status: ThreadStatus
    answer_by: date | None  # while it waits for the team
    messages: list[SupportMessageOut]  # oldest first


class SupportOut(BaseModel):
    answer_by: date  # for a message written now
    threads: list[SupportThreadOut]  # the latest to move, first


def answer_by(written_at: datetime) -> date:
    """One working day, Monday to Friday in Spain. Public holidays are not taken into account."""
    return next_workday(local_day(written_at))


def _waiting_since(messages: Sequence[tuple[str, datetime]]) -> datetime | None:
    """When the customer began to wait: the first question after the team's last word."""
    since = None
    for turn, written_at in messages:
        since = (since or written_at) if turn == "question" else None
    return since


def _read(session: Session, member: Member) -> list[SupportThreadOut]:
    query = select(SupportThread).where(SupportThread.organization_id == member.organization_id)
    if member.role not in (Role.OWNER, Role.ADMIN):
        query = query.where(SupportThread.opened_by == member.user_id)
    threads = session.scalars(query).all()
    messages: dict[uuid.UUID, list[SupportMessage]] = defaultdict(list)
    for m in session.scalars(
        select(SupportMessage)
        .where(
            SupportMessage.organization_id == member.organization_id,
            SupportMessage.thread_id.in_([t.id for t in threads]),
        )
        .order_by(SupportMessage.written_at, SupportMessage.id)
    ):
        messages[m.thread_id].append(m)
    out = []
    for t in threads:
        since = _waiting_since([(m.turn, m.written_at) for m in messages[t.id]])
        out.append(
            SupportThreadOut(
                id=t.id,
                page=t.page,
                error_code=t.error_code,
                opened_by=t.opened_by,
                status=STATUS[cast(Turn, messages[t.id][-1].turn)],
                answer_by=answer_by(since) if since else None,
                messages=[
                    SupportMessageOut.model_validate(m, from_attributes=True)
                    for m in messages[t.id]
                ],
            )
        )
    return sorted(out, key=lambda t: t.messages[-1].written_at, reverse=True)


def _find(session: Session, member: Member, thread_id: uuid.UUID) -> SupportThreadOut:
    """One the reader may see; turns on it run one at a time until the transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"support:{thread_id}"},
    )
    found = next((t for t in _read(session, member) if t.id == thread_id), None)
    if found is None:
        raise HTTPException(404, detail={"code": "notifications.support_not_found"})
    return found


def _write(
    session: Session, member: Member, thread_id: uuid.UUID, turn: Turn, body: str = ""
) -> None:
    """Add the turn and its audit event, without its text; the team hears of a question."""
    org = member.organization_id
    if turn == "question":
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"support_limit:{org}"},
        )
        written = session.scalar(
            select(func.count())
            .select_from(SupportMessage)
            .where(
                SupportMessage.organization_id == org,
                SupportMessage.turn == "question",
                SupportMessage.written_at > datetime.now(UTC) - timedelta(days=1),
            )
        )
        if (written or 0) >= DAILY:
            raise HTTPException(429, detail={"code": "notifications.support_limit"})
    message = SupportMessage(
        organization_id=org,
        thread_id=thread_id,
        turn=turn,
        body=body,
        written_by=member.user_id,
    )
    session.add(message)
    session.flush()
    record(
        session,
        organization_id=org,
        action=f"support.{VERBS[turn]}",
        target_type="support_thread",
        target_id=str(thread_id),
        actor_user_id=member.user_id,
    )
    if turn == "question":
        defer(
            session,
            SUPPORT_TASK,
            queue="notifications",
            organization_id=str(org),
            message_id=str(message.id),
        )


@router.get("")
def read_support(member: Reader, session: DbSession) -> SupportOut:
    """The reader's conversations with Atesta; an owner or an administrator reads all of them."""
    return SupportOut(answer_by=answer_by(datetime.now(UTC)), threads=_read(session, member))


@router.post("", status_code=201)
def open_support(body: SupportMessageIn, member: Reader, session: DbSession) -> SupportThreadOut:
    thread = SupportThread(
        organization_id=member.organization_id,
        page=body.page,
        error_code=body.error_code,
        opened_by=member.user_id,
    )
    session.add(thread)
    session.flush()
    _write(session, member, thread.id, "question", body.body)
    return _find(session, member, thread.id)


@router.post("/{thread_id}/messages", status_code=201)
def reply_support(
    thread_id: uuid.UUID, body: SupportReplyIn, member: Reader, session: DbSession
) -> SupportThreadOut:
    """Write again; a solved conversation opens once more."""
    _find(session, member, thread_id)
    _write(session, member, thread_id, "question", body.body)
    return _find(session, member, thread_id)


@router.post("/{thread_id}/solution")
def solve_support(thread_id: uuid.UUID, member: Reader, session: DbSession) -> SupportThreadOut:
    if _find(session, member, thread_id).status != "solved":
        _write(session, member, thread_id, "solved")
    return _find(session, member, thread_id)


def email_support_team(session: Session, organization_id: uuid.UUID, message_id: uuid.UUID) -> bool:
    """Tell the team that a customer waits: neither who nor what, that is in the portal. False
    when there is no mail here, or somebody answered or closed it first."""
    config = mail_config()
    if config is None:
        return False
    message = session.scalar(
        select(SupportMessage).where(
            SupportMessage.organization_id == organization_id, SupportMessage.id == message_id
        )
    )
    if message is None:
        return False
    later = session.scalar(
        select(SupportMessage.id)
        .where(
            SupportMessage.organization_id == organization_id,
            SupportMessage.thread_id == message.thread_id,
            SupportMessage.written_at > message.written_at,
            SupportMessage.turn != "question",
        )
        .limit(1)
    )
    if later is not None:
        return False
    date_ = day(answer_by(message.written_at), "es")
    config.mailer.send(
        compose_to_outsider(
            to=SUPPORT_ADDRESS,
            sender=str(Address(display_name="Atesta", addr_spec=config.sender_address)),
            subject=words("es", "support_team.subject", date=date_),
            lines=[words("es", "support_team.body", date=date_)],
            why=words("es", "support_team.why"),
        )
    )
    return True


# --- The operator portal's side, on an atesta_operator session (ADR-017 amendment 1). Column by
# column: the role cannot read who wrote.

_THREADS = table(
    "support_threads",
    *(column(c) for c in ("id", "organization_id", "page", "error_code", "opened_at")),
)
_MESSAGES = table(
    "support_messages",
    *(column(c) for c in ("id", "organization_id", "thread_id", "turn", "body", "written_at")),
)


@dataclass(frozen=True, slots=True)
class SupportTurn:
    turn: Turn
    body: str
    written_at: datetime


@dataclass(frozen=True, slots=True)
class SupportConversation:
    id: uuid.UUID
    organization_id: uuid.UUID
    status: ThreadStatus
    answer_by: date | None
    last_at: datetime
    page: str | None = None
    error_code: str | None = None
    messages: tuple[SupportTurn, ...] = ()


def support_inbox(session: Session) -> list[SupportConversation]:
    """Every conversation without its text: those that wait for the team, the most urgent first,
    then the rest, latest first."""
    turns: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[str, datetime]]] = defaultdict(list)
    c = _MESSAGES.c
    for row in session.execute(
        select(c.organization_id, c.thread_id, c.turn, c.written_at).order_by(c.written_at, c.id)
    ):
        turns[(row.organization_id, row.thread_id)].append((row.turn, row.written_at))
    found = [
        SupportConversation(
            id=thread,
            organization_id=org,
            status=STATUS[cast(Turn, seen[-1][0])],
            answer_by=answer_by(since) if (since := _waiting_since(seen)) else None,
            last_at=seen[-1][1],
        )
        for (org, thread), seen in turns.items()
    ]
    return _by_urgency(found)


def _by_urgency(found: Iterable[SupportConversation]) -> list[SupportConversation]:
    latest = sorted(found, key=lambda s: s.last_at, reverse=True)
    waiting = [s for s in reversed(latest) if s.answer_by]
    waiting.sort(key=lambda s: s.answer_by or date.max)
    return waiting + [s for s in latest if not s.answer_by]


def support_conversation(session: Session, thread_id: uuid.UUID) -> SupportConversation | None:
    thread = session.execute(select(_THREADS).where(_THREADS.c.id == thread_id)).one_or_none()
    if thread is None:
        return None
    c = _MESSAGES.c
    rows = session.execute(
        select(c.turn, c.body, c.written_at)
        .where(c.organization_id == thread.organization_id, c.thread_id == thread_id)
        .order_by(c.written_at, c.id)
    ).all()
    since = _waiting_since([(r.turn, r.written_at) for r in rows])
    return SupportConversation(
        id=thread.id,
        organization_id=thread.organization_id,
        status=STATUS[cast(Turn, rows[-1].turn)],
        answer_by=answer_by(since) if since else None,
        last_at=rows[-1].written_at,
        page=thread.page,
        error_code=thread.error_code,
        messages=tuple(SupportTurn(r.turn, r.body, r.written_at) for r in rows),
    )


def answer_support(session: Session, conversation: SupportConversation, body: str) -> uuid.UUID:
    """The team's answer, and the notice to whoever asked in the same transaction: it carries the
    answer's own id, which is how the worker finds who that is."""
    answer = uuid.uuid4()
    session.execute(
        insert(_MESSAGES).values(
            id=answer,
            organization_id=conversation.organization_id,
            thread_id=conversation.id,
            turn="answer",
            body=body,
        )
    )
    queue_service_notice(
        session,
        conversation.organization_id,
        ServiceNoticeKind.SUPPORT_ANSWERED,
        notice_id=answer,
    )
    return answer
