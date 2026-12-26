"""Evidence uploaded by hand from services Grulla does not connect to (manual-evidence-guides spec).

A guide is data: what to export or capture, the control it supports and how often to renew it,
written from the vendor's own documentation. It is not a connector: nothing here reads a service,
and nothing here decides whether a control passes (ADR-005).
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from atesta_core.connectors.definition import CATEGORIES

_KEY = re.compile(r"[a-z][a-z0-9]{1,31}")
_ID = re.compile(r"[a-z][a-z0-9_]{0,39}")
_CONTROL = re.compile(r"ctl\.[a-z][a-z0-9_]{0,59}")
_SERVICE = {"key", "name", "category", "read_on", "documents"}
_DOCUMENT = {"id", "title", "control", "every_months", "documentation", "steps"}
MAX_MONTHS = 12


class GuideError(ValueError):
    """The guide is not one Grulla shows."""


@dataclass(frozen=True, slots=True)
class Document:
    """One thing to export or capture."""

    id: str
    title: str
    control: str
    every_months: int
    documentation: str  # the vendor's own page the steps come from
    steps: tuple[str, ...]
    needs: str | None  # the plan or the role it takes, when the vendor asks for one


@dataclass(frozen=True, slots=True)
class Service:
    key: str
    name: str
    category: str
    read_on: date  # when its documentation was read
    documents: tuple[Document, ...]

    def document(self, document_id: str) -> Document | None:
        return next((d for d in self.documents if d.id == document_id), None)


def _exactly(row: Any, required: set[str], optional: set[str], where: str) -> Mapping[str, Any]:
    if not isinstance(row, Mapping) or not required <= set(row) <= required | optional:
        raise GuideError(f"{where}: fields must be {sorted(required)}, and may be {optional}")
    return row


def _text(value: Any, where: str, limit: int = 400) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise GuideError(f"{where}: a text of 1 to {limit} characters")
    return value


def _matching(value: Any, pattern: re.Pattern[str], where: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise GuideError(f"{where}: {value!r} is not valid")
    return value


def _document(row: Any, where: str) -> Document:
    row = _exactly(row, _DOCUMENT, {"needs"}, where)
    page = _text(row["documentation"], f"{where}.documentation")
    address = urlsplit(page)
    if address.scheme != "https" or not address.hostname or address.username:
        raise GuideError(f"{where}.documentation: an https address")
    months = row["every_months"]
    if type(months) is not int or not 1 <= months <= MAX_MONTHS:
        raise GuideError(f"{where}.every_months: 1 to {MAX_MONTHS}")
    steps = row["steps"]
    if not isinstance(steps, list) or not steps:
        raise GuideError(f"{where}.steps: at least one")
    return Document(
        id=_matching(row["id"], _ID, f"{where}.id"),
        title=_text(row["title"], f"{where}.title", 100),
        control=_matching(row["control"], _CONTROL, f"{where}.control"),
        every_months=months,
        documentation=page,
        steps=tuple(_text(step, f"{where}.steps") for step in steps),
        needs=_text(row["needs"], f"{where}.needs") if "needs" in row else None,
    )


def load_service(row: Any, where: str) -> Service:
    row = _exactly(row, _SERVICE, set(), where)
    if row["category"] not in CATEGORIES:
        raise GuideError(f"{where}.category: {row['category']!r} is not one of {CATEGORIES}")
    if type(row["read_on"]) is not date:
        raise GuideError(f"{where}.read_on: a date")
    rows = row["documents"]
    if not isinstance(rows, list) or not rows:
        raise GuideError(f"{where}.documents: at least one")
    documents = tuple(_document(d, f"{where}.documents[{n}]") for n, d in enumerate(rows))
    if len({d.id for d in documents}) != len(documents):
        raise GuideError(f"{where}.documents: an id is repeated")
    return Service(
        key=_matching(row["key"], _KEY, f"{where}.key"),
        name=_text(row["name"], f"{where}.name", 60),
        category=row["category"],
        read_on=row["read_on"],
        documents=documents,
    )


def index_services(files: Iterable[tuple[str, Any]]) -> dict[str, Service]:
    """By key; each file is named after its own."""
    found: dict[str, Service] = {}
    for name, row in files:
        service = load_service(row, name)
        if service.key != name:
            raise GuideError(f"{name}: its key is {service.key!r}")
        found[service.key] = service
    return found
