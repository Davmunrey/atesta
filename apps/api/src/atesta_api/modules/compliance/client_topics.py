"""What clients ask about (client-questionnaires spec), read from catalog/client_questions.yaml.

A topic names common controls and never a framework (rule 9): with another framework followed, the
same topic reads its measures too.
"""

from functools import cache
from pathlib import Path
from typing import Annotated, Self

import yaml
from atesta_core.client_questions import Topic, Vocabulary, fold_word, phrases, read_question
from pydantic import Field, StringConstraints, model_validator

from atesta_api.modules.compliance.catalog_schema import Content, Text
from atesta_api.platform.content import catalog_dir

FILE = "client_questions.yaml"

type _Words = Annotated[tuple[Text, ...], Field(min_length=1)]


class ClientTopic(Content):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z_]+$")]
    title_es: Text
    title_en: Text
    implied: bool = True
    controls: _Words
    measures: tuple[Text, ...] = ()
    terms: _Words

    def has(self, *titles: str | None) -> bool:
        """Whether a measure with these titles, one per language, is one of the topic's."""
        if not self.measures:
            return True
        folded = [f" {_folded(title)}" for title in titles if title]
        return any(f" {stem}" in title for stem in self.measures for title in folded)


class _Vocabulary(Content):
    common: _Words
    small: _Words
    openers: _Words
    orders: _Words
    polite: _Words
    accented: _Words
    cautions: _Words
    documents: _Words
    harms: _Words
    handles: _Words
    things: _Words
    cares: _Words
    specifics: _Words
    follow_ups: _Words
    counts: _Words


class ClientTopics(Content):
    reviewed_by: str | None
    reviewed_on: str | None
    topics: tuple[ClientTopic, ...] = Field(min_length=1)
    vocabulary: _Vocabulary

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if len({t.id for t in self.topics}) != len(self.topics):
            raise ValueError("a topic is listed once")
        return self


def _folded(text: str) -> str:
    return " ".join(fold_word(text).split())


@cache
def _read(path: Path) -> ClientTopics:
    return ClientTopics.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def client_topics() -> dict[str, ClientTopic]:
    return {t.id: t for t in _read(catalog_dir() / FILE).topics}


@cache
def _core(path: Path) -> dict[str, Topic]:
    return {t.id: Topic(t.id, phrases(t.terms), t.implied) for t in _read(path).topics}


def core_topics() -> tuple[Topic, ...]:
    return tuple(_core(catalog_dir() / FILE).values())


@cache
def _vocabulary(path: Path) -> Vocabulary:
    held = _read(path).vocabulary
    return Vocabulary(
        common=held.common,
        small=held.small,
        openers=held.openers,
        orders=held.orders,
        polite=held.polite,
        accented=held.accented,
        cautions=phrases(held.cautions),
        documents=held.documents,
        harms=phrases(held.harms),
        handles=held.handles,
        things=phrases(held.things),
        cares=held.cares,
        specifics=phrases(held.specifics),
        follow_ups=phrases(held.follow_ups),
        counts=held.counts,
    )


def vocabulary() -> Vocabulary:
    return _vocabulary(catalog_dir() / FILE)


def names_topic(text: str, topic: ClientTopic) -> bool:
    """Whether a title, such as a policy's, says it is about the topic."""
    return bool(read_question(text, (_core(catalog_dir() / FILE)[topic.id],), vocabulary()).topics)
