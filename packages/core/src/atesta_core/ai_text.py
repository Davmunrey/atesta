"""The guards around a draft written by a model (ai-drafts spec, ADR-010). Pure, no I/O.

What goes out loses personal data and travels inside delimiters that its own text cannot forge.
What comes back is checked by fixed rules: its sources exist, its figures are pointed out, and it
gives no value and no verdict. None of this trusts the model.
"""

import math
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from atesta_core.client_questions import fold_word

REMOVED = "[removed]"
ANOTHER_CLIENT = "[another client]"
RELEVANT = 0.3  # the share of a request's words, by how rare they are, that a passage must have

_PERSONAL = re.compile(
    r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}"
    r"|\b[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?\b"  # IBAN
    r"|\b[Ee][Ss]\d{2}(?:[ -]?\d{4}){5}\b"
    # DNI and NIE. A lower-case letter after a space is a word: "12 345 678 y".
    r"|\b\d{1,2}\.?\d{3}\.?\d{3}(?:[ -]{0,2}[A-Z]|-?[a-z])\b"
    r"|\b[XYZxyz][ -]?\d\.?\d{3}\.?\d{3}[ -]?[A-Za-z]\b"
    # The numbers may follow "Tel." or "ext/", never the figures of a longer one.
    r"|(?<!\w)(?<!\d[.,/-])(?:\+|00)[1-9](?:[ ().-]{0,3}\d){7,13}"  # with its country
    # and a Spanish one without: nine digits, by twos and threes
    r"|(?<![\w(])(?<!\d[.,/-])\(?(?=(?:[ .()-]{0,3}\d){9}(?!\d))[6-9]\d{1,2}\)?"
    r"(?:[ .-]{0,3}\d{2,3}){2,3}(?!\w)"
)
_HIDDEN = re.compile(r"\[removed \d{1,3}\]")
_FORGED = re.compile(r"<\s*+/?+\s*+(?=passage)", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+")
_HEADING = re.compile(r"^## +(.*)$", re.MULTILINE)
_URL = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]\"']+", re.IGNORECASE)
_FIGURE = re.compile(r"\d+(?:[.,]\d+)*")
_LIST_NUMBER = re.compile(r"^[^\S\n]*+\d+[.)]\s", re.MULTILINE)
_VALUE = re.compile(
    r"\W*(?:(?:yes|sí|partially|partly|parcialmente|not applicable|no aplica|n/a)\b"
    r"|(?:no|si)\s*(?:[,.:;!*]|$))",
    re.IGNORECASE,
)
# What a verdict is about. Alone, "conforme a la política" or "a compliance officer" give none.
_JUDGED = (
    r"(?:medidas?|control(?:es)?|requisitos?|normas?|normativa|organización|empresa|reglamento|ley"
    r"|(?-i:[A-Z]{2,}\d*))"  # or anything named by its initials
)
_GRADE = re.compile(
    r"\bcomplies\b|\bcomplied\b|(?<!must )(?<!should )(?<!shall )(?<!to )\bcomply\b"
    r"|\b(?:non-?compliant|non-?compliance|compliant)\b|\bin (?:full )?compliance with\b"
    r"|\bnon-?conformit(?:y|ies)\b|\bcertified\b"
    r"|\b(?:hold|holds|have|has|obtained|maintain|maintains|our)\b[^.\n]{0,40}\bcertifications?\b"
    r"|\bcertification\b[^.\n]{0,20}\b(?:valid|current|in force)\b"
    r"|\b(?:control|measure|requirement|organi[sz]ation|audit)s?\s+"
    r"(?:pass(?:es|ed)|fail(?:s|ed)"
    r"|(?:is|are|was|were|has been|have been)\s+(?:not\s+|fully\s+)?(?:met|satisfied))\b"
    rf"|\b{_JUDGED}\b[^.\n]{{0,30}}\bcumpl(?:en?|id[oa]s?)\b"
    rf"|\bcumpl(?:en?|imos|ido)\b[^.\n]{{0,30}}\b{_JUDGED}\b"
    r"|(?:^|[.\n])\W{0,9}(?:no\s+)?cumpl(?:en?|imos)\s*(?:[.!\n]|$)"
    r"|\b(?:es|son|somos|está|están|estamos)\s+(?:\w+\s+)?conformes?\b|\bno conformidad(?:es)?\b"
    r"|\b(?:estamos|están?|somos)\s+certificad[oa]s?\b"
    r"|\b(?:tenemos|tiene|contamos|cuenta|disponemos|dispone|poseemos|nuestra)\b"
    r"[^.\n]{0,40}\bcertificación\b"
    r"|\bcertificación\b[^.\n]{0,30}\b(?:vigente|en vigor)\b",
    re.IGNORECASE,
)
_COMMON = frozenset(
    fold_word(w)
    for w in _WORD.findall("""
    a an and any are as at be by can do does for from has have how if in is it its many not of
    often on or our such that the their them there they this to us was we what when where which
    who whom why will with you your
    al algún alguna como con cuál cuáles cuándo cuánto de del dónde e el ella en entre es esta
    este esto hay la las le lo los más nos o para pero por que quién se ser si sin sobre son
    su sus tiene tienen u un una y ya
    """)
)


@dataclass(frozen=True, slots=True)
class Passage:
    key: str  # which record it is, for the log: ids only
    about: str  # what the person sees as the source
    text: str


@dataclass(frozen=True, slots=True)
class Part:
    kind: str
    text: str
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Section:
    heading: str  # "" for what comes before the first one
    text: str  # with its heading


def redact(text: str) -> str:
    """Without the personal data that has a shape. A name has none: it stays."""
    return _PERSONAL.sub(REMOVED, text)


def hide(text: str) -> tuple[str, dict[str, str]]:
    """The same with a numbered mark in each place, and what each mark stands for. A mark that was
    already in the text is not ours: its number is not used and it stays as it is."""
    taken = set(_HIDDEN.findall(text))
    free = (mark for n in range(1, 1000) if (mark := f"[removed {n}]") not in taken)
    marks: dict[str, str] = {}

    def number(found: re.Match[str]) -> str:
        if found[0] not in marks:
            marks[found[0]] = next(free, REMOVED)
        return marks[found[0]]

    hidden = _PERSONAL.sub(number, text)
    return hidden, {mark: what for what, mark in marks.items() if mark != REMOVED}


def restore(text: str, kept: Mapping[str, str]) -> str:
    return _HIDDEN.sub(lambda mark: kept.get(mark[0], mark[0]), text)


def without_names(text: str, names: Collection[str]) -> str:
    """Without the names of other clients, however they are capitalised."""
    longest_first = sorted((n for n in map(str.strip, names) if n), key=len, reverse=True)
    if not longest_first:
        return text
    named = "|".join(re.escape(n) for n in longest_first)
    return re.sub(rf"(?<!\w)(?:{named})(?!\w)", ANOTHER_CLIENT, text, flags=re.IGNORECASE)


def frame(passages: Sequence[Passage], mark: str, letter: str = "S") -> str:
    """The numbered passages, S1 onwards. `mark` is drawn for each request. Another letter frames
    text that is not a source, so that nothing can cite it."""
    framed = []
    for number, passage in enumerate(passages, start=1):
        about = " ".join(re.sub(r'[<>"]', "", passage.about).split())
        text = _FORGED.sub("(", passage.text)
        framed.append(
            f'<passage-{mark} id="{letter}{number}" about="{about}">\n{text}\n</passage-{mark}>'
        )
    return "\n\n".join(framed)


def _spans(body: str) -> list[tuple[str, int, int]]:
    """Heading, start and end of each section with something in it."""
    found = [(m[1].strip(), m.start()) for m in _HEADING.finditer(body)]
    starts = [("", 0), *found]
    ends = [start for _, start in found] + [len(body)]
    return [
        (heading, start, end)
        for (heading, start), end in zip(starts, ends, strict=True)
        if body[start:end].strip()
    ]


def sections(body: str) -> list[Section]:
    return [Section(heading, body[start:end].strip()) for heading, start, end in _spans(body)]


def replace_section(body: str, index: int, text: str) -> str:
    """The same text with one section changed; the others keep every character."""
    _, start, end = _spans(body)[index]
    after = body[end:]
    return body[:start] + text.strip() + (f"\n\n{after}" if after else "\n")


def _words(text: str) -> set[str]:
    """Folded, without what says nothing, and without a plural's ending."""
    folded = (fold_word(w) for w in _WORD.findall(text))
    return {
        w[:-1] if len(w) > 4 and w.endswith("s") else w
        for w in folded
        if len(w) > 1 and w not in _COMMON
    }


def rank(query: str, passages: Sequence[Passage], limit: int) -> list[Passage]:
    """The passages that share enough of the query's words, the closest first. Two languages share
    almost none, so a question and a policy in different ones do not meet."""
    wanted = _words(query)
    if not wanted:
        return []
    having = [_words(f"{p.about} {p.text}") & wanted for p in passages]
    weight = {
        w: math.log(1 + len(passages) / (0.5 + sum(w in found for found in having))) for w in wanted
    }
    whole = sum(weight.values())
    scored = [
        (sum(weight[w] for w in found) / whole, passage)
        for found, passage in zip(having, passages, strict=True)
        if found
    ]
    best = sorted(scored, key=lambda s: -s[0])  # stable: ties keep the order they came in
    return [passage for score, passage in best if score >= RELEVANT][:limit]


def invalid_sources(parts: Sequence[Part], given: int) -> bool:
    """Whether any part says nothing, has no source, or names one that was not given."""
    known = {f"S{number}" for number in range(1, given + 1)}
    return any(
        not part.text.strip() or not part.sources or not set(part.sources) <= known
        for part in parts
    )


def unsupported(text: str, sources: Sequence[str]) -> list[str]:
    """The links and figures that no source has, as written, for a person to check."""
    behind = "\n".join(sources)
    links = [u.rstrip(".,;:!?") for u in _URL.findall(text)]
    figures = _FIGURE.findall(_LIST_NUMBER.sub("", _URL.sub(" ", text)))
    known = set(_FIGURE.findall(behind))
    missing = [u for u in links if u not in behind] + [f for f in figures if f not in known]
    return list(dict.fromkeys(missing))


def grades(text: str) -> bool:
    """Whether it states compliance, a result or a certification: that is a person's (ADR-005)."""
    return _GRADE.search(text) is not None


def opens_with_a_value(text: str) -> bool:
    """Whether an answer starts with yes, no or partly, which only a person gives."""
    return _VALUE.match(text) is not None
