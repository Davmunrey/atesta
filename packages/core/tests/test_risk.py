"""Risk tables and accumulated value (risk-analysis spec)."""

from atesta_core.risk import Exposure, Tables, accumulated, exposure, has_cycle, in_cycles, worst

TABLES = Tables(
    levels=("low", "high"),
    impact={
        ("low", "1"): "low",
        ("low", "100"): "low",
        ("high", "1"): "low",
        ("high", "100"): "high",
    },
    risk={
        ("low", "rare"): "minor",
        ("low", "likely"): "minor",
        ("high", "rare"): "minor",
        ("high", "likely"): "major",
    },
    risks=("minor", "major"),
)


def test_value_reaches_everything_an_asset_depends_on() -> None:
    values = {"service": {"D": "high", "C": "low"}, "app": {"C": "high"}, "server": {}, "desk": {}}
    depends = {"service": ["app"], "app": ["server"]}
    assert accumulated(TABLES, values, depends) == {
        "service": {"D": "high", "C": "low"},
        "app": {"D": "high", "C": "high"},
        "server": {"D": "high", "C": "high"},
        "desk": {},
    }


def test_a_dependency_on_an_unknown_asset_is_ignored() -> None:
    assert accumulated(TABLES, {"a": {"D": "high"}}, {"a": ["gone"]}) == {"a": {"D": "high"}}


def test_cycles_are_found_and_diamonds_are_not() -> None:
    assert has_cycle({"a": ["b"], "b": ["c"], "c": ["a"]})
    assert has_cycle({"a": ["a"]})
    assert not has_cycle({"a": ["b", "c"], "b": ["d"], "c": ["d"]})


def test_only_the_assets_of_a_circle_are_in_it() -> None:
    # "between" hangs from one circle and leads to another, and is in neither.
    links = {
        "a": ["b"],
        "b": ["a", "between"],
        "between": ["c", "gone"],
        "c": ["d"],
        "d": ["c", "end"],
        "end": [],
        "self": ["self"],
    }
    assert in_cycles(links) == {"a", "b", "c", "d", "self"}


def test_exposure_per_dimension_and_the_worst_of_them() -> None:
    found = exposure(TABLES, {"D": "high", "C": "low"}, "likely", {"D": "100", "C": "100"})
    assert found == {"D": Exposure("high", "major"), "C": Exposure("low", "minor")}
    assert worst(TABLES, found) == "major"


def test_a_dimension_without_value_has_no_risk() -> None:
    assert exposure(TABLES, {"D": "high"}, "likely", {"C": "100"}) == {}
    assert worst(TABLES, {}) is None
