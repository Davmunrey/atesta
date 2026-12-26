"""Guides to upload evidence by hand (manual-evidence-guides spec)."""

from datetime import date
from typing import Any

import pytest
from atesta_core.by_hand import GuideError, index_services, load_service


def guide(**changes: Any) -> dict[str, Any]:
    document = {
        "id": "people",
        "title": "People",
        "control": "ctl.access_review",
        "every_months": 3,
        "documentation": "https://vendor.example/help",
        "steps": ["Open Settings."],
    }
    service = {
        "key": "vendor",
        "name": "Vendor",
        "category": "cloud",
        "read_on": date(2026, 12, 26),
        "documents": [document | changes.pop("document", {})],
    }
    return service | changes


def test_a_guide_says_what_to_upload_for_which_control_and_how_often() -> None:
    service = load_service(guide(document={"needs": "An administrator"}), "vendor")
    document = service.document("people")
    assert document is not None
    assert (document.control, document.every_months) == ("ctl.access_review", 3)
    assert document.needs == "An administrator"
    assert service.document("other") is None


@pytest.mark.parametrize(
    "changes",
    [
        {"category": "nothing"},
        {"read_on": "2026-12-26"},
        {"documents": []},
        {"credential": "typed here"},
        {"document": {"documentation": "http://vendor.example"}},
        {"document": {"every_months": 0}},
        {"document": {"every_months": 13}},
        {"document": {"every_months": True}},
        {"document": {"control": "access"}},
        {"document": {"steps": []}},
        {"document": {"passes": True}},
    ],
)
def test_a_guide_with_anything_else_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(GuideError):
        load_service(guide(**changes), "vendor")


def test_a_file_is_named_after_its_service_and_repeats_no_document() -> None:
    assert list(index_services([("vendor", guide())])) == ["vendor"]
    with pytest.raises(GuideError):
        index_services([("other", guide())])
    twice = guide()
    twice["documents"] = twice["documents"] * 2
    with pytest.raises(GuideError):
        load_service(twice, "vendor")
