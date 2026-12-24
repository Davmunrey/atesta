"""The order of a pack's requirements (requirement-register spec, issue 624).

A pack declares its official group headings in the source's own order. Requirements follow it, and
the numbers in a code count as numbers: 2 comes before 10. Nothing here names a framework.
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence

_DIGITS = re.compile(r"(\d+)")

_Key = tuple[int, tuple[str | int, ...]]


def _natural(segment: str) -> tuple[str | int, ...]:
    # The split always starts with text (maybe empty), so text meets text and number meets number.
    return tuple(int(p) if i % 2 else p for i, p in enumerate(_DIGITS.split(segment)))


def _prefixes(code: str) -> list[str]:
    parts = code.split(".")
    return [".".join(parts[:size]) for size in range(1, len(parts) + 1)]


def in_official_order(codes: Iterable[str], headings: Sequence[str]) -> list[str]:
    """`headings` are code prefixes, and the codes sort level by level, like a table of contents.

    Siblings that all lead to a heading follow the headings. Under a heading, siblings of which
    only some have one of their own sort by code: 6.1, with a heading, stays before 6.2. A code
    under no heading goes last."""
    codes = list(codes)
    rank: dict[str, int] = {}  # a prefix stands where the first heading at or below it does
    for index, heading in enumerate(headings):
        for prefix in _prefixes(heading):
            rank.setdefault(prefix, index)
    named = set(headings)
    siblings: dict[str, set[str]] = defaultdict(set)
    for code in codes:
        parent = ""
        for prefix in _prefixes(code):
            siblings[parent].add(prefix)
            parent = prefix
    by_heading = {parent: all(c in rank for c in under) for parent, under in siblings.items()}

    def place(code: str) -> tuple[_Key, ...]:
        key: list[_Key] = []
        parent, covered = "", False
        for prefix in _prefixes(code):
            follows = by_heading[parent] or not covered
            position = rank.get(prefix, len(headings)) if follows else 0
            key.append((position, _natural(prefix.rpartition(".")[2])))
            parent, covered = prefix, covered or prefix in named
        return tuple(key)

    return sorted(codes, key=place)
