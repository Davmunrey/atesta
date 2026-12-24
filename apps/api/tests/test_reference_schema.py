"""A requirement is official text or Atesta's own guide, never both (reference-packs spec)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from atesta_api.modules.compliance.catalog_schema import RequirementContext
from pydantic import ValidationError
from test_catalog_content import catalog_files, change, read

OFFICIAL = {"official_text_es": "Texto.", "source_sha256": "a" * 64, "section": "1"}
GUIDE = {"guidance_es": "Guía.", "guidance_en": "Guide.", "section": "1"}


@pytest.mark.parametrize("fields", [OFFICIAL, GUIDE])
def test_a_requirement_is_official_text_or_a_guide(fields: dict[str, str]) -> None:
    assert RequirementContext.model_validate(fields).section == "1"


@pytest.mark.parametrize(
    "fields",
    [
        {"section": "1"},
        {**OFFICIAL, **GUIDE},
        {**GUIDE, "official_text_en": "Text."},
        {**GUIDE, "source_sha256": "a" * 64},
        {"section": "1", "guidance_es": "Guía."},
        {"section": "1", "guidance_en": "Guide."},
        {"section": "1", "official_text_es": "Texto."},
        {"section": "1", "source_sha256": "a" * 64},
    ],
)
def test_a_requirement_is_never_both_neither_or_half(fields: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        RequirementContext.model_validate(fields)


def _to_guide(data: dict[str, Any]) -> None:
    data["requirements"][0]["attributes"] = dict(GUIDE)


def _state(value: str) -> Callable[[dict[str, Any]], None]:
    return lambda d: d["attributes"].update(content_state=value)


def test_the_pack_state_matches_the_kind_of_its_requirements(tmp_path: Path) -> None:
    catalog_files(tmp_path)
    requirements, metadata = "frameworks/sample/requirements.yaml", "frameworks/sample/pack.yaml"
    change(tmp_path, metadata, _state("reference"))
    with pytest.raises(ValueError, match="reference"):
        read(tmp_path)
    change(tmp_path, requirements, _to_guide)
    assert read(tmp_path).packs[0].metadata.attributes.content_state == "reference"
    change(tmp_path, metadata, _state("partial"))
    with pytest.raises(ValueError, match="reference"):
        read(tmp_path)


def test_a_pack_never_mixes_official_text_and_guides(tmp_path: Path) -> None:
    catalog_files(tmp_path)
    change(tmp_path, "frameworks/sample/pack.yaml", _state("reference"))

    def add_guide(data: dict[str, Any]) -> None:
        data["requirements"].append(
            {**data["requirements"][0], "id": "R2", "attributes": dict(GUIDE)}
        )

    change(tmp_path, "frameworks/sample/requirements.yaml", add_guide)
    change(
        tmp_path,
        "frameworks/sample/coverage.yaml",
        lambda d: d["entries"][0]["requirements"].append("R2"),
    )
    with pytest.raises(ValueError, match="reference"):
        read(tmp_path)


def test_a_pack_with_official_text_keeps_its_fingerprint(tmp_path: Path) -> None:
    """The value computed on main before the guide fields existed: an unchanged pack must stay
    importable under the same version."""
    catalog_files(tmp_path)
    found = read(tmp_path)
    assert found.fingerprint(found.packs[0]) == SAMPLE_FINGERPRINT


SAMPLE_FINGERPRINT = "ac116acec6c232536bd2adba66c260c7f89e770bdfcf7b8235cb6cdce23e7eb3"
