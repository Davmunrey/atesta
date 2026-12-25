"""The register of information as catalog content (official-forms spec, #569)."""

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from atesta_api.modules.compliance.catalog_schema import OfficialForm
from test_source_coverage import catalog, pack

FILE = Path(__file__).resolve().parents[3] / "catalog/frameworks/dora_its_2024_2956/form.yaml"
RAW = yaml.safe_load(FILE.read_text())["form"]
# Column codes of the EBA sample package for framework 4.0 (2024-12-13), keys first there.
HEADERS = {
    "B_01.01": range(10, 70, 10),
    "B_01.02": range(10, 120, 10),
    "B_01.03": range(10, 50, 10),
    "B_02.01": range(10, 60, 10),
    "B_02.02": range(10, 190, 10),
    "B_02.03": (10, 20, 30),
    "B_03.01": (10, 20, 30),
    "B_03.02": (10, 20, 30),
    "B_03.03": (10, 20, 31),
    "B_04.01": range(10, 50, 10),
    "B_05.01": range(10, 130, 10),
    "B_05.02": range(10, 80, 10),
    "B_06.01": range(10, 110, 10),
    "B_07.01": range(10, 130, 10),
    "B_99.01": range(10, 200, 10),
}


def form() -> OfficialForm:
    found = pack("dora_its_2024_2956").form
    assert found is not None
    return found


def test_the_tables_and_columns_are_those_of_the_authority() -> None:
    held = {t.code: sorted([*(c.code for c in t.columns), *t.constants]) for t in form().tables}
    assert held == {code: [f"c{n:04}" for n in numbers] for code, numbers in HEADERS.items()}


def test_every_column_is_named_as_in_the_official_text() -> None:
    texts = {r.id: r.attributes for r in pack("dora_its_2024_2956").requirements}
    for table in form().tables:
        found = texts[table.requirement]
        for text, language in (
            (found.official_text_es, "es"),
            (found.official_text_en, "en"),
        ):
            named = {
                lines[0]: lines[1].split(": ", 1)[1].strip()
                for lines in (p.split("\n") for p in (text or "").split("\n\n"))
                if lines[0].startswith(table.code + ".0")
            }
            if table.code == "B_99.01":  # one row whose columns are the options it defines
                continue
            titles = {
                f"{table.code}.{c.code[1:]}": getattr(c, f"title_{language}") for c in table.columns
            }
            assert titles == named


def test_nothing_in_the_file_is_ignored() -> None:
    """A misspelled key in a table or column would otherwise be dropped in silence."""

    def keys(value: Any) -> set[str]:
        if isinstance(value, dict):
            return {str(k) for k in value} | {k for v in value.values() for k in keys(v)}
        return {k for v in value for k in keys(v)} if isinstance(value, list) else set()

    assert keys(RAW) <= keys(form().model_dump(mode="json"))


def test_only_the_register_has_a_form() -> None:
    assert [p.metadata.id for p in catalog().packs if p.form] == ["dora_its_2024_2956"]


def _set(path: str, value: Any) -> Callable[[Any], None]:
    def change(raw: Any) -> None:
        *way, last = path.split(".")
        for step in way:
            raw = raw[int(step)] if step.isdigit() else raw[step]
        raw[last] = value

    return change


@pytest.mark.parametrize(
    "broken",
    [
        _set("tables.0.columns.2.options", "nowhere"),
        _set("tables.0.single", False),
        _set("tables.3.columns.2.field", "c9999"),
        _set("tables.4.columns.3.via", "c0070"),
        _set("tables.4.columns.0.field", "c0030"),  # a reference to a reference
        _set("tables.1.code", "B_01.01"),
        _set("package.entity_code", "c9999"),
        _set("bring_in.supplier.0.table", "B_00.00"),
        _set("bring_in.contract.1.links", {"c0070": "B_02.01"}),
    ],
)
def test_a_definition_that_does_not_hold_together_does_not_load(
    broken: Callable[[Any], None],
) -> None:
    raw = copy.deepcopy(RAW)
    broken(raw)
    with pytest.raises(ValueError):
        OfficialForm.model_validate(raw)
