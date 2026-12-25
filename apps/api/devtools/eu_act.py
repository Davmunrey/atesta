"""Read articles from an Official Journal act captured from the EU Publications Office.

Capture (both languages, same CELEX, outside CI; EUR-Lex HTML answers bots with a challenge):

    curl -sSL -H "Accept: application/xhtml+xml" -H "Accept-Language: spa" \\
      -o act-es.xhtml http://publications.europa.eu/resource/celex/32022L2555

Then `uv run python -m apps.api.devtools.eu_act act-es.xhtml 20 21 23` prints the articles as
JSON: number, heading, title and paragraphs, with lettered points kept as "a) text" and each
subpoint in its own paragraph. With `--annex`, it prints the first annex instead: its numbered
headings, and each numbered point ("1.1.1") with its paragraphs; a subsection without numbered
points becomes one point. With `--annexes`, it prints every annex by section, for acts whose
annexes are templates: each table row is one paragraph, its cells named by their column. With
`--consolidated`, it reads the articles of a consolidated act, captured with its own CELEX number
(02024R1689-20260727) and `Accept: application/xhtml+xml`. The only
normalization of the text is whitespace (no-break spaces and runs of spaces become one space);
wording, spelling and punctuation are the Journal's. Pack SOURCES.md files record the capture
hashes.
"""

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

_XHTML = "{http://www.w3.org/1999/xhtml}"
_SPACE = re.compile(r"\s+")


@dataclass
class Article:
    number: str
    heading: str
    title: str
    paragraphs: list[str] = field(default_factory=list)


def _text(element: ET.Element) -> str:
    return _SPACE.sub(" ", "".join(element.itertext()).replace("\xa0", " ")).strip()


_ENDS_ARTICLE = {"oj-ti-section-1", "oj-ti-grseq-1", "oj-doc-ti", "oj-final"}


def _classes(element: ET.Element) -> set[str]:
    return set((element.get("class") or "").split())


def articles(document: bytes) -> list[Article]:
    """Every article in document order. Each point and subpoint is one paragraph, read once."""
    # A local devtool reading an official capture: expat caps entity expansion and
    # ElementTree never fetches external entities.
    root = ET.fromstring(document)  # noqa: S314 - official capture, no external entities
    found: list[Article] = []
    current: Article | None = None

    def walk(parent: ET.Element) -> None:
        nonlocal current
        for element in parent:
            tag = element.tag.removeprefix(_XHTML)
            classes = _classes(element)
            if tag == "p" and "oj-ti-art" in classes:
                text = _text(element)
                current = Article(number=text.split(" ")[-1], heading=text, title="")
                found.append(current)
            elif _ENDS_ARTICLE & classes:
                current = None  # a chapter, the signature or an annex ends the article
            elif current is not None and tag == "p" and "oj-sti-art" in classes:
                current.title = _text(element)
            elif current is not None and tag == "p" and "oj-normal" in classes:
                current.paragraphs.append(_text(element))
            elif current is not None and tag == "table":
                current.paragraphs.extend(_points(element))
            else:
                walk(element)

    walk(root)
    return found


# Marks a consolidated text adds: which act changed what follows, and its editorial arrows.
_EDITORIAL = {"modref", "arrow", "disclaimer", "reference"}
_ARROWS = re.compile(r"►[A-Z]\d*\s*|\s*◄")


def consolidated_articles(document: bytes) -> list[Article]:
    """Every article of a consolidated act (CELEX "0…"), whose markup is not the Journal's. The
    Publications Office publishes it for reference: the acts it merges are the authentic texts."""
    root = ET.fromstring(document)  # noqa: S314 - official capture, no external entities
    found = []
    for element in root.iter():
        own = [c for c in element if "title-article-norm" in _classes(c)]
        if not own:
            continue
        heading = _text_of(_text(own[0]))
        title = next((e for e in element.iter() if "stitle-article-norm" in _classes(e)), None)
        body = [c for c in element if c is not own[0] and "eli-title" not in _classes(c)]
        article = Article(
            heading.split(" ", 1)[-1], heading, "" if title is None else _text_of(_text(title))
        )
        article.paragraphs = [p for c in body if c is not title for p in _consolidated(c)]
        found.append(article)
    return found


def _consolidated(element: ET.Element) -> list[str]:
    """Paragraphs of one block: a numbered paragraph opens with its number, a point with its
    letter, and each nested point is its own paragraph, as `articles` gives them."""
    if _EDITORIAL & _classes(element):
        return []
    children = list(element)
    marks = {"no-parag", "grid-list-column-1"}
    if children and marks & _classes(children[0]):
        first, *rest = [p for c in children[1:] for p in _consolidated(c)] or [""]
        return [f"{_text_of(_text(children[0]))} {first}".strip(), *rest]
    blocks = {"p", "div"}
    if any(c.tag.removeprefix(_XHTML) in blocks for c in children):
        out = [_text_of(element.text)]
        for child in children:
            out += [*_consolidated(child), _text_of(child.tail)]
        return [p for p in out if p]
    return [text] if (text := _text_of(_text(element))) else []


def _text_of(value: str | None) -> str:
    return _SPACE.sub(" ", _ARROWS.sub("", value or "").replace("\xa0", " ")).strip()


@dataclass
class AnnexPoint:
    number: str
    section: str
    paragraphs: list[str] = field(default_factory=list)


_POINT = re.compile(r"^(\d+(?:\.\d+)+)\.$")
_HEADING = re.compile(r"^(\d+(?:\.\d+)?)\.\s")
_LABEL = re.compile(r"^(?:\(?[a-z]{1,4}\)|\(?[ivx]+\)|—|–)$")


def _cells(row: ET.Element) -> list[ET.Element]:
    return [c for c in row if c.tag.removeprefix(_XHTML) == "td"]


def _rows(table: ET.Element) -> list[ET.Element]:
    """Rows of this table only, not of tables nested in its cells."""
    rows = [r for r in table if r.tag.removeprefix(_XHTML) == "tr"]
    bodies = [b for b in table if b.tag.removeprefix(_XHTML) == "tbody"]
    return rows + [r for b in bodies for r in b if r.tag.removeprefix(_XHTML) == "tr"]


def _lettered(table: ET.Element) -> list[str]:
    """A lettered (or dashed) list laid out as a table: "a) text", nested lists indented."""
    out: list[str] = []
    for row in _rows(table):
        cells = _cells(row)
        if len(cells) >= 2 and _LABEL.match(_text(cells[-2])):
            body = "\n".join(_flow(cells[-1]))
            out.append(f"{_text(cells[-2])} {body}".replace("\n", "\n  "))
        elif _text(row):
            out.append(_text(row))
    return out


def _flow(
    elements: ET.Element | list[ET.Element],
    lead: str = "",
    expand: Callable[[ET.Element], list[str]] = _lettered,
) -> list[str]:
    """Paragraphs in document order: loose text (including .text and .tail strings) and
    paragraphs, with each table expanded by `expand`."""
    out: list[str] = []
    buffer = [lead]

    def flush() -> None:
        text = _SPACE.sub(" ", "".join(buffer).replace("\xa0", " ")).strip()
        if text:
            out.append(text)
        buffer.clear()

    children = list(elements)
    if isinstance(elements, ET.Element):
        buffer.append(elements.text or "")
    for child in children:
        tag = child.tag.removeprefix(_XHTML)
        if tag == "table":
            flush()
            out.extend(expand(child))
        elif tag == "p":
            flush()
            buffer.append("".join(child.itertext()))
            flush()
        else:
            buffer.append("".join(child.itertext()))
        buffer.append(child.tail or "")
    flush()
    return out


_MARK = re.compile(r"^(?:\(?(?:[a-z]{1,5}|\d{1,3})\)|\d{1,3}(?:\.\d{1,3})*\.|[—–☐])$")


def _points(table: ET.Element) -> list[str]:
    """A list laid out as a table, flat: "a) text", then its subpoints as their own paragraphs.
    A table of data (class oj-table) gives one paragraph per row."""
    if "oj-table" in _classes(table):
        return [text for _, text in _data_rows(table)]
    out: list[str] = []
    for row in _rows(table):
        cells = _cells(row)
        if len(cells) >= 2 and _MARK.match(_text(cells[-2])):
            first, *rest = _flow(cells[-1], expand=_points) or [""]
            out += [f"{_text(cells[-2])} {first}".strip(), *rest]
        elif _text(row):
            out += [p for cell in cells for p in _flow(cell, expand=_points)]
    return out


_COVERED = "covered"  # set by _covered: a column filled by the cell to its left


def _covered(cell: ET.Element) -> ET.Element:
    """The same cell in the next column it spans, down as many rows and no further right. It is
    marked, so each row it reaches reads it once."""
    kept = {k: v for k, v in cell.attrib.items() if k != "colspan"}
    copy = ET.Element(cell.tag, {**kept, _COVERED: "1"})
    copy.text = cell.text
    copy.extend(cell)
    return copy


def _data_rows(table: ET.Element) -> list[tuple[bool, str]]:
    """Each row after the header, with whether it is a heading (one cell across the table). The
    first cell opens the paragraph and each other cell follows on its own line, after the name
    of its column. A cell that spans rows is repeated in each; one that spans columns names all of
    them in the header and is read once in a row. An empty cell is left out, unless
    the whole column is empty: then its name is what the reader has to fill in."""
    header: list[str] = []
    out: list[tuple[bool, list[str]]] = []
    covered: set[int] = set()  # columns that some row fills with a cell that spans them
    spans: dict[int, tuple[int, ET.Element]] = {}  # column -> rows left, cell
    for row in _rows(table):
        own = _cells(row)
        if len(own) == 1 and not spans:
            out.append((True, _flow(own[0], expand=_points)))
            continue
        cells: list[ET.Element] = []
        while own or len(cells) in spans:
            column = len(cells)
            left, cell = spans.pop(column, (0, None))
            if cell is None:
                cell = own.pop(0)
                left = int(cell.get("rowspan") or 1)
                wide = int(cell.get("colspan") or 1)
                own[:0] = [_covered(cell)] * (wide - 1)
            if left > 1:
                spans[column] = (left - 1, cell)
            cells.append(cell)
        repeats = {i for i, cell in enumerate(cells) if cell.get(_COVERED)}
        if any("oj-tbl-hdr" in _classes(p) for p in row.iter()):
            names = header or [""] * len(cells)
            texts = [_text(c) for c in cells]
            header = [
                n if n == t else f"{n} {t}".strip() for n, t in zip(names, texts, strict=True)
            ]
            continue
        texts = ["\n".join(_flow(cell, expand=_points)) for cell in cells]
        out.append((False, ["" if i in repeats else t for i, t in enumerate(texts)]))
        covered |= repeats
    filled = covered | {
        i for heading, row in out if not heading for i, value in enumerate(row) if value
    }

    def paragraph(row: list[str]) -> str:
        named = [(i, name, value) for i, (name, value) in enumerate(zip(header, row, strict=True))]
        return "\n".join(
            [
                row[0],
                *(
                    f"{name}: {value}".strip()
                    for i, name, value in named[1:]
                    if value or (name and i not in filled)
                ),
            ]
        )

    return [(heading, "\n".join(row) if heading else paragraph(row)) for heading, row in out]


@dataclass
class Section:
    title: str
    paragraphs: list[str] = field(default_factory=list)


@dataclass
class Annex:
    number: str
    title: str
    sections: list[Section] = field(default_factory=list)


def annexes(document: bytes) -> list[Annex]:
    """Every annex of an act that has several, by section: the text under each heading, or under
    each heading row of its table. Footnotes are left out."""
    root = ET.fromstring(document)  # noqa: S314 - official capture, no external entities
    found: list[Annex] = []

    def walk(annex: Annex, parent: ET.Element) -> None:
        for element in parent:
            tag = element.tag.removeprefix(_XHTML)
            classes = _classes(element)
            if tag == "p" and "oj-doc-ti" in classes:
                annex.title = _text(element)  # "ANEXO I", then its title
            elif tag == "p" and "oj-ti-grseq-1" in classes:
                annex.sections.append(Section(_text(element)))
            elif tag == "table" and "oj-table" in classes:
                for heading, text in _data_rows(element):
                    if heading:
                        annex.sections.append(Section(text))
                    else:
                        section(annex).paragraphs.append(text)
            elif tag == "table":
                section(annex).paragraphs.extend(_points(element))
            elif "oj-enumeration-spacing" in classes:  # "1." and its text, loose or not
                number, *rest = list(element)
                first, *others = _flow(rest, expand=_points)
                section(annex).paragraphs += [f"{_text(number)} {first}", *others]
            elif tag == "p" and "oj-note" not in classes:
                if _text(element):
                    section(annex).paragraphs.append(_text(element))
            else:
                walk(annex, element)

    def section(annex: Annex) -> Section:
        if not annex.sections:
            annex.sections.append(Section(""))
        return annex.sections[-1]

    for element in root.iter():
        match = re.fullmatch(r"anx_([IVX]+)", element.get("id") or "")
        if match:
            found.append(Annex(match.group(1), ""))
            walk(found[-1], element)
    return found


def annex_points(document: bytes) -> tuple[dict[str, str], list[AnnexPoint]]:
    """The first annex: its numbered headings ("1", "1.1") and numbered points in order."""
    root = ET.fromstring(document)  # noqa: S314 - official capture, no external entities
    annex = next(e for e in root.iter() if e.get("id") == "anx_1")
    headings: dict[str, str] = {}
    points: list[AnnexPoint] = []
    loose: list[ET.Element] = []
    section = ""

    def close_loose() -> None:
        if loose and section and "." in section:
            points.append(AnnexPoint(section, section, _flow(loose)))
        loose.clear()

    containers = [
        e
        for e in annex.iter()
        if any(c.tag.removeprefix(_XHTML) == "p" and "oj-ti-grseq-1" in _classes(c) for c in e)
    ]
    for container in containers:  # the level that holds the headings; never inside a point
        for child in container:
            tag = child.tag.removeprefix(_XHTML)
            if tag == "p" and "oj-ti-grseq-1" in _classes(child):
                close_loose()
                match = _HEADING.match(_text(child))
                if match:
                    section = match.group(1)
                    headings[section] = _text(child)
            elif tag == "table" and _rows(child):
                cells = _cells(_rows(child)[0])
                number = _POINT.match(_text(cells[-2])) if len(cells) >= 2 else None
                if number:
                    close_loose()
                    points.append(AnnexPoint(number.group(1), section, _flow(cells[-1])))
                elif section:
                    loose.append(child)
            elif tag == "p" and "oj-normal" in _classes(child) and section:
                loose.append(child)
    close_loose()
    return headings, points


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("numbers", nargs="*", help="article numbers; all when omitted")
    parser.add_argument("--annex", action="store_true", help="read the first annex instead")
    parser.add_argument("--annexes", action="store_true", help="read every annex by section")
    parser.add_argument("--consolidated", action="store_true", help="read a consolidated act")
    args = parser.parse_args()
    raw = args.path.read_bytes()
    if args.annexes:
        json.dump(
            {
                "sha256": hashlib.sha256(raw).hexdigest(),
                "annexes": [asdict(a) for a in annexes(raw)],
            },
            sys.stdout,
            ensure_ascii=False,
            indent=2,
        )
        return
    if args.annex:
        headings, points = annex_points(raw)
        annex = {"headings": headings, "points": [asdict(p) for p in points]}
        json.dump(
            {"sha256": hashlib.sha256(raw).hexdigest(), "annex": annex},
            sys.stdout,
            ensure_ascii=False,
            indent=2,
        )
        return
    wanted = set(args.numbers)
    read = consolidated_articles if args.consolidated else articles
    out = {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "articles": [asdict(a) for a in read(raw) if not wanted or a.number in wanted],
    }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
