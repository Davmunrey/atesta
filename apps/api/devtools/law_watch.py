"""Amendments published since each watched act was last checked (law-watch spec).

    uv run python -m apps.api.devtools.law_watch

Asks the BOE open data API for the blocks of every Spanish act in catalog/law_watch.yaml with a
version published after its `checked_through`, or up to LATE before it, because the BOE
consolidates a text days or weeks after publishing the amendment. Prints a draft record for each
amending act, or for the provisions a recorded one lacks. Exit code: 0 when there is nothing new,
1 when there are drafts, 2 when an answer could not be read, so a failure is never taken for
"nothing changed". A person checks each draft against the official source, fills in the title,
narrows the requirements and only then adds it to the file.

EU acts are asked about at the EU Publications Office: `law_watch_eu.py` says how.

API: https://www.boe.es/datosabiertos/documentos/APIconsolidada.pdf
"""

import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import yaml
from atesta_api.modules.compliance.law_catalog import (
    FILE,
    LawChange,
    WatchedAct,
    is_eu,
    read_law_watch,
)

from . import law_watch_eu

API = "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/"
CATALOG = Path(__file__).resolve().parents[3] / "catalog"
LATE = timedelta(days=180)
_REPEALED = re.compile(r"^\W*(derogad|suprimid|sin contenido)", re.IGNORECASE)

type Get = Callable[[str], bytes]
type Pack = tuple[str, list[dict[str, Any]]]  # framework id and its requirements


class UnreadableAnswerError(Exception):
    """The BOE answered something other than the documented structure."""


def fetch(path: str) -> bytes:
    response = httpx.get(API + path, headers={"Accept": "application/xml"}, timeout=30)
    response.raise_for_status()
    return response.content


def _day(value: str | None, where: str) -> date:
    try:
        return date.fromisoformat((value or "")[:8])
    except ValueError as error:
        raise UnreadableAnswerError(f"{where}: no date") from error


def _blocks(answer: bytes, where: str) -> list[ET.Element]:
    try:
        # A local devtool reading an official answer: expat caps entity expansion and
        # ElementTree never fetches external entities.
        root = ET.fromstring(answer)  # noqa: S314 - official answer, no external entities
    except ET.ParseError as error:
        raise UnreadableAnswerError(f"{where}: not XML") from error
    blocks = root.findall("./data//bloque")
    if root.findtext("./status/code") != "200" or not blocks:
        raise UnreadableAnswerError(f"{where}: no blocks")
    return blocks


def _field(element: ET.Element, name: str) -> str:
    """The documentation shows index fields as elements and block fields as attributes."""
    return (element.get(name) or element.findtext(name) or "").strip()


def _name(title: str) -> str:
    """ "Artículo 23. Sistemas…" is cited as "Artículo 23"."""
    return title.split(". ")[0].rstrip(".")


def _citing(block_url: str, packs: Iterable[Pack]) -> dict[str, list[str]]:
    found = {k: [str(r["id"]) for r in rows if r.get("source") == block_url] for k, rows in packs}
    return {k: codes for k, codes in found.items() if codes}


def _date_change(draft: dict[str, Any]) -> None:
    """An act can apply in stages: the change takes the earliest date, and a provision keeps its own
    only when it differs."""
    dates = [p["in_force_on"] for p in draft["provisions"] if p["in_force_on"]]
    draft["in_force_on"] = min(dates, default=None)
    for provision in draft["provisions"]:
        if provision["in_force_on"] in (None, draft["in_force_on"]):
            del provision["in_force_on"]


def unrecorded(draft: dict[str, Any], change: LawChange | None) -> dict[str, Any] | None:
    """The draft, or what a recorded change lacks of it; None when the file has it all."""
    if change is None:
        return draft
    names, blocks = {p.name for p in change.provisions}, {p.block for p in change.provisions}
    left = [p for p in draft["provisions"] if p["name"] not in names and p["block"] not in blocks]
    return {**draft, "title": change.title, "provisions": left} if left else None


def drafts(act: WatchedAct, packs: list[Pack], get: Get, *, today: date) -> list[dict[str, Any]]:
    """One draft per amending act, oldest first."""
    own = [p for p in packs if p[0] in act.frameworks]
    since = act.checked_through - LATE
    found: dict[str, dict[str, Any]] = {}
    for entry in _blocks(get(f"{act.id}/texto/indice"), act.id):
        block, title = _field(entry, "id"), _field(entry, "titulo")
        where = f"{act.id} {block}"
        if _day(_field(entry, "fecha_actualizacion"), where) <= since:
            continue
        versions = _blocks(get(f"{act.id}/texto/bloque/{block}"), where)[0].findall("version")
        if not versions:
            raise UnreadableAnswerError(f"{where}: no versions")
        dated = sorted(
            ((_day(v.get("fecha_publicacion"), where), v) for v in versions), key=lambda d: d[0]
        )
        for position, (published, version) in enumerate(dated):
            amending = version.get("id_norma") or ""
            if not amending:
                raise UnreadableAnswerError(f"{where}: a version names no act")
            if published <= since or amending == act.id:  # its own first text amends nothing
                continue
            draft = found.setdefault(
                amending,
                {
                    "act": act.id,
                    "amended_by": amending,
                    "title": "",
                    "published_on": published,
                    "in_force_on": None,
                    "provisions": [],
                    "requirements": None,
                    "recorded_on": today,
                },
            )
            force = version.get("fecha_vigencia")
            text = " ".join("".join(version.itertext()).split())
            # The heading comes first in a repealed article, so its words are looked for after it.
            body = text.removeprefix(title).strip()
            change = "repealed" if _REPEALED.match(body) else "amended"
            draft["provisions"].append(
                {
                    "name": _name(title),
                    "change": "added" if position == 0 else change,
                    "block": block,
                    "in_force_on": _day(force, where) if force else None,
                }
            )
            for framework, codes in _citing(f"{act.url}#{block}", own).items():
                draft["requirements"] = draft["requirements"] or {}
                listed = draft["requirements"].setdefault(framework, [])
                listed += [c for c in codes if c not in listed]
    for draft in found.values():
        _date_change(draft)
    return sorted(found.values(), key=lambda d: (d["published_on"], d["amended_by"]))


def read_packs(catalog: Path) -> list[Pack]:
    packs = []
    for path in sorted((catalog / "frameworks").glob("*/requirements.yaml")):
        if path.parent.name != "_template":
            rows = yaml.safe_load(path.read_text(encoding="utf-8"))["requirements"]
            packs.append((path.parent.name, rows))
    return packs


def main(get: Get = fetch, ask: law_watch_eu.Ask = law_watch_eu.ask) -> int:
    watch = read_law_watch(CATALOG / FILE)
    packs = read_packs(CATALOG)
    recorded = {(c.act, c.amended_by): c for c in watch.changes}
    new: list[dict[str, Any]] = []
    failed = False
    european = [a for a in watch.acts if is_eu(a.id)]
    if european:
        try:
            found = law_watch_eu.drafts(watch, european, ask, today=date.today())
        except (law_watch_eu.IncompleteAnswerError, httpx.HTTPError) as error:
            print(f"FAILED EU acts: {error}", file=sys.stderr)
            failed = True
        else:
            print(f"EU acts: {len(found)} new", file=sys.stderr)
            new += found
    for act in watch.acts:
        if is_eu(act.id):
            continue
        try:
            found = drafts(act, packs, get, today=date.today())
        except (UnreadableAnswerError, httpx.HTTPError) as error:
            print(f"FAILED {act.id}: {error}", file=sys.stderr)
            failed = True
            continue
        missing = (unrecorded(d, recorded.get((d["act"], d["amended_by"]))) for d in found)
        found = [d for d in missing if d is not None]
        print(f"{act.id}: {len(found)} new since {act.checked_through}", file=sys.stderr)
        new += found
    if new:
        print(yaml.safe_dump(new, allow_unicode=True, sort_keys=False, width=100))
    return 2 if failed else int(bool(new))


if __name__ == "__main__":
    sys.exit(main())
