"""The reader of the EU Publications Office (law-watch spec). Synthetic answers, no network."""

import importlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from atesta_api.modules.compliance.law_catalog import (
    LawWatch,
    is_eu,
    official_page,
    read_law_watch,
)
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # apps/api, as test_changes does
tool: Any = importlib.import_module("devtools.law_watch")
eu: Any = importlib.import_module("devtools.law_watch_eu")

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
CDM = "http://publications.europa.eu/ontology/cdm#resource_legal_"
LANGUAGE = "http://publications.europa.eu/resource/authority/language/"
TODAY = date(2099, 6, 1)
ACT = {
    "id": "32098R0001",
    "title": "Synthetic Regulation",
    "url": "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32098R0001",
    "frameworks": ["fw"],
    "checked_through": "2099-01-31",
    "settled": ["32098R0001R(01)"],
}
CHANGE = {
    "act": "32098R0001",
    "amended_by": "32099R0002",
    "title": "Regulation that amends",
    "published_on": "2099-02-10",
    "provisions": [{"name": "Article 13(4)", "change": "amended", "block": "art_13"}],
    "requirements": {"fw": ["r1"]},
    "recorded_on": "2099-02-12",
}


def watch(*changes: dict[str, object], **act: object) -> LawWatch:
    return LawWatch.model_validate({"acts": [{**ACT, **act}], "changes": list(changes)})


def row(by: str | None = None, relation: str = "amends", **cells: str) -> dict[str, str]:
    if by is None:
        return {"act": "32098R0001"}
    found = {"act": "32098R0001", "by": by, "relation": f"{CDM}{relation}_resource_legal", **cells}
    if "language" in found:
        found["language"] = LANGUAGE + found["language"]
    return found


def answer(*rows: dict[str, str]) -> bytes:
    bindings = [{k: {"value": v} for k, v in r.items()} for r in rows]
    return json.dumps({"results": {"bindings": bindings}}).encode()


SETTLED = row("32098R0001R(01)", "corrects", language="SPA", title="Corrección de errores")
AMENDS = {"published": "2099-02-10", "dated": "2099-01-20", "force": "2099-03-02"}


def run(found: LawWatch, *rows: dict[str, str]) -> list[dict[str, Any]]:
    return list(eu.drafts(found, found.acts, lambda _: answer(*rows), today=TODAY))


def test_an_amending_act_gives_one_draft_with_its_dates_and_english_title() -> None:
    (draft,) = run(
        watch(),
        SETTLED,
        row("32099R0002", language="SPA", title="Reglamento que modifica", **AMENDS),
        row("32099R0002", language="ENG", title="Regulation  that\namends", **AMENDS),
        row("32099R0002", language="ENG", title="Regulation that amends", published="2099-02-10",
            dated="2099-01-20", force="2101-03-02"),
    )  # fmt: skip
    assert draft["amended_by"] == "32099R0002"
    assert draft["title"] == "Regulation that amends"
    assert draft["published_on"] == date(2099, 2, 10)  # the Journal's date, not the signature's
    assert draft["in_force_on"] == date(2099, 3, 2)
    assert draft["requirements"] is None  # unknown until a person reads it
    assert "title_language" not in draft


def test_a_draft_needs_its_provisions_before_it_enters_the_file() -> None:
    (draft,) = run(watch(), SETTLED, row("32099R0002", language="ENG", title="It", **AMENDS))
    draft = yaml.safe_load(yaml.safe_dump(draft))
    with pytest.raises(ValidationError, match="provisions"):
        watch(draft)
    draft["provisions"] = CHANGE["provisions"]
    assert watch(draft).changes


def test_a_corrigendum_counts_only_when_it_corrects_spanish_or_english() -> None:
    found = run(
        watch(),
        SETTLED,
        row("32098R0001R(02)", "corrects", dated="2099-02-01"),  # another language
        row("32098R0001R(03)", "corrects", dated="2099-02-02", language="SPA", title="Corrección"),
    )
    assert [(d["amended_by"], d["title"], d["title_language"]) for d in found] == [
        ("32098R0001R(03)", "Corrección", "es")
    ]


@pytest.mark.parametrize("relation", ["repeals", "implicitly_repeals"])
def test_a_repeal_is_a_draft_even_without_a_title(relation: str) -> None:
    (draft,) = run(watch(), SETTLED, row("32099R0009", relation))
    assert (draft["amended_by"], draft["title"], draft["published_on"]) == ("32099R0009", "", None)


def test_what_the_file_has_is_not_reported_again() -> None:
    assert run(watch(CHANGE), SETTLED, row("32099R0002", **AMENDS)) == []


@pytest.mark.parametrize(
    "broken",
    [
        b"<html>Maintenance",
        b"[]",
        answer(),  # the act itself is missing
        answer(row()),  # the settled corrigendum is missing
        answer(SETTLED),  # the recorded change is missing
        answer(SETTLED, row("32099R0002", published="soon")),
        answer(SETTLED, row("32099R0002", "invents")),
    ],
)
def test_an_incomplete_answer_is_an_error_not_silence(broken: bytes) -> None:
    found = watch(CHANGE)
    with pytest.raises(eu.IncompleteAnswerError):
        eu.drafts(found, found.acts, lambda _: broken, today=TODAY)


def test_the_check_asks_each_source_and_reports_a_failure_of_either(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(tool, "CATALOG", tmp_path)
    monkeypatch.setattr(tool, "read_packs", lambda _: [])
    (tmp_path / "law_watch.yaml").write_text(yaml.safe_dump({"acts": [ACT], "changes": []}))

    def boe(path: str) -> bytes:
        raise AssertionError(f"the BOE has no EU act: {path}")

    assert tool.main(boe, lambda _: answer(SETTLED)) == 0
    new = row("32099R0002", language="ENG", title="Regulation that amends", **AMENDS)
    assert tool.main(boe, lambda _: answer(SETTLED, new)) == 1
    assert "32099R0002" in capsys.readouterr().out
    assert tool.main(boe, lambda _: b"") == 2


def test_the_query_names_every_act_and_both_languages() -> None:
    text = eu.query(["32098R0001", "32098R0002"])
    assert '"32098R0001"^^' in text and '"32098R0002"^^' in text
    assert f"<{LANGUAGE}ENG>" in text and f"<{LANGUAGE}SPA>" in text


def test_a_change_cannot_be_settled_too() -> None:
    corrects = {**CHANGE, "amended_by": "32098R0001R(01)"}
    with pytest.raises(ValidationError, match="settled"):
        watch(corrects)


def test_an_act_links_to_its_official_source_in_its_language() -> None:
    assert official_page("BOE-A-2022-7191").endswith("act.php?id=BOE-A-2022-7191")
    assert official_page("32098R0001R(01)").endswith("CELEX:32098R0001R%2801%29")
    assert watch(CHANGE).changes[0].language == "en"
    assert watch({**CHANGE, "title_language": "es"}).changes[0].language == "es"


def test_every_eu_act_that_a_pack_quotes_is_watched() -> None:
    """A pack of an EU act that nobody watches would go stale in silence."""
    real = read_law_watch(CATALOG / "law_watch.yaml")
    watched = {(a.id, key) for a in real.acts if is_eu(a.id) for key in a.frameworks}
    quoted = set()
    for key, rows in tool.read_packs(CATALOG):
        for requirement in rows:
            _, found, celex = str(requirement.get("source", "")).partition("uri=CELEX:")
            if found:
                # A consolidated text, 02016R0679-20160504, is that of act 32016R0679.
                quoted.add(("3" + celex.partition("#")[0].partition("-")[0][1:], key))
    assert quoted <= watched
