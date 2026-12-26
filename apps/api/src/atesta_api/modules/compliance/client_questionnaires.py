"""Answering the security questionnaires that clients send (client-questionnaires spec).

The opposite of assessments.py: there the organization asks its suppliers, here it answers its
own clients. Each question gets a proposal from what the organization already answered or already
has recorded, and a person decides. Nothing is sent to the client. These proposals follow fixed
rules; a text by a model is asked for apart and never brings a value (ai_drafts.py).

Questions, answers and the client's name are customer content: returned to members, never logged
or copied into audit metadata. An external auditor does not read them.
"""

import math
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal, cast

from atesta_core.client_questions import (
    ALIKE,
    ClientValue,
    Gist,
    NoValueReason,
    Reading,
    alike,
    contradicts,
    gist,
    propose,
    read_question,
    sameness,
)
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.client_files import (
    MAX_QUESTION,
    Asked,
    ReadSheet,
    SheetChoice,
    ToWrite,
    can_fill,
    file_facts,
    fill,
    limited,
    preview,
    questions_in,
    recognise,
    sheets_of,
)
from atesta_api.modules.compliance.client_records import (
    TopicRecords,
    as_records,
    drafted,
    read_topics,
)
from atesta_api.modules.compliance.client_topics import (
    client_topics,
    core_topics,
    vocabulary,
)
from atesta_api.modules.compliance.imports import IMPORT_BODY, UPLOAD_BYTES, XLSX, read_upload
from atesta_api.modules.compliance.models import (
    ClientAnswer,
    ClientQuestion,
    ClientQuestionnaire,
)
from atesta_api.modules.compliance.record_owners import record_owners
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.compliance.text import filled
from atesta_api.modules.identity.api import Member, Role, current_emails, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language
from atesta_api.platform.limits import reads_up_to

router = APIRouter(prefix="/api/v1/orgs/{org_id}/client-questionnaires", tags=["compliance"])

MAX_ANSWER = 4000
MAX_PASTED = 500_000  # characters
NO_TOPIC = ""  # what a person says when the question is about none

type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]
type QuestionnaireStatus = Literal["open", "sent", "dropped"]
type Source = Literal["previous", "file", "similar", "records"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# --- what goes in --------------------------------------------------------------------------


MAX_COMPARED = (
    3000  # different questions looked at for a similar one; the very same is always found
)


class QuestionnaireNames(BaseModel):
    client: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    due_on: date | None = None
    lang: Language = "en"  # of the texts Atesta proposes: the client's

    _filled = field_validator("client", "title")(filled)


class QuestionnaireFileIn(QuestionnaireNames):
    sheets: list[SheetChoice] | None = Field(default=None, max_length=50)  # None: as recognised


class QuestionnairePastedIn(QuestionnaireNames):
    questions: str = Field(min_length=1, max_length=MAX_PASTED)  # one per line


class ReadFileIn(BaseModel):
    sheets: list[SheetChoice] | None = Field(default=None, max_length=50)


class ReadFile(BaseModel):
    sheets: list[ReadSheet]


class QuestionnaireStatusIn(BaseModel):
    status: QuestionnaireStatus
    sent_on: date | None = None  # today when it is not said


class ClientAnswerIn(BaseModel):
    value: ClientValue | None = None
    text: str = ""

    @field_validator("text")
    @classmethod
    def answer_text(cls, value: str) -> str:
        return _clean(value, MAX_ANSWER)

    @model_validator(mode="after")
    def says_something(self) -> "ClientAnswerIn":
        if self.value is None and not self.text:
            raise ValueError("an answer has a value, a text or both")
        return self


class QuestionTopicIn(BaseModel):
    topic: str | None = Field(max_length=100)  # None: the one Atesta recognises; "": none


class ReuseIn(BaseModel):
    source: Literal["previous", "file"]


# --- what comes out ------------------------------------------------------------------------


class QuestionnaireSummary(QuestionnaireNames):
    id: uuid.UUID
    status: QuestionnaireStatus
    sent_on: date | None
    created_at: datetime
    owner_user_id: uuid.UUID | None
    questions: int
    answered: int
    contradicted: int  # answers that say more than the records do


class ClientAnswerOut(BaseModel):
    value: ClientValue | None
    text: str
    answered_by: str | None  # None: someone who has left the organization
    answered_at: datetime
    contradicted: bool


class AnsweredBefore(BaseModel):
    questionnaire_id: uuid.UUID
    client: str
    question: str
    answered_at: datetime


class ClientProposal(BaseModel):
    source: Source
    value: ClientValue | None
    text: str
    before: AnsweredBefore | None = None
    contradicted: bool = False
    cut: bool = False  # the file had a longer text than an answer can be


class ClientQuestionOut(BaseModel):
    id: uuid.UUID
    section: str
    reference: str
    text: str
    topics: list[str]  # keys of `records`
    topic_chosen: bool  # by a person, instead of the one Atesta recognises
    answer: ClientAnswerOut | None
    proposal: ClientProposal | None
    reasons: list[NoValueReason]  # why the records give no value
    details: list[str]  # words of the question the records say nothing about


class TopicName(BaseModel):
    key: str
    title_es: str
    title_en: str


class Reusable(BaseModel):
    """Answers a person can accept at once."""

    previous: int
    file: int


class ClientQuestionnaireOut(QuestionnaireSummary):
    file_name: str | None
    can_fill: bool  # the client's own file can be filled in
    asked: list[ClientQuestionOut]
    records: list[TopicRecords]  # behind the topics of its questions
    topics: list[TopicName]  # every one a person can choose
    reusable: Reusable


class Reused(BaseModel):
    answered: int


# --- reading -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Earlier:
    """A question answered in a questionnaire that nobody dropped."""

    id: uuid.UUID
    text: str
    value: ClientValue | None
    said: str
    before: AnsweredBefore


def _latest(org: uuid.UUID) -> Select[ClientAnswer]:
    return (
        select(ClientAnswer)
        .where(ClientAnswer.organization_id == org)
        .ext(distinct_on(ClientAnswer.question_id))
        .order_by(ClientAnswer.question_id, ClientAnswer.answered_at.desc(), ClientAnswer.id.desc())
    )


def _answers(
    session: Session, org: uuid.UUID, questionnaire_id: uuid.UUID
) -> dict[uuid.UUID, ClientAnswer]:
    mine = select(ClientQuestion.id).where(
        ClientQuestion.organization_id == org,
        ClientQuestion.questionnaire_id == questionnaire_id,
    )
    rows = session.scalars(_latest(org).where(ClientAnswer.question_id.in_(mine)))
    return {a.question_id: a for a in rows}


def _earlier(session: Session, org: uuid.UUID) -> list[_Earlier]:
    """Every answer given to any client, the newest first."""
    latest = _latest(org).subquery()
    rows = session.execute(
        select(
            ClientQuestion,
            ClientQuestionnaire.id,
            ClientQuestionnaire.client,
            latest.c.value,
            latest.c.text,
            latest.c.answered_at,
        )
        .join(latest, latest.c.question_id == ClientQuestion.id)
        .join(ClientQuestionnaire, ClientQuestionnaire.id == ClientQuestion.questionnaire_id)
        .where(
            ClientQuestion.organization_id == org,
            ClientQuestionnaire.organization_id == org,
            ClientQuestionnaire.status != "dropped",
        )
        .order_by(latest.c.answered_at.desc(), ClientQuestion.id)
    ).all()
    return [
        _Earlier(
            question.id,
            question.text,
            cast(ClientValue | None, value),
            text,
            AnsweredBefore(
                questionnaire_id=questionnaire_id,
                client=client,
                question=question.text,
                answered_at=at,
            ),
        )
        for question, questionnaire_id, client, value, text, at in rows
    ]


def _reading(question: ClientQuestion) -> Reading:
    """What the question is about, as recognised or as a person said."""
    topics = core_topics()
    if question.topic is None:
        return read_question(question.text, topics, vocabulary())
    chosen = [t for t in topics if t.key == question.topic]
    found = read_question(question.text, chosen, vocabulary())
    return Reading(
        topics=tuple(t.key for t in chosen),
        implied=found.implied and all(t.implied for t in chosen),
        open_question=found.open_question,
        wording=found.wording,
        document=found.document,
        depends=found.depends,
        details=found.details,
    )


class _Similar:
    """The most alike question already answered, among the latest different ones. Two that are
    alike share a word that few others have, so only those are compared."""

    def __init__(self, earlier: Iterable[_Earlier]) -> None:
        self._earlier = earlier
        self._kept: list[tuple[Gist, _Earlier]] | None = None  # read when a question needs it
        self._having: dict[str, list[int]] = defaultdict(list)

    def _read(self) -> list[tuple[Gist, _Earlier]]:
        if self._kept is None:
            latest: dict[str, _Earlier] = {}
            for e in self._earlier:
                latest.setdefault(sameness(e.text), e)
                if len(latest) == MAX_COMPARED:
                    break
            self._kept = [(gist(e.text, vocabulary()), e) for e in latest.values()]
            for place, (g, _) in enumerate(self._kept):
                for stem in g.stems:
                    self._having[stem].append(place)
        return self._kept

    def to(self, question: ClientQuestion) -> _Earlier | None:
        kept = self._read()
        mine = gist(question.text, vocabulary())
        rarest = sorted(mine.stems, key=lambda stem: len(self._having.get(stem, ())))
        # Alike means sharing at least this many: leaving out one fewer, one of them is still here.
        shared = math.ceil(ALIKE * len(rarest) - 1e-9)
        places = {
            p for stem in rarest[: len(rarest) - shared + 1] for p in self._having.get(stem, ())
        }
        best: tuple[float, _Earlier] | None = None
        for place in sorted(places):
            other, e = kept[place]
            score = alike(mine, other)
            if score >= ALIKE and (best is None or score > best[0]):  # the newest of two equal
                best = (score, e)
        return best[1] if best else None


@dataclass(frozen=True, slots=True)
class _Read:
    """A question with everything known about it."""

    row: ClientQuestion
    reading: Reading
    answer: ClientAnswer | None
    proposal: ClientProposal | None
    reasons: tuple[NoValueReason, ...]
    details: tuple[str, ...]
    contradicted: bool


def _against(value: str | None, reading: Reading, records: dict[str, TopicRecords]) -> bool:
    held = as_records(records[t] for t in reading.topics)
    return contradicts(cast(ClientValue | None, value), reading, held)


def _topics_of(
    session: Session, member: Member, readings: Iterable[Reading]
) -> dict[str, TopicRecords]:
    known = client_topics()
    wanted = {t for r in readings for t in r.topics}
    return read_topics(session, member, [known[key] for key in known if key in wanted])


def _read_all(
    session: Session, member: Member, questionnaire: ClientQuestionnaire
) -> tuple[list[_Read], dict[str, TopicRecords]]:
    org = member.organization_id
    rows = session.scalars(
        select(ClientQuestion)
        .where(
            ClientQuestion.organization_id == org,
            ClientQuestion.questionnaire_id == questionnaire.id,
        )
        .order_by(ClientQuestion.position)
    ).all()
    answers = _answers(session, org, questionnaire.id)
    readings = {q.id: _reading(q) for q in rows}
    records = _topics_of(session, member, readings.values())
    lang = cast(Language, questionnaire.lang)
    pending = questionnaire.status == "open" and len(answers) < len(rows)
    earlier = _earlier(session, org) if pending else []
    same: dict[str, list[_Earlier]] = defaultdict(list)
    for e in earlier:
        same[sameness(e.text)].append(e)
    # A text asked twice in one questionnaire means what is around it, unless it names its topic.
    times: Counter[tuple[uuid.UUID | None, str]]
    times = Counter((None, sameness(q.text)) for q in rows)
    times.update((e.before.questionnaire_id, sameness(e.text)) for e in earlier)
    repeated = {text for (_, text), n in times.items() if n > 1}
    similar = _Similar(earlier)
    out = []
    for q in rows:
        reading = readings[q.id]
        verdict = propose(reading, as_records(records[t] for t in reading.topics))
        answer = answers.get(q.id)
        proposal = None
        if answer is None and questionnaire.status == "open":
            asked = sameness(q.text)
            named = bool(reading.topics) and q.topic is None  # by its own words, not by a person
            alone = not reading.depends and (named or asked not in repeated)
            before = next((e for e in same[asked] if e.id != q.id), None) if alone else None
            proposal = _proposal(
                q,
                before,
                similar.to if alone else lambda _: None,
                verdict.value,
                drafted((records[t] for t in reading.topics), lang),
            )
            if proposal:
                proposal.contradicted = _against(proposal.value, reading, records)
        out.append(
            _Read(
                row=q,
                reading=reading,
                answer=answer,
                proposal=proposal,
                reasons=verdict.reasons,
                details=verdict.details,
                contradicted=answer is not None and _against(answer.value, reading, records),
            )
        )
    return out, records


def _proposal(
    question: ClientQuestion,
    same: _Earlier | None,
    similar: Callable[[ClientQuestion], _Earlier | None],
    value: ClientValue | None,
    text: str,
) -> ClientProposal | None:
    """The first of: the same question, the file, a similar question, the records."""
    if same:
        return ClientProposal(
            source="previous", value=same.value, text=same.said, before=same.before
        )
    if question.given_value or question.given_text:
        return ClientProposal(
            source="file",
            value=cast(ClientValue | None, question.given_value),
            text=question.given_text,
            cut=len(question.given_text) >= MAX_QUESTION,
        )
    if found := similar(question):
        return ClientProposal(
            source="similar", value=found.value, text=found.said, before=found.before
        )
    if value or text:
        return ClientProposal(source="records", value=value, text=text)
    return None


def _questionnaire(
    session: Session, org: uuid.UUID, questionnaire_id: uuid.UUID, lock: bool = False
) -> ClientQuestionnaire:
    query = select(ClientQuestionnaire).where(
        ClientQuestionnaire.organization_id == org, ClientQuestionnaire.id == questionnaire_id
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise _error(404, "compliance.client_questionnaire_not_found")
    return row


def _open(session: Session, org: uuid.UUID, questionnaire_id: uuid.UUID) -> ClientQuestionnaire:
    """Locked, so an answer never lands in a questionnaire being marked as sent."""
    row = _questionnaire(session, org, questionnaire_id, lock=True)
    if row.status != "open":
        raise _error(409, "compliance.client_questionnaire_not_open")
    return row


def _question(
    session: Session, org: uuid.UUID, questionnaire_id: uuid.UUID, question_id: uuid.UUID
) -> ClientQuestion:
    row = session.scalar(
        select(ClientQuestion).where(
            ClientQuestion.organization_id == org,
            ClientQuestion.questionnaire_id == questionnaire_id,
            ClientQuestion.id == question_id,
        )
    )
    if row is None:
        raise _error(404, "compliance.client_question_not_found")
    return row


def _reusable(read: Iterable[_Read], source: Source) -> list[_Read]:
    """What a person may accept at once: said before to the very same question, or already in the
    file, whole and not against the records."""
    return [
        r
        for r in read
        if r.proposal
        and r.proposal.source == source
        and not r.proposal.contradicted
        and not r.proposal.cut
    ]


def _summary(
    row: ClientQuestionnaire,
    owner: uuid.UUID | None,
    questions: int,
    answered: int,
    contradicted: int,
) -> QuestionnaireSummary:
    return QuestionnaireSummary(
        id=row.id,
        client=row.client,
        title=row.title,
        due_on=row.due_on,
        lang=cast(Language, row.lang),
        status=cast(QuestionnaireStatus, row.status),
        sent_on=row.sent_on,
        created_at=row.created_at,
        owner_user_id=owner,
        questions=questions,
        answered=answered,
        contradicted=contradicted,
    )


def _out(session: Session, member: Member, row: ClientQuestionnaire) -> ClientQuestionnaireOut:
    org = member.organization_id
    read, records = _read_all(session, member, row)
    emails = current_emails(session, {r.answer.answered_by for r in read if r.answer})
    summary = _summary(
        row,
        record_owners(session, org).get(("client_questionnaire", row.id)),
        len(read),
        sum(r.answer is not None for r in read),
        sum(r.contradicted for r in read) if row.status != "dropped" else 0,
    )
    return ClientQuestionnaireOut(
        **summary.model_dump(),
        file_name=row.file["name"] if row.file else None,
        can_fill=can_fill(row.file),
        asked=[
            ClientQuestionOut(
                id=r.row.id,
                section=r.row.section,
                reference=r.row.reference,
                text=r.row.text,
                topics=list(r.reading.topics),
                topic_chosen=r.row.topic is not None,
                answer=ClientAnswerOut(
                    value=cast(ClientValue | None, r.answer.value),
                    text=r.answer.text,
                    answered_by=emails.get(r.answer.answered_by),
                    answered_at=r.answer.answered_at,
                    contradicted=r.contradicted,
                )
                if r.answer
                else None,
                proposal=r.proposal,
                reasons=list(r.reasons),
                details=list(r.details),
            )
            for r in read
        ],
        records=list(records.values()),
        topics=[
            TopicName(key=t.id, title_es=t.title_es, title_en=t.title_en)
            for t in client_topics().values()
        ],
        reusable=Reusable(
            previous=len(_reusable(read, "previous")), file=len(_reusable(read, "file"))
        ),
    )


def _contradicted(session: Session, member: Member) -> Counter[uuid.UUID]:
    """Per questionnaire, the answers that say more than the records do today."""
    org = member.organization_id
    latest = _latest(org).subquery()
    rows = session.execute(
        select(ClientQuestion, latest.c.value)
        .join(latest, latest.c.question_id == ClientQuestion.id)
        .join(ClientQuestionnaire, ClientQuestionnaire.id == ClientQuestion.questionnaire_id)
        .where(
            ClientQuestion.organization_id == org,
            ClientQuestionnaire.organization_id == org,
            ClientQuestionnaire.status != "dropped",
            latest.c.value.in_(("yes", "partly")),
        )
    ).all()
    read = [(q.questionnaire_id, value, _reading(q)) for q, value in rows]
    records = _topics_of(session, member, (reading for _, _, reading in read))
    return Counter(
        questionnaire_id
        for questionnaire_id, value, reading in read
        if _against(value, reading, records)
    )


# --- routes --------------------------------------------------------------------------------


def _audit(
    session: Session,
    member: Member,
    row: ClientQuestionnaire,
    action: str,
    **metadata: str | int | bool | None,
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"client_questionnaire.{action}",
        target_type="client_questionnaire",
        target_id=str(row.id),
        actor_user_id=member.user_id,
        metadata=metadata,
    )


@router.get("")
def list_client_questionnaires(
    member: Contributor, session: DbSession
) -> list[QuestionnaireSummary]:
    """Newest first."""
    org = member.organization_id
    counts = {
        row.questionnaire_id: (row.questions, row.answered)
        for row in session.execute(
            select(
                ClientQuestion.questionnaire_id,
                func.count(func.distinct(ClientQuestion.id)).label("questions"),
                func.count(func.distinct(ClientAnswer.question_id)).label("answered"),
            )
            .outerjoin(
                ClientAnswer,
                (ClientAnswer.organization_id == ClientQuestion.organization_id)
                & (ClientAnswer.question_id == ClientQuestion.id),
            )
            .where(ClientQuestion.organization_id == org)
            .group_by(ClientQuestion.questionnaire_id)
        )
    }
    owners = record_owners(session, org)
    against = _contradicted(session, member)
    return [
        _summary(
            row,
            owners.get(("client_questionnaire", row.id)),
            *counts.get(row.id, (0, 0)),
            against[row.id],
        )
        for row in session.scalars(
            select(ClientQuestionnaire)
            .where(ClientQuestionnaire.organization_id == org)
            .order_by(ClientQuestionnaire.created_at.desc(), ClientQuestionnaire.id)
        )
    ]


def _parsed[T: BaseModel](model: type[T], raw: str) -> T:
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        raise _error(422, "import.options_invalid") from None


@router.post("/read", openapi_extra={"requestBody": IMPORT_BODY})
@reads_up_to(UPLOAD_BYTES)
async def read_client_file(request: Request, member: Contributor) -> ReadFile:
    """What would be read from the file. Nothing is recorded or kept."""
    filename, data, raw = await read_upload(request)
    options = _parsed(ReadFileIn, raw)
    return await run_in_threadpool(
        lambda: ReadFile(sheets=preview(sheets_of(filename, data), options.sheets))
    )


def _create(
    session: Session,
    member: Member,
    names: QuestionnaireNames,
    asked: list[Asked],
    file: dict[str, object] | None,
) -> ClientQuestionnaireOut:
    org = member.organization_id
    row = ClientQuestionnaire(
        organization_id=org,
        client=names.client,
        title=names.title,
        due_on=names.due_on,
        lang=names.lang,
        file=file,
        created_by=member.user_id,
    )
    session.add(row)
    session.flush()
    session.add_all(
        ClientQuestion(
            organization_id=org,
            questionnaire_id=row.id,
            position=position,
            section=q.section,
            reference=q.reference,
            text=q.text,
            place={"sheet": q.sheet, "row": q.row} if q.sheet and file else None,
            given_value=q.given_value,
            given_text=q.given_text,
        )
        for position, q in enumerate(asked)
    )
    session.flush()
    session.refresh(row)
    _audit(session, member, row, "created", questions=len(asked), from_file=file is not None)
    return _out(session, member, row)


@router.post("", status_code=201, openapi_extra={"requestBody": IMPORT_BODY})
@reads_up_to(UPLOAD_BYTES)
async def create_client_questionnaire(
    request: Request, member: Contributor, session: DbSession
) -> ClientQuestionnaireOut:
    filename, data, raw = await read_upload(request)
    names = _parsed(QuestionnaireFileIn, raw)

    def work() -> ClientQuestionnaireOut:
        sheets = sheets_of(filename, data)
        chosen = names.sheets
        if chosen is None:
            chosen = [c for s in sheets if (c := recognise(s))]
        asked = questions_in(sheets, chosen)
        return _create(session, member, names, asked, file_facts(filename, data, chosen))

    return await run_in_threadpool(work)


@router.post("/pasted", status_code=201)
def create_pasted_questionnaire(
    body: QuestionnairePastedIn, member: Contributor, session: DbSession
) -> ClientQuestionnaireOut:
    lines = (_line(line) for line in body.questions.splitlines())
    return _create(session, member, body, limited([Asked(text=t) for t in lines if t]), None)


def _line(line: str) -> str:
    try:
        return _clean(line.replace("\t", " "), max(MAX_QUESTION, len(line)))
    except ValueError:
        raise _error(422, "import.options_invalid") from None


@router.get("/{questionnaire_id}")
def read_client_questionnaire(
    questionnaire_id: uuid.UUID, member: Contributor, session: DbSession
) -> ClientQuestionnaireOut:
    return _out(session, member, _questionnaire(session, member.organization_id, questionnaire_id))


@router.put("/{questionnaire_id}")
def update_client_questionnaire(
    questionnaire_id: uuid.UUID, body: QuestionnaireNames, member: Contributor, session: DbSession
) -> ClientQuestionnaireOut:
    row = _questionnaire(session, member.organization_id, questionnaire_id, lock=True)
    changed = [
        key
        for key in ("client", "title", "due_on", "lang")
        if getattr(row, key) != getattr(body, key)
    ]
    if changed:
        for key in changed:
            setattr(row, key, getattr(body, key))
        session.flush()
        _audit(session, member, row, "updated", fields=",".join(changed))
    return _out(session, member, row)


_EVENTS: dict[QuestionnaireStatus, str] = {"open": "reopened", "sent": "sent", "dropped": "dropped"}


@router.post("/{questionnaire_id}/status")
def set_client_questionnaire_status(
    questionnaire_id: uuid.UUID,
    body: QuestionnaireStatusIn,
    member: Contributor,
    session: DbSession,
) -> ClientQuestionnaireOut:
    """Sent, dropped, or open again. Atesta sends nothing: a person says that they did."""
    org = member.organization_id
    row = _questionnaire(session, org, questionnaire_id, lock=True)
    if row.status == body.status or (row.status, body.status) == ("dropped", "sent"):
        raise _error(409, "compliance.client_questionnaire_status")
    answered = len(_answers(session, org, row.id))
    if body.status == "sent":
        today = local_today()
        if body.sent_on and body.sent_on > today:
            raise _error(422, "compliance.client_questionnaire_sent_later")
        if not answered:
            raise _error(409, "compliance.client_questionnaire_unanswered")
        row.sent_on = body.sent_on or today
    else:
        row.sent_on = None
    row.status = body.status
    session.flush()
    _audit(session, member, row, _EVENTS[body.status], answered=answered)
    return _out(session, member, row)


@router.post("/{questionnaire_id}/questions/{question_id}/answer", status_code=201)
def answer_client_question(
    questionnaire_id: uuid.UUID,
    question_id: uuid.UUID,
    body: ClientAnswerIn,
    member: Contributor,
    session: DbSession,
) -> ClientQuestionnaireOut:
    org = member.organization_id
    row = _open(session, org, questionnaire_id)
    question = _question(session, org, questionnaire_id, question_id)
    session.add(_answer(member, question.id, body.value, body.text))
    session.flush()
    _audit(session, member, row, "answered", count=1)
    return _out(session, member, row)


def _answer(
    member: Member, question_id: uuid.UUID, value: ClientValue | None, text: str
) -> ClientAnswer:
    return ClientAnswer(
        organization_id=member.organization_id,
        question_id=question_id,
        value=value,
        text=text,
        answered_by=member.user_id,
    )


@router.post("/{questionnaire_id}/questions/{question_id}/topic")
def choose_question_topic(
    questionnaire_id: uuid.UUID,
    question_id: uuid.UUID,
    body: QuestionTopicIn,
    member: Contributor,
    session: DbSession,
) -> ClientQuestionnaireOut:
    """Which records answer it, when Atesta recognised others or none."""
    org = member.organization_id
    row = _open(session, org, questionnaire_id)
    question = _question(session, org, questionnaire_id, question_id)
    if body.topic not in (None, NO_TOPIC) and body.topic not in client_topics():
        raise _error(422, "compliance.client_topic_unknown")
    if question.topic != body.topic:
        question.topic = body.topic
        session.flush()
        _audit(session, member, row, "updated", fields="topic")
    return _out(session, member, row)


@router.post("/{questionnaire_id}/answers/reuse", status_code=201)
def reuse_client_answers(
    questionnaire_id: uuid.UUID, body: ReuseIn, member: Contributor, session: DbSession
) -> Reused:
    row = _open(session, member.organization_id, questionnaire_id)
    read, _ = _read_all(session, member, row)
    found = _reusable(read, body.source)
    session.add_all(
        _answer(member, r.row.id, r.proposal.value, r.proposal.text) for r in found if r.proposal
    )
    session.flush()
    if found:
        _audit(session, member, row, "answered", count=len(found), source=body.source)
    return Reused(answered=len(found))


@router.post(
    "/{questionnaire_id}/file",
    response_class=Response,
    openapi_extra={"requestBody": IMPORT_BODY},
)
@reads_up_to(UPLOAD_BYTES)
async def fill_client_file(
    questionnaire_id: uuid.UUID, request: Request, member: Contributor, session: DbSession
) -> Response:
    """The client's own workbook, chosen again by the person, with the answers in its cells. It is
    neither kept nor logged. `x-atesta-shortened` counts the answers that did not fit whole."""
    _, data, _ = await read_upload(request)

    def work() -> tuple[bytes, int]:
        org = member.organization_id
        row = _questionnaire(session, org, questionnaire_id)
        if row.file is None or not can_fill(row.file):
            raise _error(409, "compliance.client_questionnaire_no_file")
        answers = _answers(session, org, row.id)
        questions = session.scalars(
            select(ClientQuestion)
            .where(
                ClientQuestion.organization_id == org,
                ClientQuestion.questionnaire_id == row.id,
            )
            .order_by(ClientQuestion.position)
        )
        # One nobody has answered goes too, to empty its cells: what the file had is not an answer.
        wanted = [
            ToWrite(
                q.place["sheet"],
                q.place["row"],
                cast(ClientValue | None, said.value if said else None),
                said.text if said else "",
            )
            for q in questions
            if q.place
            for said in (answers.get(q.id),)
        ]
        filled_in, short = fill(data, row.file, wanted, cast(Language, row.lang))
        _audit(session, member, row, "exported", answered=len(answers), shortened=short)
        return filled_in, short

    content, short = await run_in_threadpool(work)
    return Response(content, media_type=XLSX, headers={"x-atesta-shortened": str(short)})


# --- what falls due ------------------------------------------------------------------------


def open_questionnaires(session: Session, org: uuid.UUID) -> list[ClientQuestionnaire]:
    """Those still to be answered. Their dates reach the organization's people only, never an
    auditor, a dossier or an API key: whoever adds a reader of them keeps it so."""
    return list(
        session.scalars(
            select(ClientQuestionnaire)
            .where(ClientQuestionnaire.organization_id == org, ClientQuestionnaire.status == "open")
            .order_by(ClientQuestionnaire.due_on, ClientQuestionnaire.id)
        )
    )
