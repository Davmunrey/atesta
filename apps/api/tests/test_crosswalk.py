"""Crosswalk between two packs (framework-crosswalk spec, issue 553): complete, cited, unsigned."""

import copy
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_catalog_content import catalog_files, read
from test_source_coverage import pack

ROW: dict[str, Any] = {
    "requirement": "R1",
    "level": "partial",
    "main": ["R1"],
    "supporting": [],
    "refs": [{"section": "6", "page": 30}],
}
CROSSWALK: dict[str, Any] = {
    "framework": "other",
    "guide": "Synthetic guide",
    "edition": "2099-01",
    "source": "https://example.test/guide",
    "source_sha256": "b" * 64,
    "limits_es": "Límites sintéticos.",
    "limits_en": "Synthetic limits.",
    "reviewed_by": None,
    "reviewed_on": None,
    "rows": [ROW],
}


def two_packs(root: Path) -> None:
    catalog_files(root)
    frameworks = root / "frameworks"
    (frameworks / "other").mkdir()
    for path in (frameworks / "sample").glob("*.yaml"):
        text = path.read_text().replace("id: sample", "id: other")
        (frameworks / "other" / path.name).write_text(text)


def write(root: Path, crosswalk: dict[str, Any], name: str = "other") -> None:
    folder = root / "frameworks" / "sample" / "crosswalks"
    folder.mkdir()
    (folder / f"{name}.yaml").write_text(yaml.safe_dump(crosswalk, allow_unicode=True))


def test_a_crosswalk_is_read_and_only_its_own_pack_changes(tmp_path: Path) -> None:
    two_packs(tmp_path)
    before = read(tmp_path)
    write(tmp_path, CROSSWALK)
    after = read(tmp_path)
    marks = [{p.metadata.id: c.fingerprint(p) for p in c.packs} for c in (before, after)]
    assert marks[0]["other"] == marks[1]["other"]
    assert marks[0]["sample"] != marks[1]["sample"]
    sample = next(p for p in after.packs if p.metadata.id == "sample")
    assert sample.crosswalks[0].rows[0].main == ["R1"]


BROKEN: list[tuple[str, Callable[[dict[str, Any]], object], str]] = [
    ("unknown pack", lambda c: c.update(framework="absent"), "named after|unknown pack"),
    ("missing requirement", lambda c: c["rows"][0].update(requirement="R2"), "every requirement"),
    ("repeated requirement", lambda c: c["rows"].append(ROW), "duplicate crosswalk row"),
    ("unknown reference", lambda c: c["rows"][0].update(main=["R9"]), "unknown reference"),
    ("repeated reference", lambda c: c["rows"][0].update(supporting=["R1"]), "once"),
    ("level without a reference", lambda c: c["rows"][0].update(main=[]), "main reference"),
    ("uncited row", lambda c: c["rows"][0].update(refs=[]), "refs"),
    ("note in one language", lambda c: c["rows"][0].update(note_es="Nota"), "ES and EN"),
    ("half signed", lambda c: c.update(reviewed_by="Someone"), "signed crosswalk"),
]


@pytest.mark.parametrize(("change", "message"), [b[1:] for b in BROKEN], ids=[b[0] for b in BROKEN])
def test_a_broken_crosswalk_is_refused(
    tmp_path: Path, change: Callable[[dict[str, Any]], object], message: str
) -> None:
    two_packs(tmp_path)
    crosswalk = copy.deepcopy(CROSSWALK)
    change(crosswalk)
    write(tmp_path, crosswalk)
    with pytest.raises(ValueError, match=message):
        read(tmp_path)


@pytest.mark.parametrize("target", ["absent", "sample"])
def test_a_crosswalk_relates_to_another_pack_of_the_catalog(tmp_path: Path, target: str) -> None:
    two_packs(tmp_path)
    write(tmp_path, {**CROSSWALK, "framework": target}, name=target)
    with pytest.raises(ValueError, match="unknown pack"):
        read(tmp_path)


def test_the_ens_crosswalk_covers_every_measure_with_citations() -> None:
    ens = pack("ens_rd311_2022")
    (crosswalk,) = ens.crosswalks
    assert (crosswalk.framework, crosswalk.edition) == ("iso27001_2022", "2026-04")
    assert crosswalk.reviewed_by is None  # only a qualified person signs it
    assert len(crosswalk.rows) == len(ens.requirements) == 73
    assert Counter(r.level for r in crosswalk.rows) == {"analogous": 41, "partial": 27, "none": 5}
    rows = {r.requirement: r for r in crosswalk.rows}
    assert {c for c, r in rows.items() if r.level == "none"} == {
        "op.pl.5",
        "op.ext.4",
        "mp.info.3",
        "mp.info.4",
        "mp.info.5",
    }
    for row in crosswalk.rows:
        assert [r.section for r in row.refs[:2]] == ["5.2.3", "6"]
        assert 25 <= row.refs[0].page <= 30 <= row.refs[1].page <= 88
        assert all(r.section == "7" and 88 <= r.page <= 93 for r in row.refs[2:])


def test_clauses_and_annex_references_with_the_same_number_stay_apart() -> None:
    rows = {r.requirement: r for r in pack("ens_rd311_2022").crosswalks[0].rows}
    assert rows["op.pl.1"].main == ["6.1.1", "6.1.2", "6.1.3"]  # risk clauses
    assert rows["op.pl.1"].supporting == ["8.2", "8.3"]
    assert rows["mp.per.1"].main == ["A.6.1"]  # screening
    assert rows["op.acc.3"].main == ["A.5.3"]
    assert "5.3" in rows["org.4"].supporting
    assert rows["mp.s.3"].main == ["A.8.23"]


def test_the_measure_the_guide_rates_twice_keeps_the_lower_level_and_says_so() -> None:
    rows = {r.requirement: r for r in pack("ens_rd311_2022").crosswalks[0].rows}
    assert rows["op.exp.9"].level == "partial"
    assert "contradicts itself" in (rows["op.exp.9"].note_en or "")
