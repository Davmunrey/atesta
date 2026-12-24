"""The order of a pack's requirements (requirement-register spec, issue 624)."""

from atesta_core.ordering import in_official_order


def test_the_declared_headings_lead_and_numbers_count_as_numbers() -> None:
    codes = ["mp.if.1", "op.exp.10", "op.exp.2", "org.1", "op.pl.1", "other.1"]
    headings = ["org", "op", "op.pl", "op.exp", "mp", "mp.if"]
    assert in_official_order(codes, headings) == [
        "org.1",
        "op.pl.1",
        "op.exp.2",
        "op.exp.10",
        "mp.if.1",
        "other.1",  # under no heading: last
    ]


def test_a_heading_only_covers_whole_segments() -> None:
    assert in_official_order(["ab.1", "a.1"], ["a"]) == ["a.1", "ab.1"]


def test_without_headings_codes_sort_numerically() -> None:
    assert in_official_order(["A.5.10", "A.5.2", "A.5.1"], []) == ["A.5.1", "A.5.2", "A.5.10"]
    assert in_official_order(["10.1", "art.2", "9.3"], []) == ["9.3", "10.1", "art.2"]


def test_a_heading_nested_among_codes_stays_in_its_place() -> None:
    codes = ["7.1", "6.2", "6.1.2", "6.3", "6.1.1", "5.1", "A.5.1"]
    assert in_official_order(codes, ["5", "6", "6.1", "7", "A.5"]) == [
        "5.1",
        "6.1.1",
        "6.1.2",
        "6.2",
        "6.3",
        "7.1",
        "A.5.1",
    ]
