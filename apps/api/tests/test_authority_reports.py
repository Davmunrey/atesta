"""The incident report and the cyber threat notification as catalog content (#571)."""

import copy
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from atesta_api.modules.compliance.catalog_schema import ReportSet
from atesta_core.reports import Field
from test_source_coverage import catalog, pack

FILE = Path(__file__).resolve().parents[3] / "catalog/frameworks/dora_its_2025_302/reports.yaml"
RAW = yaml.safe_load(FILE.read_text())["reports"]
STAGES = {
    "initial_notification": ("la notificación inicial", "initial notification"),
    "intermediate_report": ("el informe intermedio", "intermediate report"),
    "final_report": ("el informe final", "final report"),
}


def reports() -> ReportSet:
    found = pack("dora_its_2025_302").reports
    assert found is not None
    return found


def official(field: Field, requirement: str, language: str) -> str:
    """The part of the official text that explains a field."""
    text = "\n" + (
        next(
            getattr(r.attributes, f"official_text_{language}")
            for r in pack("dora_its_2025_302").requirements
            if r.id == requirement
        )
        or ""
    )
    # The workbook splits the identification code in two columns: 1.3a and 1.3b.
    title = getattr(field, f"title_{language}").removesuffix(" (LEI)").removesuffix(" (EUID)")
    head = f"\n{field.code.rstrip('ab')}. {title}"
    assert text.count(head) == 1, head
    return re.split(r"\n\n\d+(?:\.\d+)?\. ", text[text.index(head) + len(head) :])[0]


FIELDS = [
    pytest.param(r, g.requirement, f, id=f"{r.id}-{f.code}")
    for r in reports().reports
    for g in r.groups
    for f in g.fields
]


def squeezed(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).lower()


@pytest.mark.parametrize(("report", "requirement", "field"), FIELDS)
def test_titles_options_and_notes_are_the_official_ones(
    report: Any, requirement: str, field: Field
) -> None:
    for language in ("es", "en"):
        text = official(field, requirement, language)
        note = getattr(field, f"note_{language}")
        assert note is None or squeezed(note) in squeezed(text)
        for option in reports().options.get(field.options or "", []):
            name = getattr(option, language)
            if name and field.options != "yes_no":
                assert squeezed(name) in squeezed(text), name


@pytest.mark.parametrize(
    ("report", "requirement", "field"), [p for p in FIELDS if p.values[0].id == "major_incident"]
)
def test_a_field_is_mandatory_in_the_stages_the_text_says(
    report: Any, requirement: str, field: Field
) -> None:
    text = official(field, requirement, "en")
    for stage, (_, name) in STAGES.items():
        said = re.search(rf"^Mandatory for {name}: (.*)$", text, re.MULTILINE)
        assert said is not None
        if said[1] == "Yes":
            assert stage in field.required_in
            assert not field.when or field.code in {"1.3a", "1.3b", "4.3"}
        elif said[1] == "No":
            assert stage not in field.required_in
        else:
            assert field.note_en
            assert stage not in field.required_in or field.when


def test_the_reports_cover_every_field_of_the_annexes() -> None:
    counts = {r.id: len(r.fields) for r in reports().reports}
    assert counts == {"major_incident": 77, "cyber_threat": 21}


def test_a_reclassified_incident_asks_only_for_its_reasons() -> None:
    """Article 5: the fields 'type of report' and 'other information'."""
    stage = "major_incident_reclassified_as_non_major"
    asked = [f.code for f in reports().reports[0].fields if stage in f.required_in]
    assert asked == ["1.1", "2.10"]


def test_nothing_in_the_file_is_ignored() -> None:
    """A misspelled key in a field would otherwise be dropped in silence."""

    def keys(value: Any) -> set[str]:
        if isinstance(value, dict):
            return {str(k) for k in value} | {k for v in value.values() for k in keys(v)}
        return {k for v in value for k in keys(v)} if isinstance(value, list) else set()

    assert keys(RAW) <= keys(reports().model_dump(mode="json"))


def test_only_the_templates_pack_has_reports() -> None:
    assert [p.metadata.id for p in catalog().packs if p.reports] == ["dora_its_2025_302"]


def field_of(content: Any, code: str) -> Any:
    groups = content["reports"][0]["groups"]
    return next(f for g in groups for f in g["fields"] if f["code"] == code)


@pytest.mark.parametrize(
    "spoil",
    [
        lambda c: c["reports"].append(c["reports"][0]),
        lambda c: c["options"]["yes_no"].append(c["options"]["yes_no"][0]),
        lambda c: field_of(c, "1.2").update(code="1.5"),
        lambda c: field_of(c, "1.2").update(column="E"),
        lambda c: field_of(c, "1.2").update(required_in=["someday"]),
        lambda c: field_of(c, "1.2").update(options="yes_no"),
        lambda c: field_of(c, "2.7").update(options="nothing"),
        lambda c: field_of(c, "3.29").update(when=[{"field": "9.9"}]),
        lambda c: field_of(c, "3.29").update(when=[{"field": "3.28", "values": ["maybe"]}]),
        lambda c: field_of(c, "3.29").update(note_en=None),
        lambda c: c["reports"][0].update(stage_field=None),
        lambda c: c["reports"][0].update(stage_field="2.7"),
    ],
)
def test_an_incoherent_definition_does_not_load(spoil: Callable[[Any], object]) -> None:
    content = copy.deepcopy(RAW)
    spoil(content)
    with pytest.raises(ValueError, match=r"report|option|stage|note|column"):
        ReportSet.model_validate(content)
