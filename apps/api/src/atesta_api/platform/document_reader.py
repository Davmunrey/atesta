"""The separate process that opens an uploaded document (document-reading spec, "Isolation").

Run by `documents.py` as `python -I -m atesta_api.platform.document_reader`, once per document. The
file is untrusted (rule 5), so this process has no environment, little memory, a few seconds and
nothing to reach: before it reads the first byte it gives up starting programs, opening
connections and opening files outside Python's own folders. It answers with proposals as JSON,
never with the document's text, and never writes an error message that could quote it (rule 2).
"""

import io
import json
import os
import re
import resource
import sys
import tomllib
import unicodedata
import zipfile
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any

MEMORY_BYTES = 320 * 1024 * 1024  # address space: the API's whole task has 512 MiB
CPU_SECONDS = 10
MAX_PAGES = 60
MAX_CHARACTERS = 200_000
MAX_EXPANDED_BYTES = 20 * 1024 * 1024  # the parts of a Word file that are read
MAX_ENTRIES = 5000

PROTECTED, UNREADABLE, NO_TEXT, TOO_HEAVY = "protected", "unreadable", "no_text", "too_heavy"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class RefusedError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- the process -------------------------------------------------------------------------------


def limit() -> None:
    """Before anything else. If memory runs out all the same, this process goes, not the API."""
    if sys.platform != "darwin":  # macOS, in development, has no such limit
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        with open("/proc/self/oom_score_adj", "w") as score:
            score.write("1000")
    except OSError:
        pass  # no such file on macOS


def confine() -> None:
    """Refuse what reading a document never needs. A second fence: the parsers are pure Python,
    so a crafted file has no memory bug to use; this holds if it finds another way."""
    own = tuple(os.path.realpath(p) + os.sep for p in {sys.prefix, sys.base_prefix})
    refused = ("socket.", "subprocess.", "os.", "shutil.", "ctypes.", "urllib.", "pty.")
    allowed = {"os.listdir", "os.scandir"}

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event == "open":
            path, _mode, flags = args
            if isinstance(path, int):
                return
            real = os.path.realpath(os.fsdecode(path))
            if flags & (os.O_WRONLY | os.O_RDWR) or not real.startswith(own):
                raise PermissionError("refused")
        elif event.startswith(refused) and event not in allowed:
            raise PermissionError("refused")

    sys.addaudithook(hook)


# --- text --------------------------------------------------------------------------------------


def _clean(text: str) -> str:
    """Without the invisible characters that hide or reorder text; control ones are spaces."""
    out = []
    for c in text:
        category = unicodedata.category(c) if c != "\n" else ""
        if category in ("Cc", "Cs", "Co"):
            out.append(" ")
        elif category != "Cf":
            out.append(c)
    return "".join(out)


def pdf_pages(data: bytes) -> tuple[list[str], int, bool]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted and not reader.decrypt(""):
        raise RefusedError(PROTECTED)  # it needs a password; one that only limits printing does not
    pages: list[str] = []
    room, cut = MAX_CHARACTERS, False
    for page in reader.pages[:MAX_PAGES]:
        whole = _clean(page.extract_text())
        text = whole[:room]
        cut = len(whole) > room
        pages.append(text)
        room -= len(text)
        if room <= 0:
            break
    return pages, len(reader.pages), cut or len(pages) < len(reader.pages)


def docx_pages(data: bytes) -> tuple[list[str], int, bool]:
    from defusedxml.ElementTree import fromstring

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        wanted = [
            e
            for e in entries
            if re.fullmatch(r"word/(document|header\d{0,2}|footer\d{0,2})\.xml", e.filename)
        ]
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in wanted) > MAX_EXPANDED_BYTES:
            raise RefusedError(TOO_HEAVY)
        if any(e.flag_bits & 0x1 for e in wanted):
            raise RefusedError(PROTECTED)
        wanted.sort(key=lambda e: (e.filename != "word/document.xml", e.filename))
        if not wanted or wanted[0].filename != "word/document.xml":
            raise RefusedError(UNREADABLE)
        lines = [line for e in wanted for line in _lines(fromstring(archive.read(e)))]
    # Word decides the pages when it opens the file: the text is one piece, with no page numbers.
    text = _clean("\n".join(lines))
    return [text[:MAX_CHARACTERS]], 0, len(text) > MAX_CHARACTERS


def _lines(node: Any) -> Iterator[str]:
    """Paragraphs in order; a table row is one line, as a PDF shows it."""
    for child in node:
        if child.tag == f"{_W}p":
            yield _text(child)
            for box in child.iter(f"{_W}txbxContent"):
                yield from _lines(box)
        elif child.tag == f"{_W}tr":
            yield " ".join(" ".join(_lines(cell)) for cell in child.iter(f"{_W}tc"))
        elif child.tag != _FALLBACK:
            yield from _lines(child)


def _text(node: Any) -> str:
    out: list[str] = []

    def walk(element: Any) -> None:
        for child in element:
            if child.tag == f"{_W}t":
                out.append(child.text or "")
            elif child.tag in (f"{_W}tab", f"{_W}br", f"{_W}cr"):
                out.append(" ")
            elif child.tag not in (f"{_W}txbxContent", _FALLBACK):
                walk(child)

    walk(node)
    return "".join(out)


# --- one document --------------------------------------------------------------------------------


def answer(header: dict[str, Any], data: bytes, words: Any) -> dict[str, Any]:
    from atesta_core.documents import read

    word = header["extension"] == "docx"
    if word and data.startswith(_OLE):  # Word wraps a file with a password in this format
        raise RefusedError(PROTECTED)
    pages, total, cut = docx_pages(data) if word else pdf_pages(data)
    if sum(len(p.split()) for p in pages) < 5:
        raise RefusedError(NO_TEXT)
    reading = read(pages, words, us=header["us"], numbered=not word, kind=header["kind"])
    read_pages = 0 if word else len(pages)
    return {**asdict(reading), "pages": total, "pages_read": read_pages, "truncated": cut}


def main() -> None:
    limit()
    # Everything the work needs is loaded before the process confines itself.
    import defusedxml.ElementTree  # noqa: F401 - loaded before the audit hook closes the disk
    import pypdf  # noqa: F401 - the same
    from atesta_core.documents import Words

    vocabulary = tomllib.loads(Path(__file__).with_name("document_words.toml").read_text("utf-8"))
    words = Words(vocabulary)
    confine()
    try:
        header = json.loads(sys.stdin.buffer.readline())
        result = answer(header, sys.stdin.buffer.read(), words)
    except RefusedError as refused:
        result = {"refused": refused.reason}
    except (MemoryError, RecursionError):
        result = {"refused": TOO_HEAVY}
    except Exception:  # noqa: BLE001 - a damaged or hostile file can fail anywhere in a parser
        result = {"refused": UNREADABLE}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
