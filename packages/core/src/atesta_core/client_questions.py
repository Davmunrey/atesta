"""Reading a client's security question (client-questionnaires spec): what it is about, what it asks
beyond that, and the answer the organization's records support. Pure, no I/O.

Fixed rules and no model. In doubt a question gets no value: a "yes" given to a client is a
commitment, and a blank only costs a person a minute.
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Literal

from atesta_core.rehearsal import Implementation

type ClientValue = Literal["yes", "partly", "no", "not_applicable"]
type NoValueReason = Literal[
    "no_topic",
    "several_topics",
    "open_question",
    "wording",
    "details",
    "no_measures",
    "not_assessed",
    "contradicted",
    "no_policy",
    "broader",
]
type Phrase = tuple[str, ...]  # words as `fold_word` leaves them; one ending in * is a beginning

MAX_TOPICS = 2
ALIKE = 0.6  # shared words over all the words of both, for two questions to be compared
_OPEN_WITHIN = 3  # how far into a sentence "¿con qué frecuencia" or "in which" may start
_STEM = 5

_WORD = re.compile(r"[^\W_]+")
_SENTENCE = re.compile(r"[.?!;:\n¿¡]+")
# The answers a question offers. Outside brackets, only one word after each slash is one of them.
_YES_NO = re.compile(
    r"\(\s*(?:s[ií]|yes)\s*/\s*no\b[^()]{0,40}\)|\b(?:s[ií]|yes)\s*/\s*no\b(?:\s*/\s*\w{1,12}\b)*",
    re.IGNORECASE,
)


def fold_word(word: str) -> str:
    plain = unicodedata.normalize("NFKD", word.casefold())
    return "".join(c for c in plain if not unicodedata.combining(c))


@dataclass(frozen=True, slots=True)
class Topic:
    key: str
    terms: tuple[Phrase, ...]
    implied: bool = True  # False: having its measures does not answer the question


@dataclass(frozen=True, slots=True)
class Vocabulary:
    """Words that say nothing about the topic, in every language a question may come in."""

    common: Phrase  # "empresa", "implementar", "annual report": no detail that needs checking
    small: Phrase  # articles and prepositions: a term may skip them
    openers: Phrase  # "how", "describa": the answer is a text
    orders: Phrase  # "provide", "list": so too, but only at the start of what is no question
    polite: Phrase  # "please": may come before an order
    accented: Phrase  # openers only when written with their accent, past the first word: "qué"
    cautions: tuple[Phrase, ...]  # "ha sufrido", "without": "yes" may be the bad answer
    documents: Phrase  # "política", "procedure": covered only by an approved policy
    harms: tuple[Phrase, ...]  # "incidente", "breach": nobody wants to have one
    handles: Phrase  # "gestión", "response": with it the question is how a harm is dealt with
    things: tuple[Phrase, ...]  # "proveedor", "visitor": having them says nothing of their care
    cares: Phrase  # "seguridad", "reviewed": besides `handles`, the question is about that care
    specifics: tuple[Phrase, ...]  # "RTO", "SAST": a fact or tool no measure is about by itself
    follow_ups: tuple[Phrase, ...]  # "if yes": what it asks is in the question before
    counts: Phrase  # "cuántos": asks for one fact, so it stands on its own


@dataclass(frozen=True, slots=True)
class Reading:
    topics: tuple[str, ...]
    implied: bool
    open_question: bool
    wording: bool
    document: bool
    details: tuple[str, ...]  # what it asks that the topic does not say, as it was written
    depends: bool  # says nothing without the question before: its answer is of no use elsewhere


@dataclass(frozen=True, slots=True)
class _Token:
    word: str
    raw: str
    start: int
    end: int


def _tokens(text: str) -> list[_Token]:
    return [_Token(fold_word(m[0]), m[0], *m.span()) for m in _WORD.finditer(text)]


def _is(word: str, wanted: str) -> bool:
    if wanted.endswith("*"):
        return word.startswith(wanted[:-1])
    # A short word has no plural: "AES" is not one of "a".
    return word == wanted or (len(wanted) > 2 and word in (f"{wanted}s", f"{wanted}es"))


@cache  # the catalog's own lists, never a client's text
def _sieve(wanted: Phrase) -> tuple[frozenset[str], tuple[str, ...]]:
    """What `_is` accepts for any of these words: whole words, and beginnings."""
    whole = {w for w in wanted if not w.endswith("*")}
    plurals = {f"{w}{end}" for w in whole if len(w) > 2 for end in ("s", "es")}
    return frozenset(whole | plurals), tuple(w[:-1] for w in wanted if w.endswith("*"))


def _any(word: str, wanted: Phrase) -> bool:
    whole, beginnings = _sieve(wanted)
    return word in whole or word.startswith(beginnings)


@cache
def _firsts(terms: tuple[Phrase, ...]) -> Phrase:
    return tuple(dict.fromkeys(term[0] for term in terms))


def _found(words: Sequence[str], phrase: Phrase) -> list[range]:
    size = len(phrase)
    return [
        range(i, i + size)
        for i in range(len(words) - size + 1)
        if all(map(_is, words[i : i + size], phrase))
    ]


def _said(words: Sequence[str], listed: tuple[Phrase, ...]) -> list[Phrase]:
    """Which of these phrases are in the text."""
    if not any(_any(w, _firsts(listed)) for w in words):
        return []
    return [phrase for phrase in listed if _found(words, phrase)]


def _is_open(text: str, vocabulary: Vocabulary) -> bool:
    for sentence in _SENTENCE.split(text):
        tokens = _tokens(sentence)
        told = next((t for t in tokens if not _any(t.word, vocabulary.polite)), None)
        if told and _any(told.word, vocabulary.orders) and f"¿{sentence}" not in text:
            return True
        for position, token in enumerate(tokens[:_OPEN_WITHIN]):
            if _any(token.word, vocabulary.openers):
                return True
            accent = token.raw.casefold() != token.word
            if token.word in vocabulary.accented and (accent or position == 0):
                return True
    return False


def read_question(text: str, topics: Iterable[Topic], vocabulary: Vocabulary) -> Reading:
    text = _YES_NO.sub(" ", text)
    every = _tokens(text)
    words = [t.word for t in every]
    kept = [t for t in every if not _any(t.word, vocabulary.small)]
    kept_words = [t.word for t in kept]
    covered: dict[str, set[int]] = {}
    broader: set[str] = set()
    for topic in topics:
        if not any(_any(w, _firsts(topic.terms)) for w in kept_words):
            continue
        places = {i for term in topic.terms for r in _found(kept_words, term) for i in r}
        if places:
            covered[topic.key] = places
            if not topic.implied:
                broader.add(topic.key)
    # "copias de seguridad" is not also about "seguridad": what another topic says whole falls.
    best = [
        key
        for key, places in covered.items()
        if not any(places < other for other in covered.values())
    ]
    best.sort(key=lambda key: (-len(covered[key]), min(covered[key])))
    named = {i for key in best for i in covered[key]}
    left = [
        t
        for i, t in enumerate(kept)
        if i not in named
        and not _any(t.word, vocabulary.common)
        and not _any(t.word, vocabulary.documents)
        and (len(t.word) > 1 or t.word.isdigit())
    ]
    return Reading(
        topics=tuple(best[:MAX_TOPICS]),
        implied=not broader & set(best) and not _said(kept_words, vocabulary.specifics),
        open_question=_is_open(text, vocabulary),
        wording=bool(_said(words, vocabulary.cautions)) or _only_having(kept_words, vocabulary),
        document=any(_any(w, vocabulary.documents) for w in kept_words),
        details=_joined(text, left, every, vocabulary),
        depends=bool(_said(words, vocabulary.follow_ups))
        or (not best and _says_nothing(left, kept_words, vocabulary)),
    )


def _only_having(words: Sequence[str], vocabulary: Vocabulary) -> bool:
    """ "Do you have breaches?": a yes is bad news. "Do you have a breach procedure?" is not.
    Nor do the records of supplier security answer "Do you have suppliers?"."""
    if any(_any(w, vocabulary.handles) for w in words):
        return False
    return bool(_said(words, vocabulary.harms)) or (
        bool(_said(words, vocabulary.things)) and not any(_any(w, vocabulary.cares) for w in words)
    )


def _says_nothing(left: Sequence[_Token], words: Sequence[str], vocabulary: Vocabulary) -> bool:
    """ "Please describe the process": it could be about anything."""
    asks = (*vocabulary.openers, *vocabulary.orders)
    return all(_any(t.word, asks) for t in left) and not any(
        _any(w, vocabulary.counts) for w in words
    )


def _joined(
    text: str, left: Sequence[_Token], tokens: Sequence[_Token], vocabulary: Vocabulary
) -> tuple[str, ...]:
    """Neighbours read as one thing, with the small words between them: "una vez al año"."""
    small = {t.start for t in tokens if _any(t.word, vocabulary.small)}
    out: list[str] = []
    last: _Token | None = None
    for token in left:
        between = (t for t in tokens if last and last.end <= t.start < token.start)
        gap = text[last.end : token.start] if last else ","
        if not re.search(r"[,;:()?!\n]|\. ", gap) and all(t.start in small for t in between):
            out[-1] += gap + token.raw
        else:
            out.append(token.raw)
        last = token
    return tuple(dict.fromkeys(out))


# --- the same question, or one like it -------------------------------------------------------


def sameness(text: str) -> str:
    """The same for two questions that differ only in case, accents and punctuation."""
    return " ".join(t.word for t in _tokens(text))


@dataclass(frozen=True, slots=True)
class Gist:
    stems: frozenset[str]
    must: frozenset[str]  # numbers and cautions: with others, it is another question
    open_question: bool


def gist(text: str, vocabulary: Vocabulary) -> Gist:
    words = [t.word for t in _tokens(_YES_NO.sub(" ", text))]
    must = {w for w in words if any(c.isdigit() for c in w)}
    must |= {" ".join(p) for p in _said(words, vocabulary.cautions)}
    return Gist(
        stems=frozenset(w[:_STEM] for w in words if not _any(w, vocabulary.small)),
        must=frozenset(must),
        open_question=_is_open(text, vocabulary),
    )


def alike(a: Gist, b: Gist) -> float:
    """0 when they cannot be compared; otherwise the share of words they have in common."""
    if a.must != b.must or a.open_question != b.open_question or not a.stems or not b.stems:
        return 0.0
    return len(a.stems & b.stems) / len(a.stems | b.stems)


# --- what the records support ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Records:
    """The measures behind a question, as declared, and whether a review or a check disagrees."""

    states: Sequence[Implementation | None] = ()
    contradicted: bool = False
    has_policy: bool = False


def supported(records: Records) -> tuple[ClientValue | None, NoValueReason | None]:
    """The value the measures say, or why they say none."""
    if not records.states:
        return None, "no_measures"
    if None in records.states:
        return None, "not_assessed"
    if records.contradicted:
        return None, "contradicted"
    if all(s == "implemented" for s in records.states):
        return "yes", None
    return ("no" if all(s == "not_implemented" for s in records.states) else "partly"), None


@dataclass(frozen=True, slots=True)
class Verdict:
    value: ClientValue | None
    reasons: tuple[NoValueReason, ...] = ()
    details: tuple[str, ...] = ()


def propose(reading: Reading, records: Records) -> Verdict:
    """The value a person may save as it is, or every reason why the records do not settle it."""
    if not reading.topics:
        return Verdict(
            None, ("no_topic", "open_question") if reading.open_question else ("no_topic",)
        )
    reasons: list[NoValueReason] = []
    if len(reading.topics) > 1:
        reasons.append("several_topics")
    if reading.open_question:
        reasons.append("open_question")
    if reading.wording:
        reasons.append("wording")
    if reading.details:
        reasons.append("details")
    if not reading.implied:
        reasons.append("broader")
    value, reason = supported(records)
    if reason:
        reasons.append(reason)
    if value == "yes" and reading.document and not records.has_policy:
        reasons.append("no_policy")
    return Verdict(None if reasons else value, tuple(reasons), reading.details)


def contradicts(value: ClientValue | None, reading: Reading, records: Records) -> bool:
    """Whether what a person answered says more than the records do."""
    if reading.wording or not records.states:
        return False
    if value == "yes":
        return records.contradicted or any(
            s in ("partially_implemented", "not_implemented") for s in records.states
        )
    return value == "partly" and all(s == "not_implemented" for s in records.states)


def phrases(listed: Iterable[str]) -> tuple[Phrase, ...]:
    return tuple(tuple(term.split()) for term in listed)
