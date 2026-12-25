"""Text input shared by the recorded routines: whitespace collapsed, required fields non-empty."""

import re
import unicodedata


def collapse(value: str) -> str:
    return " ".join(value.split())


def same_name(name: str) -> str:
    """What two spellings of one name share: no case, accents or extra spaces. Symbols count:
    "App C++" is not "App C#"."""
    plain = unicodedata.normalize("NFKD", name.casefold())
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).split()) or name


def filled(value: str) -> str:
    """Collapse whitespace and refuse what is left empty (422, never a database check error)."""
    cleaned = collapse(value)
    if not cleaned:
        raise ValueError("the text is empty")
    return cleaned


def collapse_lines(value: str) -> str:
    """Spaces collapsed inside each line; the lines, and one blank line between paragraphs, stay."""
    text = "\n".join(collapse(line) for line in value.splitlines()).strip()
    return re.sub(r"\n{3,}", "\n\n", text)


def filled_lines(value: str) -> str:
    """`filled` for a text typed in several lines, such as the steps of a plan."""
    cleaned = collapse_lines(value)
    if not cleaned:
        raise ValueError("the text is empty")
    return cleaned


def sentences(parts: list[str]) -> str:
    """One paragraph. What a person typed may end without a full stop, and the next would run on."""
    return " ".join(p if p.endswith((".", "!", "?", "…", ".»", ".”")) else f"{p}." for p in parts)
