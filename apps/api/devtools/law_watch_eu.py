"""Acts that amend, repeal or correct a watched EU act (law-watch spec, #873).

The EU Publications Office answers one query for every act: which published acts amend or repeal
it, and which corrigenda correct it. Corrigenda count only when they correct the Spanish or the
English text, the two the packs quote. Its data names the act and its dates, never the provisions:
a person reads them in the Official Journal and writes them in the draft.

There is no date window. Whatever the file does not have as a change or as settled is new, so an
act that the Office adds late is still found. What the file does have must be in the answer: when
it is missing, the answer is incomplete and the check fails instead of saying that nothing changed.

Query endpoint: https://publications.europa.eu/webapi/rdf/sparql
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from atesta_api.modules.compliance.law_catalog import LawWatch, WatchedAct

ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"
_LANGUAGE = "http://publications.europa.eu/resource/authority/language/"
_RELATIONS = {
    "resource_legal_amends_resource_legal": "amends",
    "resource_legal_repeals_resource_legal": "repeals",
    "resource_legal_implicitly_repeals_resource_legal": "repeals",
    "resource_legal_corrects_resource_legal": "corrects",
}
_QUERY = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?act ?relation ?by ?published ?dated ?force ?language ?title WHERE {
  VALUES ?act { %(acts)s }
  ?watched cdm:resource_legal_id_celex ?act .
  OPTIONAL {
    VALUES ?relation { %(relations)s }
    ?work ?relation ?watched ; cdm:resource_legal_id_celex ?by .
    OPTIONAL { ?work cdm:official-journal-act_date_publication ?published }
    OPTIONAL { ?work cdm:work_date_document ?dated }
    OPTIONAL { ?work cdm:resource_legal_date_entry-into-force ?force }
    OPTIONAL {
      VALUES ?language { <%(language)sENG> <%(language)sSPA> }
      ?text cdm:expression_belongs_to_work ?work ; cdm:expression_uses_language ?language .
      OPTIONAL { ?text cdm:expression_title ?title }
    }
  }
}"""

type Ask = Callable[[str], bytes]


class IncompleteAnswerError(Exception):
    """The Publications Office answered something that cannot be the whole list."""


@dataclass
class _Found:
    relation: str
    titles: dict[str, str] = field(default_factory=dict)  # "ENG" or "SPA": its official title
    published: set[date] = field(default_factory=set)
    dated: set[date] = field(default_factory=set)
    force: set[date] = field(default_factory=set)


def query(acts: Iterable[str]) -> str:
    listed = " ".join(f'"{a}"^^<http://www.w3.org/2001/XMLSchema#string>' for a in acts)
    relations = " ".join(f"cdm:{r}" for r in _RELATIONS)
    return _QUERY % {"acts": listed, "relations": relations, "language": _LANGUAGE}


def ask(text: str) -> bytes:
    response = httpx.get(
        ENDPOINT,
        params={"query": text, "format": "application/sparql-results+json"},
        timeout=90,
    )
    response.raise_for_status()
    return response.content


def _rows(answer: bytes) -> list[dict[str, str]]:
    try:
        bindings = json.loads(answer)["results"]["bindings"]
        return [{name: cell["value"] for name, cell in row.items()} for row in bindings]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise IncompleteAnswerError("not a list of results") from error


def _found(rows: list[dict[str, str]]) -> dict[str, dict[str, _Found]]:
    """By watched act, then by the act that touches it."""
    acts: dict[str, dict[str, _Found]] = {}
    for row in rows:
        try:
            touching = acts.setdefault(row["act"], {})
            if "by" not in row:
                continue  # known to the Office, and nothing touches it
            relation = _RELATIONS[row["relation"].rpartition("#")[2]]
            entry = touching.setdefault(row["by"], _Found(relation))
            for name in ("published", "dated", "force"):
                if name in row:
                    getattr(entry, name).add(date.fromisoformat(row[name][:10]))
        except (KeyError, ValueError) as error:
            raise IncompleteAnswerError(f"unexpected row: {sorted(row)}") from error
        if "language" in row:
            code = row["language"].removeprefix(_LANGUAGE)
            entry.titles[code] = " ".join(row.get("title", "").split()) or entry.titles.get(
                code, ""
            )
    return acts


def _draft(act: WatchedAct, by: str, entry: _Found, today: date) -> dict[str, Any]:
    draft: dict[str, Any] = {
        "act": act.id,
        "amended_by": by,
        "title": entry.titles.get("ENG") or entry.titles.get("SPA", ""),
        "published_on": min(entry.published or entry.dated, default=None),
        "in_force_on": min(entry.force, default=None),
        "provisions": [],  # the reviewer reads them in the Journal
        "requirements": None,
        "recorded_on": today,
    }
    if "ENG" not in entry.titles and "SPA" in entry.titles:
        draft["title_language"] = "es"
    return draft


def drafts(
    watch: LawWatch, acts: list[WatchedAct], ask: Ask, *, today: date
) -> list[dict[str, Any]]:
    """What touches a watched act and the file does not have, oldest first."""
    answer = _found(_rows(ask(query(a.id for a in acts))))
    new = []
    for act in acts:
        if act.id not in answer:
            raise IncompleteAnswerError(f"{act.id}: not in the answer")
        touching = answer[act.id]
        known = {c.amended_by for c in watch.changes if c.act == act.id} | set(act.settled)
        if missing := known - touching.keys():
            raise IncompleteAnswerError(f"{act.id}: the answer lacks {sorted(missing)}")
        new += [
            _draft(act, by, entry, today)
            for by, entry in touching.items()
            if by not in known and (entry.relation != "corrects" or entry.titles)
        ]
    return sorted(new, key=lambda d: (d["published_on"] or today, d["act"], d["amended_by"]))
