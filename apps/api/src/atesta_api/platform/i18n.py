"""User-facing API strings (english-only spec, rule 11).

The words a person reads come from `atesta_api/messages/en.json`, the API's counterpart of the web
message file. Atesta speaks English. `messages/spanish.json` is for what leaves it: what an
employee, an auditor or a client reads can be in Spanish, and so can the spreadsheets Atesta reads.
"""

import json
from functools import cache
from pathlib import Path
from typing import Literal

type Language = Literal["es", "en"]  # of what an employee, an auditor or a client reads

_DIR = Path(__file__).resolve().parent.parent / "messages"


@cache
def _catalog(name: str) -> dict[str, object]:
    loaded: dict[str, object] = json.loads((_DIR / f"{name}.json").read_text(encoding="utf-8"))
    return loaded


def _at(name: str, key: str) -> str:
    node: object = _catalog(name)
    for part in key.split("."):
        if not isinstance(node, dict):
            raise KeyError(key)
        node = node[part]
    if not isinstance(node, str):
        raise KeyError(key)
    return node


def message(key: str) -> str:
    """The message at a dotted key; a missing key is a bug, so it raises."""
    return _at("en", key)


def spanish(key: str) -> str:
    """The Spanish words at a dotted key, as someone outside Atesta writes or reads them."""
    return _at("spanish", key)


def words(language: Language, key: str) -> str:
    """What someone outside Atesta reads, in the language chosen for them."""
    return spanish(key) if language == "es" else message(key)
