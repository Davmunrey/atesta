"""What the organization's records say about a topic a client asks about (client-questionnaires
spec): the measures behind its controls, their reviews and checks, and the approved policies.

Read each time, never stored: a proposal follows the records. The text says what is recorded and
nothing else, and no rule here decides that a measure is met (ADR-005).
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal, cast

from atesta_core.client_questions import Records, supported
from atesta_core.dates import local_day
from atesta_core.rehearsal import Implementation, raised
from pydantic import BaseModel
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import grants_framework
from atesta_api.modules.compliance.catalog_shape import framework_shapes
from atesta_api.modules.compliance.client_topics import (
    ClientTopic,
    names_topic,
)
from atesta_api.modules.compliance.detail import framework_detail
from atesta_api.modules.compliance.detail_schema import RequirementDetail
from atesta_api.modules.compliance.goals import followed_frameworks
from atesta_api.modules.compliance.measure_records import (
    MeasureRecords,
    applicable_codes,
    read_measures,
)
from atesta_api.modules.compliance.policies import policies
from atesta_api.modules.compliance.text import sentences
from atesta_api.modules.identity.api import Member
from atesta_api.platform.clock import local_today
from atesta_api.platform.i18n import Language, words

SHOWN_CODES = 6  # a client reads the first ones; the rest are counted
MAX_TEXT = 4000

type Doubt = Literal["no_evidence", "only_words", "old_evidence", "review_expired"]
_DOUBTS = frozenset({"no_evidence", "only_words", "old_evidence", "review_expired"})
_AGAINST = frozenset({"check_fails", "review_says_no"})


class CitedMeasure(BaseModel):
    framework_key: str
    framework_name: str
    code: str
    title_es: str | None
    title_en: str | None
    implementation: Implementation | None  # as declared; None when nobody has assessed it
    against: list[Literal["check_fails", "review_says_no"]]  # what says otherwise
    doubts: list[Doubt]  # the client may ask for the proof


class CitedPolicy(BaseModel):
    id: uuid.UUID
    title: str
    version: str
    approved_on: date


class TopicRecords(BaseModel):
    key: str
    title_es: str
    title_en: str
    measures: list[CitedMeasure]
    policies: list[CitedPolicy]  # approved and not past their review
    reviewed_on: date | None  # the last manual review that found them right
    checked_on: date | None  # the last scan, when every check of theirs passed


def as_records(found: Iterable[TopicRecords]) -> Records:
    topics = list(found)
    return Records(
        states=[m.implementation for t in topics for m in t.measures],
        contradicted=any(m.against for t in topics for m in t.measures),
        has_policy=bool(topics) and all(t.policies for t in topics),
    )


# --- the text ------------------------------------------------------------------------------


def _day(on: date, lang: Language) -> str:
    return on.strftime("%d/%m/%Y") if lang == "es" else f"{on.day} {on:%B %Y}"


def _say(lang: Language, key: str, **values: object) -> str:
    return words(lang, f"client_answers.{key}").format(**values)


def _named(measures: Iterable[CitedMeasure], lang: Language) -> str:
    """Each framework with its codes, so the client can find every one in it."""
    by_framework: dict[str, list[str]] = defaultdict(list)
    for m in measures:
        by_framework[m.framework_name].append(m.code)
    named = []
    for name, codes in by_framework.items():
        listed = ", ".join(codes[:SHOWN_CODES])
        if len(codes) > SHOWN_CODES:
            listed += _say(lang, "more", count=len(codes) - SHOWN_CODES)
        named.append(f"{name} ({listed})")
    return "; ".join(named)


def _oldest(dates: Iterable[date | None]) -> date | None:
    """A date that is true of all of them, or none when one is missing."""
    known = list(dates)
    held = [d for d in known if d]
    return min(held) if held and len(held) == len(known) else None


def drafted(found: Iterable[TopicRecords], lang: Language) -> str:
    """What the records say, as a text a person can start from. Empty when they do not agree or
    somebody has yet to assess a measure: there is nothing to say to a client."""
    topics = list(found)
    value, _ = supported(as_records(topics))
    if value is None:
        return ""
    # Two topics can lead to the same measure.
    measures = list({(m.framework_key, m.code): m for t in topics for m in t.measures}.values())
    by_state: dict[Implementation | None, list[CitedMeasure]] = defaultdict(list)
    for m in measures:
        by_state[m.implementation].append(m)
    states: tuple[Implementation, ...] = (
        "implemented",
        "partially_implemented",
        "not_implemented",
    )
    parts = [_say(lang, s, measures=_named(by_state[s], lang)) for s in states if by_state[s]]
    approved = {p.id: p for t in topics for p in t.policies}.values()
    parts += [
        _say(lang, "policy", title=p.title, version=p.version, date=_day(p.approved_on, lang))
        for p in approved
    ]
    if reviewed := _oldest(t.reviewed_on for t in topics):
        parts.append(_say(lang, "reviewed", date=_day(reviewed, lang)))
    if checked := _oldest(t.checked_on for t in topics):
        parts.append(_say(lang, "checked", date=_day(checked, lang)))
    return sentences(parts)[:MAX_TEXT]


# --- reading -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FollowedFramework:
    name: str
    records: MeasureRecords  # of the measures asked for
    scanned_on: date | None


def measures_behind(
    session: Session, member: Member, controls: Collection[str]
) -> dict[str, FollowedFramework]:
    """What is recorded about the measures of those common controls that apply to the organization,
    in the frameworks it follows and its plan includes."""
    org = member.organization_id
    frameworks = [
        f for f in followed_frameworks(session, org) if grants_framework(session, org, f.key)
    ]
    read: dict[str, FollowedFramework] = {}
    for shape in framework_shapes(session, frameworks):
        detail = framework_detail(shape.key, member, session)
        applies = applicable_codes(session, org, shape)
        codes = {
            r.code
            for r in detail.requirements
            if r.code in applies and any(c.key in controls for c in r.controls)
        }
        read[shape.key] = FollowedFramework(
            shape.name,
            read_measures(session, org, detail, codes),
            local_day(detail.snapshot.computed_at) if detail.snapshot else None,
        )
    return read


def read_topics(
    session: Session, member: Member, topics: Collection[ClientTopic]
) -> dict[str, TopicRecords]:
    """The records behind each topic, in the frameworks the organization follows and its plan
    includes. What does not apply to it is left out."""
    if not topics:
        return {}
    org, today = member.organization_id, local_today()
    read = measures_behind(session, member, {key for t in topics for key in t.controls})
    in_date = [
        CitedPolicy(
            id=p.id, title=p.title, version=p.latest.version, approved_on=p.latest.approved_on
        )
        for p in policies(session, org)
        if p.latest and p.next_review_on and p.next_review_on >= today
    ]
    return {t.id: _topic(t, read, in_date, today) for t in topics}


def _topic(
    topic: ClientTopic, read: dict[str, FollowedFramework], in_date: list[CitedPolicy], today: date
) -> TopicRecords:
    measures: list[CitedMeasure] = []
    reviews: list[tuple[str, date | None]] = []
    scans: list[tuple[str, date | None]] = []
    for key, framework in read.items():
        for code, detail in framework.records.measures.items():
            controls = [c for c in detail.controls if c.key in topic.controls]
            if not controls or not topic.has(detail.title_es, detail.title_en):
                continue
            measures.append(_cited(key, framework, code, detail, today))
            reviews += [
                (
                    key,
                    local_day(c.review.reviewed_at)
                    if c.review and c.review.status == "pass" and not c.review.expired
                    else None,
                )
                for c in controls
                if c.review or not c.checks
            ]
            scans += [
                (key, framework.scanned_on if c.observed_status == "pass" else None)
                for c in controls
                if c.checks and c.observed_status not in ("not_evaluated", "nothing_to_check")
            ]
    cited = _assessed_somewhere(measures)
    told = {m.framework_key for m in cited}
    return TopicRecords(
        key=topic.id,
        title_es=topic.title_es,
        title_en=topic.title_en,
        measures=cited,
        policies=[p for p in in_date if names_topic(p.title, topic)],
        reviewed_on=_oldest(on for key, on in reviews if key in told),
        checked_on=_oldest(on for key, on in scans if key in told),
    )


def _assessed_somewhere(measures: list[CitedMeasure]) -> list[CitedMeasure]:
    """Without the frameworks where nobody has looked at the topic, when another one tells: an
    organization often follows several and assesses them one at a time."""
    told = {m.framework_key for m in measures if m.implementation is not None}
    return [m for m in measures if m.framework_key in told] if told else measures


def _cited(
    key: str, framework: FollowedFramework, code: str, detail: RequirementDetail, today: date
) -> CitedMeasure:
    facts = framework.records.facts(code)
    kinds = [r.kind for r in raised(facts, today)]
    return CitedMeasure(
        framework_key=key,
        framework_name=framework.name,
        code=code,
        title_es=detail.title_es,
        title_en=detail.title_en,
        implementation=facts.implementation,
        against=cast(list[Literal["check_fails", "review_says_no"]], _only(kinds, _AGAINST)),
        doubts=cast(list[Doubt], _only(kinds, _DOUBTS)),
    )


def _only(kinds: Iterable[str], wanted: Collection[str]) -> list[str]:
    return list(dict.fromkeys(k for k in kinds if k in wanted))
