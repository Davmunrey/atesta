"""Rules that read a certificate, a contract or a policy (document-reading spec).

Pure: text in, proposals out. No model takes part (ADR-010 amendment 2). Each proposal carries the
page and the words it comes from, and what the document does not say clearly is never settled here:
several different values become options for the person. The words the rules look for are data
(`Words`), so both languages live outside the code.
"""

import re
import unicodedata
from bisect import bisect_left
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from atesta_core.dates import add_months

type Kind = Literal["certificate", "contract", "policy"]
type Basis = Literal["stated", "calculated"]

KINDS: tuple[Kind, ...] = ("certificate", "contract", "policy")
QUOTE = 200
VALUE = 400
MAX_OPTIONS = 5
_LABELLED = re.compile(r"[^:.,]{2,45}:\s")
_DATE_HEADS = re.compile(r"\b(?:fecha|date|valid|expir|caduc|emi)\w*")
_RANGE = frozenset(
    {"a", "al", "hasta", "hasta el", "y hasta el", "to", "until", "through", "-", "–"}
)
_SPACES = re.compile(r"[ \t\u00a0\u2000-\u200b\u202f]+")


@dataclass(frozen=True, slots=True)
class Candidate:
    value: str  # a date is ISO 8601
    page: int | None  # from 1; a Word file has no pages of its own
    quote: str
    basis: Basis = "stated"


@dataclass(frozen=True, slots=True)
class Finding:
    """What the document says about one field: one value, or several that a person tells apart."""

    value: Candidate | None = None
    options: tuple[Candidate, ...] = ()


@dataclass(frozen=True, slots=True)
class Term:
    term: str
    page: int | None
    quote: str


@dataclass(frozen=True, slots=True)
class Reading:
    kind: Kind | None
    fields: Mapping[str, Finding] = field(default_factory=dict)
    terms: tuple[Term, ...] = ()
    ours: bool = False  # a certificate of the organization itself, not of a supplier


def fold(text: str) -> str:
    """Lower case without accents, one character for each one: positions are the same in both."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[0] for c in text)


def _pattern(source: str) -> re.Pattern[str]:
    return re.compile(source.replace(" ", r"\s+").replace(r"\s+?", r"\s*"), re.M)


def _label(source: str) -> re.Pattern[str]:
    return _pattern(rf"(?<!\w)(?:{source})(?!\w)")


@dataclass(frozen=True, slots=True)
class _KindWords:
    heading: re.Pattern[str]
    body: tuple[re.Pattern[str], ...]


type _Labels = tuple[re.Pattern[str], ...]
type _Tiers = tuple[_Labels, ...]


class Words:
    """The vocabulary, compiled once."""

    def __init__(self, raw: Mapping[str, Any]) -> None:
        def labels(section: str, key: str) -> _Labels:
            return tuple(_label(s) for s in raw[section][key])

        def tiers(section: str, key: str) -> _Tiers:
            return tuple(tuple(_label(s) for s in tier) for tier in raw[section][key])

        dates, company = raw["dates"], raw["company"]
        self.months = {name: i for i, names in enumerate(dates["months"], 1) for name in names}
        self.numbers = {name: i for i, names in enumerate(dates["numbers"], 1) for name in names}
        self.laws = _pattern(dates["laws"])
        self.not_period = _pattern(dates["not_period"])
        self.not_expires = _pattern(dates["not_expires"])
        self.not_after = {k: _pattern(v) for k, v in dates["not_after"].items()}
        self.table_heads = _pattern(dates["table_heads"])
        self.dates = _date_patterns("|".join(sorted(self.months, key=len, reverse=True)))
        self.lead_ins = _pattern(company["lead_ins"])
        self.openers = frozenset(company["openers"])
        self.joiners = frozenset(company["joiners"])
        joiners = "|".join(re.escape(j) for j in company["joiners"])
        word = r"[A-ZÁÉÍÓÚÜÑÇÀÈÒ0-9][\w&.'’+-]*"
        self.company = re.compile(
            rf"(?<![\w.])({word}(?:[ ](?:(?:{joiners})[ ]){{0,2}}{word}){{0,7}}?),?[ ]"
            rf"({company['suffixes']})(?![\w])"
        )
        self.kinds = {
            k: _KindWords(
                _pattern(raw["kind"][k]["heading"]),
                tuple(_pattern(s) for s in raw["kind"][k]["body"]),
            )
            for k in KINDS
        }
        self.other = _pattern(raw["kind"]["other"])
        self.standards = [
            (s["key"], _pattern(rf"(?<!\w)(?:{s['pattern']})(?!\w)")) for s in raw["standards"]
        ]
        certificate, contract, policy = raw["certificate"], raw["contract"], raw["policy"]
        self.issuer_labels = labels("certificate", "issuer_labels")
        self.issuer_marks = tuple(_pattern(rf"^\W*(?:{s}) ?:") for s in certificate["issuer_marks"])
        self.issuer_verbs = _pattern(certificate["issuer_verbs"])
        self.holder_labels = labels("certificate", "party_labels")
        self.holder_leads = _pattern(certificate["party_leads"])
        self.supplier_labels = labels("contract", "party_labels")
        self.supplier_roles = _pattern(contract["roles"])
        self.other_roles = _pattern(contract["other_roles"])
        self.scopes = {
            "certificate": labels("certificate", "scope_labels"),
            "contract": labels("contract", "scope_labels"),
        }
        self.starts = {k: tiers(k, "starts") for k in ("certificate", "contract")}
        self.not_starts = {k: _pattern(raw[k]["not_starts"]) for k in ("certificate", "contract")}
        self.expires = {k: tiers(k, "expires") for k in ("certificate", "contract")}
        number = "|".join(sorted(self.numbers, key=len, reverse=True))
        # "dos años", "24 meses", and "dieciocho (18) meses", where the figure is what counts.
        named = r"(?:\w+ ){1,3}?\((?P<p>\d{1,2})\)"
        figure = rf"(?:{named}|(?P<n>\d{{1,2}}|{number})(?: ?\(\w+\))?)"
        units = f"(?:(?P<y>{dates['years']})|(?P<m>{dates['months_unit']}))"
        self.durations = {
            k: tuple(
                _pattern(s.replace("(Y|M)", units).replace("N ", figure + " "))
                for s in raw[k]["durations"]
            )
            for k in ("certificate", "contract")
        }
        self.not_durations = _pattern(contract["not_durations"])
        self.contract_names = _pattern(contract["names"])
        self.indefinite = _pattern(contract["indefinite"])
        self.scope_verbs = _pattern(contract["scope_verbs"])
        self.terms = {k: tuple(_pattern(s) for s in v) for k, v in raw["terms"].items()}
        self.terms_not = _pattern(raw["terms_not"]["before"])
        self.terms_not_after = _pattern(raw["terms_not"]["after"])
        self.versions = labels("policy", "version_labels")
        self.not_versions = _pattern(policy["not_versions"])
        # "Revisión: 15 de mayo" and "Revisión: 12 meses" are a day and a period, not versions.
        after = "|".join([*sorted(self.months, key=len, reverse=True), units])
        after = re.sub(r"\?P<[ym]>", "?:", after)
        self.no_version = _pattern(rf"[^\S\n]*(?:de |of )?(?:{after})\b")
        self.approvers = labels("policy", "approver_labels")
        self.approver_ends = _pattern(policy["approver_ends"])
        self.approved = labels("policy", "approved_labels")
        self.not_approved = _pattern(policy["not_approved"])
        self.date_labels = labels("policy", "date_labels")


def _date_patterns(months: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?<![\w/.-])(?:"
        rf"(?P<y1>(?:19|20)\d\d)[-/.](?P<m1>\d\d?)[-/.](?P<d1>\d\d?)"
        rf"|(?P<a2>\d\d?)(?P<s2>[-/.])(?P<b2>\d\d?)(?P=s2)(?P<y2>(?:19|20)\d\d)"
        rf"|(?P<d3>\d\d?)(?:º|st|nd|rd|th|o)?[\s-]+(?:de\s+|of\s+)?(?P<m3>{months})\.?,?[\s-]+"
        rf"(?:del?\s+)?(?P<y3>(?:19|20)\d\d)"
        rf"|(?P<m4>{months})\.?\s+(?P<d4>\d\d?)(?:st|nd|rd|th)?,?\s+(?P<y4>(?:19|20)\d\d)"
        rf")(?![\w/-]|\.\d)"
    )


# --- the text ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Page:
    number: int | None
    text: str
    folded: str

    def quote(self, start: int, end: int) -> str:
        """The line, or as much of it as fits around the words found."""
        left = self.text.rfind("\n", 0, start) + 1
        right = self.text.find("\n", end)
        right = len(self.text) if right < 0 else right
        if right - left > QUOTE:
            room = max(0, QUOTE - (end - start)) // 2
            left, right = max(left, start - room), min(right, end + room)
            left, right = _whole_words(self.text, left, right, start, end)
        return " ".join(self.text[left:right].split())[:QUOTE]


def _whole_words(text: str, left: int, right: int, start: int, end: int) -> tuple[int, int]:
    while left < start and left > 0 and not text[left - 1].isspace():
        left += 1
    while right > end and right < len(text) and not text[right].isspace():
        right -= 1
    return left, right


def _tidy(text: str) -> list[str]:
    return [_SPACES.sub(" ", line).strip() for line in text.splitlines()]


def _unwrapped(text: str) -> str:
    """Lines broken only because the page ended are one line again."""
    lines = _tidy(text)
    longest = max((len(line) for line in lines), default=0)
    out: list[str] = []
    wraps = False
    for line in lines:
        if not line:
            wraps = False
            continue
        new = _LABELLED.match(line) or len(_DATE_HEADS.findall(fold(line))) > 1
        if wraps and out and not new:
            out[-1] += " " + line
        else:
            out.append(line)
        wraps = longest >= 60 and len(line) >= 0.75 * longest and line[-1] not in ".:;"
    return "\n".join(out)


def _pages(pages: Sequence[str], numbered: bool) -> list[_Page]:
    out = []
    for i, raw in enumerate(pages, 1):
        text = unicodedata.normalize("NFKC", raw)
        text = _unwrapped(text) if numbered else "\n".join(_tidy(text))
        out.append(_Page(i if numbered else None, text, fold(text)))
    return out


# --- dates -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Date:
    values: tuple[date, ...]  # two when 03/04/2025 may be read either way
    start: int
    end: int


class _Dates:
    """Every date of the document that is not the date of a law."""

    def __init__(self, pages: Sequence[_Page], words: Words, spanish: bool) -> None:
        self.words = words
        found = [(p, m) for p in pages for m in words.dates.finditer(p.folded)]
        pairs = [(int(m["a2"]), int(m["b2"])) for _, m in found if m["y2"]]
        day_first = spanish or any(a > 12 for a, _ in pairs)
        month_first = not day_first and any(b > 12 for _, b in pairs)
        self.on: dict[int, list[_Date]] = {id(p): [] for p in pages}
        for page, m in found:
            if words.laws.search(page.folded[max(0, m.start() - 90) : m.start()]):
                continue
            values = tuple(self._values(m, day_first, month_first))
            if values:
                self.on[id(page)].append(_Date(values, m.start(), m.end()))

    def _values(self, m: re.Match[str], day_first: bool, month_first: bool) -> Iterator[date]:
        if m["y1"]:
            tries = [(m["y1"], m["m1"], m["d1"])]
        elif m["y2"]:
            tries = [(m["y2"], m["b2"], m["a2"]), (m["y2"], m["a2"], m["b2"])]
            tries = tries[:1] if day_first else tries[1:] if month_first else tries
        elif m["y3"]:
            tries = [(m["y3"], str(self.words.months[m["m3"]]), m["d3"])]
        else:
            tries = [(m["y4"], str(self.words.months[m["m4"]]), m["d4"])]
        seen = set()
        for y, month, day in tries:
            try:
                value = date(int(y), int(month), int(day))
            except ValueError:
                continue
            if value not in seen:
                seen.add(value)
                yield value

    def between(self, page: _Page, start: int, end: int) -> list[_Date]:
        on = self.on[id(page)]
        first = bisect_left(on, start, key=lambda d: d.start)
        return on[first : bisect_left(on, end, key=lambda d: d.start)]

    def after(self, page: _Page, at: int, other: re.Pattern[str], reach: int = 40) -> _Date | None:
        """The first date within reach after a position, unless a label of another date (`other`)
        stands in between."""
        on = self.on[id(page)]
        i = bisect_left(on, at, key=lambda d: d.start)
        if i == len(on) or on[i].start - at > reach:
            return None
        found = on[i]
        between = re.sub(r"\([^()]*\)", " ", page.folded[at : found.start])
        if other.search(between):
            return None
        breaks = page.folded[at : found.start].count("\n")
        if breaks:  # a line of several dates belongs to a line of several headings: _in_table
            end = page.folded.find("\n", found.end)
            another = i + 1 < len(on) and (end < 0 or on[i + 1].start < end)
            if breaks > 1 or another:
                return None
        return found


def _from_date(page: _Page, found: _Date, start: int) -> list[Candidate]:
    quote = page.quote(start, found.end)
    return [Candidate(v.isoformat(), page.number, quote) for v in found.values]


def _settle(candidates: Iterable[Candidate]) -> Finding:
    """One value when every mention agrees; otherwise the person tells them apart."""
    distinct: dict[str, Candidate] = {}
    for c in candidates:
        distinct.setdefault(fold(c.value), c)
    found = tuple(distinct.values())
    if len(found) == 1:
        return Finding(value=found[0])
    return Finding(options=found[:MAX_OPTIONS])


def _in_table(
    page: _Page,
    dates: _Dates,
    labels: _Labels,
    refuse: re.Pattern[str] | None,
    other: re.Pattern[str],
) -> list[Candidate]:
    """Dates under their headings: a line of labels and, below, a line with as many dates."""
    out: list[Candidate] = []
    position = 0
    lines = page.folded.split("\n")
    for line, below in zip(lines, lines[1:], strict=False):
        start, next_start = position, position + len(line) + 1
        position = next_start
        under = dates.between(page, next_start, next_start + len(below))
        if len(under) < 2 or dates.between(page, start, next_start):
            continue
        heads: list[int] = []
        last = 0
        for m in dates.words.table_heads.finditer(line):
            if not heads or line[last : m.start()].strip() != "/":  # the same in two languages
                heads.append(m.start())
            last = m.end()
        if len(heads) != len(under):
            continue
        for i, found in enumerate(under):
            cell = line[heads[i] : heads[i + 1] if i + 1 < len(heads) else None].strip()
            if refuse and refuse.search(cell):
                continue
            if any(p.match(cell) for p in labels) and not other.search(cell):
                out += _from_date(page, found, found.start)
    return out


def _period(pages: Sequence[_Page], dates: _Dates) -> tuple[list[Candidate], list[Candidate]]:
    """Two dates with only a joining word between: "from 1 March 2025 to 28 February 2027"."""
    starts, ends = [], []
    for page in pages:
        on = dates.on[id(page)]
        for first, last in zip(on, on[1:], strict=False):
            between = page.folded[first.end : last.start].strip()
            before = page.folded[max(0, first.start - 90) : first.start]
            if dates.words.not_period.search(before):
                continue
            if between in _RANGE and first.values[-1] < last.values[0]:
                quote = page.quote(first.start, last.end)
                starts += [Candidate(v.isoformat(), page.number, quote) for v in first.values]
                ends += [Candidate(v.isoformat(), page.number, quote) for v in last.values]
    return starts, ends


def _an_aside(before: str, after: str) -> bool:
    """Whether a label is only part of a parenthesis: "Expiry date (3 years from issue): ...\""""
    opened = before.rfind("(")
    inside = opened > before.rfind(")") and before[opened + 1 :].strip() != ""
    return inside and ")" in after


def _labelled_date(
    pages: Sequence[_Page],
    dates: _Dates,
    tiers: _Tiers,
    refuse: re.Pattern[str] | None,
    other: re.Pattern[str],
) -> list[Candidate]:
    """The dates of the most specific label that has any. `refuse` says that the label itself is of
    another date, and `other` finds the label of another date after it."""
    for labels in tiers:
        found: list[Candidate] = []
        taken: set[tuple[int, int]] = set()
        for page in pages:
            for pattern in labels:
                for m in pattern.finditer(page.folded):
                    near = max(0, m.start() - 160)
                    line = page.folded.rfind("\n", near, m.start()) + 1 or near
                    if refuse and refuse.search(page.folded[line : m.start()] + " "):
                        continue
                    hit = dates.after(page, m.end(), other)
                    if hit is None or (id(page), hit.start) in taken:
                        continue
                    if refuse and refuse.search(page.folded[m.start() : hit.start]):
                        continue
                    if _an_aside(page.folded[line : m.start()], page.folded[m.end() : hit.start]):
                        continue
                    taken.add((id(page), hit.start))
                    found += _from_date(page, hit, m.start())
            found += _in_table(page, dates, labels, refuse, other) if not found else []
        if found:
            return found
    return []


# --- names -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Company:
    page: _Page
    name: str
    start: int
    end: int

    @property
    def key(self) -> str:
        return company_key(self.name)

    def candidate(self) -> Candidate:
        return Candidate(self.name, self.page.number, self.page.quote(self.start, self.end))


def company_key(name: str) -> str:
    """A company name without its legal form or punctuation, to compare two of them."""
    words = re.sub(r"[^\w& ]", " ", re.sub(r"(?<=\w)\.(?=\w\b)", "", fold(name))).split()
    forms = {"sl", "sa", "slu", "sau", "slp", "sll", "sc", "scp", "scoop", "ltd", "limited"}
    forms |= {"llc", "llp", "inc", "corp", "corporation", "gmbh", "ag", "se", "plc", "bv", "nv"}
    forms |= {"s", "l", "a", "u", "c", "p", "b", "v", "n", "coop", "sarl", "sas", "oy", "ab"}
    while len(words) > 1 and words[-1] in forms:
        words.pop()
    return " ".join(words)


def same_company(one: str, other: str) -> bool:
    """Two keys of one company: equal, or one is the start of the other, as in "Nube Clara" and
    "Nube Clara Hosting"."""
    short, long = sorted((one, other), key=len)
    return bool(short) and (short == long or (len(short) > 3 and long.startswith(f"{short} ")))


def _company(page: _Page, m: re.Match[str], words: Words) -> _Company | None:
    start, name = m.start(1), m[0]
    line = max(page.folded.rfind("\n", 0, start) + 1, start - 90)
    lead = words.lead_ins.match(page.folded[line : m.end()])
    if lead and line + lead.end() > start:
        name = name[line + lead.end() - start :]
        start = line + lead.end()
    while " " in name:
        first, rest = name.split(" ", 1)
        if fold(first).strip(".") not in words.openers:
            break
        start += len(first) + 1
        name = rest
    return _Company(page, name.strip(), start, m.end()) if company_key(name) else None


def _companies(pages: Sequence[_Page], words: Words) -> list[_Company]:
    found = (_company(p, m, words) for p in pages for m in words.company.finditer(p.text))
    return [c for c in found if c]


def _after_label(pages: Sequence[_Page], labels: _Labels, words: Words) -> list[_Company]:
    """Companies named right after one of the labels, by the first label that has any."""
    for pattern in labels:
        found = []
        for page in pages:
            for m in pattern.finditer(page.folded):
                gap = re.compile(r"[\s:.,-]*").match(page.text, m.end())
                hit = words.company.match(page.text, gap.end() if gap else m.end())
                company = _company(page, hit, words) if hit else None
                if company:
                    found.append(company)
        if found:
            return found
    return []


# --- lines and labels --------------------------------------------------------------------------


def _first_lines(page: _Page, count: int = 12) -> list[tuple[int, str, str]]:
    out, position = [], 0
    for line in page.text.split("\n"):
        out.append((position, line, page.folded[position : position + len(line)]))
        position += len(line) + 1
    return out[:count]


def _is_heading(line: str) -> bool:
    return len(line) <= 140 and not line.rstrip().endswith((".", ";", ","))


def _value_after(page: _Page, end: int, *, loose: bool) -> tuple[int, int] | None:
    """The span of the value a label introduces: the rest of its line, or the next line.

    Without a colon the label may be an ordinary word, so the value must look like one: it starts
    with a capital letter or a figure (`loose`), or it stands alone on the next line."""
    rest_end = page.text.find("\n", end)
    rest_end = len(page.text) if rest_end < 0 else rest_end
    rest = page.text[end:rest_end]
    marked = re.match(r"\s*[:.]+[-–]?\s*", rest)
    start = end + (marked.end() if marked else len(rest) - len(rest.lstrip()))
    if start < rest_end:
        first = page.text[start]
        if marked or (loose and (first.isupper() or first.isdigit())):
            return start, rest_end
        return None
    following = page.text.find("\n", rest_end + 1)
    following = len(page.text) if following < 0 else following
    return (rest_end + 1, following) if rest_end + 1 < following else None


def _continued(page: _Page, end: int) -> int:
    """A value broken over several lines goes on while the next one starts in lower case."""
    while (
        end + 1 < len(page.text)
        and page.text[end - 1] not in ".:;"
        and (page.text[end + 1].islower())
    ):
        following = page.text.find("\n", end + 1)
        end = len(page.text) if following < 0 else following
    return end


def _sentence(text: str, start: int, end: int) -> int:
    """Where the first sentence of a span ends; "S.L." and "n.º" do not end one."""
    for m in re.finditer(r"(?<=[a-záéíóúñ)0-9]{2})\.(?=\s|$)", text[start:end]):
        return start + m.end()
    return end


def _scope(pages: Sequence[_Page], labels: _Labels, kind: str) -> Finding:
    for pattern in labels:
        for page in pages:
            for m in pattern.finditer(page.folded):
                line = page.folded.rfind("\n", 0, m.start()) + 1
                before = page.folded[line : m.start()]
                if kind == "contract" and any(
                    len(w) > 9 and not w.isdigit() for w in re.findall(r"\w+", before)
                ):
                    continue  # a word in a sentence, not the name of a clause
                span = _value_after(page, m.end(), loose=before.strip() == "")
                if span is None:
                    continue
                start, end = span
                if any(o.fullmatch(page.folded[start:end].strip(" :.")) for o in labels):
                    span = _value_after(page, end, loose=False)  # the same label in two languages
                    if span is None:
                        continue
                    start, end = span
                repeated = (  # the label again on the same line, in the other language
                    o
                    for o in pattern.finditer(page.folded, start + 9, end)
                    if ":" in page.folded[o.end() : o.end() + 2]
                )
                again = next(repeated, None)
                end = again.start() if again else _continued(page, end)
                end = _sentence(page.text, start, end)
                value = " ".join(page.text[start:end].split()).rstrip(" .")[:VALUE]
                if len(value) > 9:
                    return Finding(Candidate(value, page.number, page.quote(start, end)))
    return Finding()


def _what_it_does(pages: Sequence[_Page], words: Words) -> Finding:
    for page in pages:
        m = words.scope_verbs.search(page.folded)
        if m:
            line_end = page.text.find("\n", m.end())
            end = _sentence(page.text, m.end(), len(page.text) if line_end < 0 else line_end)
            value = " ".join(page.text[m.start() : end].split()).rstrip(" .")[:VALUE]
            if len(value) > 20:
                return Finding(Candidate(value, page.number, page.quote(m.start(), end)))
    return Finding()


# --- one kind at a time ------------------------------------------------------------------------


def _kind(pages: Sequence[_Page], words: Words) -> Kind | None:
    if not pages:
        return None
    heads = [f for _, line, f in _first_lines(pages[0], 6) if _is_heading(line)]
    body = "\n".join(p.folded for p in pages[:3])
    if heads and any(words.other.search(h) for h in heads[:2]):
        return None
    scores: dict[Kind, int] = {}
    for kind, w in words.kinds.items():
        heading = any(w.heading.search(h) for h in heads)
        scores[kind] = 2 * heading + sum(bool(p.search(body)) for p in w.body) if heading else 0
        if heading and any(w.heading.match(h) for h in heads[:2]):
            scores[kind] += 2
    best = max(scores, key=lambda k: scores[k])
    ranked = sorted(scores.values(), reverse=True)
    return best if ranked[0] >= 2 and ranked[0] > ranked[1] else None


def _goes_on(line: str, folded: str, following: str, words: Words) -> bool:
    """Whether a title is broken over two lines."""
    if re.search(r"\b(de|del|la|las|los|el|y|of|and|the|for)$", folded):
        return True
    shouted = len(line) >= 30 and line.isupper() and following.isupper()
    section = any(p.search(fold(following)) for k in words.kinds.values() for p in k.body)
    return shouted and not section and not re.search(r"[\d.,:]", following)


def _title(pages: Sequence[_Page], heading: re.Pattern[str], words: Words) -> Finding:
    lines = _first_lines(pages[0])
    for start, line, folded in lines:
        labelled = re.match(r"(titulo|title)\s*:?\s+(?=\S)", folded)
        if labelled and heading.search(folded):
            at, end = start + labelled.end(), start + len(line)
            return Finding(
                Candidate(line[labelled.end() :][:200], pages[0].number, pages[0].quote(at, end))
            )
    for i, (start, line, folded) in enumerate(lines):
        if not _is_heading(line) or not heading.search(folded):
            continue
        end = start + len(line)
        following = lines[i + 1][1] if i + 1 < len(lines) else ""
        if following and _goes_on(line, folded, following, words):
            end = lines[i + 1][0] + len(lines[i + 1][1])
        value = " ".join(pages[0].text[start:end].split())
        return Finding(Candidate(value[:200], pages[0].number, pages[0].quote(start, end)))
    return Finding()


def _standard(pages: Sequence[_Page], words: Words) -> Finding:
    found: dict[str, Candidate] = {}
    for page in pages:
        for key, pattern in words.standards:
            for m in pattern.finditer(page.folded):
                value = " ".join(page.text[m.start() : m.end()].split())
                candidate = Candidate(value, page.number, page.quote(m.start(), m.end()))
                if key not in found or len(value) > len(found[key].value):
                    found[key] = candidate  # "ISO/IEC 27001:2022" says more than "ISO 27001"
    options = tuple(found.values())
    return Finding(options[0]) if len(options) == 1 else Finding(options=options[:MAX_OPTIONS])


def _certificate(pages: list[_Page], words: Words, dates: _Dates, us: str) -> Reading:
    companies = _companies(pages, words)
    issuers = _after_label(pages, words.issuer_labels, words)
    if not issuers:
        issuers = [c for c in companies if words.issuer_verbs.match(c.page.folded[c.end :])]
    if not issuers:
        issuers = _after_label(pages, words.issuer_marks, words)
    issuer = _settle(c.candidate() for c in issuers)
    named = {c.key for c in issuers}
    others = [c for c in companies if c.key not in named]
    holders = [c for c in _after_label(pages, words.holder_labels, words) if c.key not in named]
    if not holders:
        holders = [
            c
            for c in others
            if words.holder_leads.search(c.page.folded[max(0, c.start - 160) : c.start].rstrip())
        ]
    # A longer name than ours may be a sister company: "Nube Clara Tech" is not "Nube Clara".
    ours = any(same_company(c.key, us) and len(c.key) <= len(us) for c in holders)
    starts, expires = _term(pages, words, dates, "certificate")
    return Reading(
        "certificate",
        {
            "title": _standard(pages, words),
            "party": _settle(c.candidate() for c in _once(holders)),
            "issuer": issuer,
            "scope": _scope(pages, words.scopes["certificate"], "certificate"),
            "starts_on": starts,
            "expires_on": expires,
        },
        ours=ours,
    )


def _once(companies: Iterable[_Company]) -> list[_Company]:
    """Each company the first time it is named."""
    return list({c.key: c for c in reversed(list(companies))}.values())[::-1]


def _supplier(pages: Sequence[_Page], words: Words, us: str) -> Finding:
    companies = _companies(pages[:2], words)
    labelled = [c for c in _after_label(pages[:2], words.supplier_labels, words)]
    # With our exact name in the document, one that only starts like it is another company.
    exact = any(c.key == us for c in companies)

    def is_us(c: _Company) -> bool:
        return c.key == us if exact else same_company(c.key, us)

    labelled = [c for c in labelled if not is_us(c)]
    if labelled:
        return _settle(c.candidate() for c in _once(labelled))
    others = [c for c in _once(companies) if not is_us(c)]
    if len(others) > 1:
        with_role = []
        for c in others:
            nearest = [o.start for o in companies if o.page is c.page and o.start > c.end]
            following = c.page.folded[c.end : nearest[0] if nearest else None]
            role = words.supplier_roles.match(following)
            if role and not words.other_roles.search(role[0]):
                with_role.append(c)
        others = with_role if len(with_role) == 1 else others
    return _settle(c.candidate() for c in others)


def _term(
    pages: Sequence[_Page], words: Words, dates: _Dates, kind: str
) -> tuple[Finding, Finding]:
    """When it starts and ends: the labels and any period written as such, which may be the period
    of something else, so a person settles it when they differ. A duration only without them."""
    first, last = _period(pages, dates)
    tiers = words.starts[kind]
    # The day it was signed says nothing against a period: only the labels that name a start do.
    tiers = tiers[:1] if first else tiers
    labelled = _labelled_date(
        pages, dates, tiers, words.not_starts[kind], words.not_after["starts"]
    )
    starts = _settle([*labelled, *first])
    until = _labelled_date(
        pages, dates, words.expires[kind], words.not_expires, words.not_after["expires"]
    )
    opening = {c.value for c in first}  # "Validity: 1 March 2025 to 28 February 2028"
    ends = _settle([*(c for c in until if c.value not in opening), *last])
    if ends == Finding():
        ends = _duration(pages, words.durations[kind], words, starts, open_ended=kind == "contract")
    return starts, ends


def _of_something_else(before: str, period: str, words: Words) -> bool:
    """Whether the period is that of a warranty, a notice... and not the contract's."""
    _, colon, said = period.rpartition(":")
    if colon and words.contract_names.search(said):  # "Duración y prórroga: el contrato ..."
        before, period = "", said
    text = words.contract_names.sub(" ", before.rpartition(":")[2] + period)
    return bool(words.not_durations.search(text))


def _duration(
    pages: Sequence[_Page], durations: _Labels, words: Words, starts: Finding, *, open_ended: bool
) -> Finding:
    """The end date of "three years from the effective date", shown as a calculation."""
    if starts.value is None:
        return Finding()
    if open_ended and any(words.indefinite.search(p.folded) for p in pages):
        return Finding()
    begin = date.fromisoformat(starts.value.value)
    found = []
    for page in pages:
        for pattern in durations:
            for m in pattern.finditer(page.folded):
                sentence = re.split(r"[.;\n]", page.folded[max(0, m.start() - 200) : m.start()])[-1]
                if _of_something_else(sentence, m[0], words):
                    continue
                said = m["p"] or m["n"]
                count = int(said) if said.isdigit() else words.numbers[said]
                months = count * (12 if m["y"] else 1)
                if not months:
                    continue
                end = add_months(begin, months) - timedelta(days=1)
                quote = page.quote(m.start(), m.end())
                found.append(Candidate(end.isoformat(), page.number, quote, "calculated"))
    return _settle(found)


def _terms(pages: Sequence[_Page], words: Words) -> tuple[Term, ...]:
    """The clauses it has. One that the contract denies anywhere is left for the person."""
    out = []
    for term, patterns in words.terms.items():
        found = [(p, m) for pattern in patterns for p in pages for m in pattern.finditer(p.folded)]
        if not found or any(_denied(p, m, words) for p, m in found):
            continue
        page, m = found[0]
        out.append(Term(term, page.number, page.quote(m.start(), m.end())))
    return tuple(out)


def _denied(page: _Page, m: re.Match[str], words: Words) -> bool:
    before = page.folded[max(0, m.start() - 160) : m.start()].rsplit("\n", 1)[-1]
    return bool(words.terms_not.search(before) or words.terms_not_after.match(page.folded, m.end()))


def _contract(pages: list[_Page], words: Words, dates: _Dates, us: str) -> Reading:
    starts, expires = _term(pages, words, dates, "contract")
    scope = _scope(pages, words.scopes["contract"], "contract")
    return Reading(
        "contract",
        {
            "title": _title(pages, words.kinds["contract"].heading, words),
            "party": _supplier(pages, words, us),
            "scope": scope if scope.value else _what_it_does(pages, words),
            "starts_on": starts,
            "expires_on": expires,
        },
        _terms(pages, words),
    )


_VERSION = r"v?\.?\s*(\d{1,3}(?:\.\d{1,3}){0,3})(?![\w/-]|\.\d)"


def _version(pages: Sequence[_Page], words: Words, dates: _Dates) -> Finding:
    page = pages[0]
    number = re.compile(rf"\s*[:.]?\s*{_VERSION}")
    labelled = []
    heading = len(page.folded)  # where a table of changes may start: "Versión  Fecha  Cambios"
    for pattern in words.versions:
        for m in pattern.finditer(page.folded):
            value = number.match(page.folded, m.end())
            if value is None or "\n" in value[0]:
                heading = min(heading, m.end())
            elif not _other_number(page, m.start(), value, words, dates):
                quote = page.quote(m.start(), value.end())
                labelled.append(Candidate(value[1], page.number, quote))
    rows = []
    for start, line, folded in _first_lines(page, 200):
        row = re.match(rf"{_VERSION}\s", folded)
        if row is None or ("." not in row[1] and words.no_version.match(folded, row.end(1))):
            continue
        on = dates.between(page, start, start + len(line))
        if on and on[0].start > start:
            key = tuple(int(n) for n in row[1].split("."))
            version = Candidate(row[1], page.number, page.quote(start, start + 1))
            rows.append((start, key, version))
    if len(rows) < 2:  # alone and under no heading, it may be the number of a section
        rows = [row for row in rows if row[0] > heading]
    if labelled or rows:  # of a table of changes, only the last version may be the current one
        return _settle([*labelled, *([max(rows, key=lambda r: r[1])[2]] if rows else [])])
    alone = re.search(rf"^v\.?\s?{_VERSION[4:]}", page.folded, re.M)
    if alone:
        return Finding(Candidate(alone[1], page.number, page.quote(alone.start(), alone.end())))
    return Finding()


def _other_number(
    page: _Page, start: int, value: re.Match[str], words: Words, dates: _Dates
) -> bool:
    """Whether the number after "revisión" is part of a date or a period."""
    line = page.folded[page.folded.rfind("\n", 0, start) + 1 : start]
    at = value.start(1)
    # "Versión 2.0 Enero 2026" is a version and its month; "Revisión: 15 de mayo" is a day.
    plain = "." not in value[1] and not page.folded.startswith(("version", "edicion"), start)
    return bool(
        words.not_versions.search(line)
        or (plain and words.no_version.match(page.folded, value.end()))
        or any(d.start <= at < d.end for d in dates.between(page, start, at + 1))
    )


def _policy(pages: list[_Page], words: Words, dates: _Dates) -> Reading:
    approvers: list[Candidate] = []
    approved: list[Candidate] = []
    other = words.not_after["approved"]
    for pattern in words.approvers:
        for page in pages:
            for m in pattern.finditer(page.folded):
                span = _value_after(page, m.end(), loose=True)
                if span is None:
                    continue
                begin = words.dates.match(page.folded, span[0], span[1])  # "Approved: 2 May, CEO"
                at = begin.end() if begin else span[0]
                stop = words.approver_ends.search(page.folded, at, span[1])
                end = stop.start() if stop else span[1]
                value = " ".join(page.text[at:end].split()).strip(" .,:-")
                if not 2 < len(value) <= 200 or words.dates.match(fold(value)):
                    continue
                approvers.append(Candidate(value, page.number, page.quote(m.start(), end)))
                near = dates.after(page, span[0] if begin else end, other, 90)
                if near:
                    approved += _from_date(page, near, near.start)
        if approvers:
            break
    labelled = _labelled_date(
        pages, dates, tuple((p,) for p in words.approved), words.not_approved, other
    )
    # The newest first, so that the one in force is among the options of a long history.
    history = sorted(labelled or approved, key=lambda c: c.value, reverse=True)
    return Reading(
        "policy",
        {
            "title": _title(pages, words.kinds["policy"].heading, words),
            "version": _version(pages, words, dates),
            "approver": _settle(approvers),
            "approved_on": _settle(history),
        },
    )


def read(
    pages: Sequence[str],
    words: Words,
    *,
    us: str = "",
    numbered: bool = True,
    kind: Kind | None = None,
) -> Reading:
    """What the document says. `us` is the organization's own name, which is never the supplier.
    `kind` is what a person says the document is, when the rules could not tell."""
    text = _pages(pages, numbered)
    if not any(p.text for p in text):
        return Reading(None)
    kind = kind or _kind(text, words)
    if kind is None:
        return Reading(None)
    sample = " ".join(p.folded for p in text[:3])
    # Spanish always writes the day first. English does not always, so a document in both is
    # Spanish only when most of it is; otherwise its other dates tell, or a person does.
    spanish = len(re.findall(r"\b(de|la|el|que|los|del|por)\b", sample)) > 2 * len(
        re.findall(r"\b(the|of|and|to|in|by|for|is|this)\b", sample)
    )
    dates = _Dates(text, words, spanish)
    own = company_key(us)
    if kind == "certificate":
        return _certificate(text, words, dates, own)
    if kind == "contract":
        return _contract(text, words, dates, own)
    return _policy(text, words, dates)
