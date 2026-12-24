"""The risk method content (risk-analysis spec)."""

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from atesta_api.modules.compliance.risk_method import RiskMethod, read_methods
from pydantic import ValidationError

CATALOG = Path(__file__).resolve().parents[3] / "catalog"


@pytest.fixture
def raw() -> dict[str, Any]:
    text = (CATALOG / "risk_methods" / "magerit_v3.yaml").read_text(encoding="utf-8")
    loaded: dict[str, Any] = yaml.safe_load(text)
    return loaded


def test_magerit_tables_as_published() -> None:
    method = read_methods(CATALOG)["magerit_v3"]
    tables = method.tables()
    assert len(tables.impact) == 15
    assert len(tables.risk) == 25
    # MAGERIT v3, Book III, 2.1
    assert [tables.impact["A", d] for d in ("1", "10", "100")] == ["B", "M", "A"]
    assert [tables.risk["A", p] for p in ("MB", "B", "M", "A", "MA")] == ["M", "A", "A", "MA", "MA"]
    assert [tables.risk["MB", p] for p in ("MB", "B", "M", "A", "MA")] == [
        "MB",
        "MB",
        "MB",
        "B",
        "B",
    ]


def test_magerit_threats_and_review_state() -> None:
    method = read_methods(CATALOG)["magerit_v3"]
    codes = {t.code for t in method.threats}
    assert len(codes) == 55
    assert {"N.*", "I.*", "E.28", "A.30"} <= codes
    assert not {"E.7", "E.14"} & codes  # obsolete in the book
    assert (method.reviewed_by, method.reviewed_on) == (None, None)


def _lower_cell(raw: dict[str, Any]) -> None:
    raw["risk"]["MA"][4] = "MB"


def _missing_cell(raw: dict[str, Any]) -> None:
    raw["impact"]["MA"].pop()


def _unknown_level(raw: dict[str, Any]) -> None:
    raw["impact"]["MB"][0] = "XX"


def _unknown_dimension(raw: dict[str, Any]) -> None:
    raw["threats"][0]["dimensions"] = ["Z"]


def _unknown_type(raw: dict[str, Any]) -> None:
    raw["threats"][0]["asset_types"] = ["Z"]


def _repeated_threat(raw: dict[str, Any]) -> None:
    raw["threats"].append(raw["threats"][0])


def _repeated_level(raw: dict[str, Any]) -> None:
    raw["dimensions"].append(raw["dimensions"][0])


def _half_review(raw: dict[str, Any]) -> None:
    raw["reviewed_by"] = "Someone"


@pytest.mark.parametrize(
    "spoil",
    [
        _lower_cell,
        _missing_cell,
        _unknown_level,
        _unknown_dimension,
        _unknown_type,
        _repeated_threat,
        _repeated_level,
        _half_review,
    ],
)
def test_an_incoherent_method_is_refused(raw: dict[str, Any], spoil: Any) -> None:
    RiskMethod.model_validate(copy.deepcopy(raw))
    spoil(raw)
    with pytest.raises(ValidationError):
        RiskMethod.model_validate(raw)


def test_the_id_is_the_file_name_and_a_catalog_has_a_method(
    tmp_path: Path, raw: dict[str, Any]
) -> None:
    folder = tmp_path / "risk_methods"
    folder.mkdir()
    with pytest.raises(ValueError, match="no risk method"):
        read_methods(tmp_path)
    (folder / "other.yaml").write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="file name"):
        read_methods(tmp_path)
