"""The text of a written policy (written-policies spec). Pure, no I/O.

A gap is something only the customer knows, written `[[like this]]` in a template. A text with
gaps is a draft: it can be saved, never approved.
"""

import hashlib
import re

MAX_LENGTH = 60_000
_GAP = re.compile(r"\[\[([^\[\]\n]*)\]\]")


def normalize(text: str) -> str:
    """One form per text, so equal texts have equal digests: LF line ends, no trailing spaces,
    one final newline. An empty text stays empty."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    body = "\n".join(lines).strip("\n")
    return f"{body}\n" if body else ""


def gaps(text: str) -> list[str]:
    """The distinct gaps left to fill, in the order they appear."""
    return list(dict.fromkeys(match.strip() for match in _GAP.findall(text)))


def digest(text: str) -> str:
    """SHA-256 of the UTF-8 bytes, which are the bytes a person downloads."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
