"""The watched acts and the BOE reader (law-watch spec). Synthetic answers, no network."""

import importlib
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from atesta_api.modules.compliance.law_catalog import (
    LawWatch,
    WatchedAct,
    check_against_packs,
    read_law_watch,
)
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # apps/api, as test_changes does
tool: Any = importlib.import_module("devtools.law_watch")

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
ACT = {
    "id": "BOE-A-2099-1",
    "title": "Ley sintética",
    "url": "https://www.boe.es/buscar/act.php?id=BOE-A-2099-1",
    "frameworks": ["fw"],
    "checked_through": "2099-01-31",
}
CHANGE = {
    "act": "BOE-A-2099-1",
    "amended_by": "BOE-A-2099-9",
    "title": "Ley que modifica",
    "published_on": "2099-02-10",
    "provisions": [{"name": "Artículo 2", "change": "amended"}],
    "requirements": {"fw": ["r2"]},
    "recorded_on": "2099-02-12",
}


def watch(**change: object) -> LawWatch:
    return LawWatch.model_validate({"acts": [ACT], "changes": [{**CHANGE, **change}]})


def test_the_real_file_names_only_real_frameworks_and_requirements() -> None:
    real = read_law_watch(CATALOG / "law_watch.yaml")
    codes = {key: {str(r["id"]) for r in rows} for key, rows in tool.read_packs(CATALOG)}
    check_against_packs(real, codes)
    assert {a.id for a in real.acts} >= {"BOE-A-2022-7191", "BOE-A-2018-16673"}
    assert len({c.id for c in real.changes}) == len(real.changes)


@pytest.mark.parametrize(
    "change",
    [
        {"act": "BOE-A-2099-2"},
        {"requirements": {"other": ["r2"]}},
        {"requirements": {"fw": []}},
        {"provisions": []},
        {"recorded_on": "2099-02-09"},
        {"title": ""},
        {"amended_by": "Ley 1/2099"},
        {"summary": "Interpretation does not belong here"},
    ],
)
def test_an_incoherent_change_is_refused(change: dict[str, object]) -> None:
    watch()
    with pytest.raises(ValidationError):
        watch(**change)


def test_a_repeated_act_or_change_is_refused() -> None:
    with pytest.raises(ValidationError, match="once"):
        LawWatch.model_validate({"acts": [ACT, ACT], "changes": []})
    with pytest.raises(ValidationError, match="once"):
        LawWatch.model_validate({"acts": [ACT], "changes": [CHANGE, CHANGE]})


@pytest.mark.parametrize("codes", [{}, {"fw": {"r1"}}])
def test_an_unknown_framework_or_requirement_is_refused(codes: dict[str, set[str]]) -> None:
    check_against_packs(watch(), {"fw": {"r1", "r2"}})
    with pytest.raises(ValueError, match="unknown"):
        check_against_packs(watch(), codes)


def answer(data: str) -> bytes:
    return f"<response><status><code>200</code></status><data>{data}</data></response>".encode()


def index(*rows: tuple[str, str, str]) -> bytes:
    return answer(
        "".join(
            f"<bloque><id>{i}</id><titulo>{t}</titulo>"
            f"<fecha_actualizacion>{d}</fecha_actualizacion></bloque>"
            for i, t, d in rows
        )
    )


def version(act: int, day: str, text: str = "Texto.") -> str:
    return (
        f'<version id_norma="BOE-A-2099-{act}" fecha_publicacion="{day}" fecha_vigencia="{day}">'
        f"<p>{text}</p></version>"
    )


ANSWERS = {
    "BOE-A-2099-1/texto/indice": index(
        ("a1", "Artículo 1. Objeto.", "20990101"),
        ("a2", "Artículo 2. Medidas.", "20990210"),
        ("a3", "Artículo 3. Plazos.", "20990210"),
        ("a4", "Artículo 4. Nuevo.", "20990301"),
    ),
    "BOE-A-2099-1/texto/bloque/a1": answer(f'<bloque id="a1">{version(1, "20990101")}</bloque>'),
    "BOE-A-2099-1/texto/bloque/a2": answer(
        f'<bloque id="a2">{version(1, "20990101")}{version(9, "20990210")}</bloque>'
    ),
    "BOE-A-2099-1/texto/bloque/a3": answer(
        f'<bloque id="a3">{version(1, "20990101")}'
        f"{version(9, '20990210', 'Artículo 3. Plazos.</p><p>(Derogado)')}</bloque>"
    ),
    "BOE-A-2099-1/texto/bloque/a4": answer(f'<bloque id="a4">{version(12, "20990301")}</bloque>'),
}
PACKS = [
    ("fw", [{"id": f"r{n}", "source": f"{ACT['url']}#a{n}"} for n in (1, 2)]),
    ("other", [{"id": "x", "source": f"{ACT['url']}#a2"}]),
]


def run(answers: dict[str, bytes]) -> list[dict[str, Any]]:
    act = WatchedAct.model_validate(ACT)
    found = tool.drafts(act, PACKS, answers.__getitem__, today=date(2099, 3, 2))
    return list(found)


def test_each_amending_act_gives_one_draft_with_its_provisions_and_requirements() -> None:
    first, second = run(ANSWERS)
    assert (first["amended_by"], first["published_on"]) == ("BOE-A-2099-9", date(2099, 2, 10))
    assert [(p["name"], p["change"], p["block"]) for p in first["provisions"]] == [
        ("Artículo 2", "amended", "a2"),
        ("Artículo 3", "repealed", "a3"),
    ]
    assert first["requirements"] == {"fw": ["r2"]}  # only the act's own frameworks
    assert second["amended_by"] == "BOE-A-2099-12"
    assert [(p["name"], p["change"]) for p in second["provisions"]] == [("Artículo 4", "added")]


def test_a_draft_needs_a_person_before_it_enters_the_file() -> None:
    draft = yaml.safe_load(yaml.safe_dump(run(ANSWERS)[0]))
    with pytest.raises(ValidationError, match="title"):
        LawWatch.model_validate({"acts": [ACT], "changes": [draft]})
    draft["title"] = "Ley que modifica"
    assert LawWatch.model_validate({"acts": [ACT], "changes": [draft]}).changes


def test_a_text_consolidated_after_the_last_check_is_still_found() -> None:
    act = WatchedAct.model_validate({**ACT, "checked_through": "2099-02-12"})
    found = tool.drafts(act, PACKS, ANSWERS.__getitem__, today=date(2099, 3, 2))
    assert [d["amended_by"] for d in found] == ["BOE-A-2099-9", "BOE-A-2099-12"]


def test_no_match_in_the_packs_is_unknown_and_not_none_affected() -> None:
    assert run(ANSWERS)[1]["requirements"] is None


def test_an_act_in_stages_takes_the_earliest_date_and_keeps_the_others() -> None:
    later = version(9, "20990210").replace('fecha_vigencia="20990210"', 'fecha_vigencia="21000101"')
    block = answer(f'<bloque id="a3">{version(1, "20990101")}{later}</bloque>')
    first = run({**ANSWERS, "BOE-A-2099-1/texto/bloque/a3": block})[0]
    assert first["in_force_on"] == date(2099, 2, 10)
    assert [p.get("in_force_on") for p in first["provisions"]] == [None, date(2100, 1, 1)]


def test_a_recorded_change_is_reported_again_for_the_provisions_it_lacks() -> None:
    draft = run(ANSWERS)[0]
    left = tool.unrecorded(draft, watch().changes[0])
    assert [p["name"] for p in left["provisions"]] == ["Artículo 3"]
    whole = watch(provisions=draft["provisions"]).changes[0]
    assert tool.unrecorded(draft, whole) is None


@pytest.mark.parametrize(
    "broken",
    [
        b"<html>Mantenimiento",
        answer(""),
        index(("a2", "Artículo 2.", "")),
        b"<response><status><code>404</code></status><data/></response>",
    ],
)
def test_an_answer_it_cannot_read_is_an_error_not_silence(broken: bytes) -> None:
    with pytest.raises(tool.UnreadableAnswerError):
        run({**ANSWERS, "BOE-A-2099-1/texto/indice": broken})


@pytest.mark.parametrize(
    "block",
    ['<bloque id="a2"/>', '<bloque id="a2"><version fecha_publicacion="20990210"/></bloque>'],
)
def test_a_block_without_versions_or_act_is_an_error(block: str) -> None:
    with pytest.raises(tool.UnreadableAnswerError):
        run({**ANSWERS, "BOE-A-2099-1/texto/bloque/a2": answer(block)})


def test_exit_codes_tell_nothing_new_from_a_failed_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(tool, "CATALOG", tmp_path)
    monkeypatch.setattr(tool, "read_packs", lambda _: PACKS)
    file = tmp_path / "law_watch.yaml"
    file.write_text(yaml.safe_dump({"acts": [ACT], "changes": []}))
    assert tool.main(ANSWERS.__getitem__) == 1
    assert "BOE-A-2099-9" in capsys.readouterr().out
    recorded = [{**d, "title": "Ley que modifica"} for d in run(ANSWERS)]
    file.write_text(yaml.safe_dump({"acts": [ACT], "changes": recorded}))
    assert tool.main(ANSWERS.__getitem__) == 0
    assert tool.main(lambda _: b"") == 2
