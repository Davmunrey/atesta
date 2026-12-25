"""The draw and the rules of an audit rehearsal (audit-rehearsal spec)."""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml
from atesta_core.rehearsal import (
    ControlFacts,
    MeasureFacts,
    Piece,
    Raised,
    chosen,
    draw,
    raised,
    some,
)

TODAY = date(2026, 12, 25)
GROUPS = {f"{group}.{n}": group for group in ("a", "b", "c") for n in range(6)}
FRESH = Piece(TODAY, opens=True)


def done(*pieces: Piece, controls: tuple[ControlFacts, ...] = ()) -> MeasureFacts:
    return MeasureFacts("implemented", planned=False, pieces=pieces, controls=controls)


def test_the_draw_takes_one_of_each_group_and_then_at_random() -> None:
    picked = draw(GROUPS, 7, "seed")
    assert len({p.code for p in picked}) == 7
    assert {GROUPS[p.code] for p in picked if p.reason == "group"} == {"a", "b", "c"}
    assert [p.reason for p in picked].count("random") == 4


def test_the_draw_depends_only_on_the_seed() -> None:
    again = dict(sorted(GROUPS.items(), reverse=True))
    assert draw(GROUPS, 7, "seed") == draw(again, 7, "seed")
    assert draw(GROUPS, 7, "seed") != draw(GROUPS, 7, "other")


def test_the_draw_that_a_browser_repeats() -> None:
    """`apps/web/tests/unit/draw.test.ts` holds the same example (#824): the page that checks a
    verifiable copy draws like this, so neither changes alone."""
    codes = ["op.acc.1", "op.acc.2", "op.exp.1", "op.exp.2", "op.exp.3", "mp.info.1"]
    codes += ["org.1", "org.2"]
    drawn = draw({c: c.rpartition(".")[0] or c for c in codes}, 5, "seed-1")
    assert [p.code for p in drawn] == ["org.2", "op.acc.1", "mp.info.1", "op.exp.3", "org.1"]


def test_repeating_covers_every_measure_before_any_comes_back() -> None:
    seen: frozenset[str] = frozenset()
    for turn in range(3):
        codes = {p.code for p in draw(GROUPS, 7, str(turn), seen)}
        assert len(codes) == 7
        assert codes.isdisjoint(seen) or seen | codes == GROUPS.keys()
        seen |= codes
    assert seen == GROUPS.keys()


@pytest.mark.parametrize("size", [18, 40])
def test_a_size_past_the_measures_takes_them_all(size: int) -> None:
    assert {p.code for p in draw(GROUPS, size, "seed")} == GROUPS.keys()


def test_some_positions_come_in_their_own_order() -> None:
    found = some(3, 8, "seed", "a.1")
    assert found == sorted(set(found))
    assert len(found) == 3
    assert some(3, 2, "seed", "a.1") == [0, 1]
    assert len({tuple(some(3, 8, str(n), "a.1")) for n in range(20)}) > 5


def test_a_measure_nobody_assessed_and_a_gap_without_a_plan() -> None:
    assert raised(MeasureFacts(None, planned=True), TODAY) == [Raised("unanswered")]
    for state in ("not_implemented", "partially_implemented"):
        assert raised(MeasureFacts(state, planned=False), TODAY) == [Raised("gap_without_plan")]
        assert raised(MeasureFacts(state, planned=True), TODAY) == []


def test_evidence_that_exists_opens_and_is_recent_raises_nothing() -> None:
    assert raised(done(FRESH), TODAY) == []


def test_evidence_an_auditor_would_not_accept() -> None:
    words = Piece(TODAY, opens=False)
    old = Piece(date(2025, 12, 24), opens=True)
    assert raised(done(), TODAY) == [Raised("no_evidence")]
    assert raised(done(words), TODAY) == [Raised("only_words")]
    assert raised(done(words, FRESH), TODAY) == []
    assert raised(done(old), TODAY) == [Raised("old_evidence", old.collected_on)]
    assert raised(done(old, FRESH), TODAY) == []
    assert raised(done(Piece(date(2025, 12, 25), opens=True)), TODAY) == []


def test_a_review_or_a_check_that_says_otherwise() -> None:
    def said(control: ControlFacts) -> list[Raised]:
        return raised(done(FRESH, controls=(control,)), TODAY)

    yesterday = TODAY - timedelta(days=1)
    assert said(ControlFacts("k", check_failed=True)) == [Raised("check_fails", None, "k")]
    assert said(ControlFacts("k", review_passed=False, review_until=TODAY)) == [
        Raised("review_says_no", None, "k")
    ]
    assert said(ControlFacts("k", review_passed=False, review_until=yesterday)) == [
        Raised("review_expired", yesterday, "k")
    ]
    assert said(ControlFacts("k", review_passed=True, review_until=TODAY)) == []


def test_a_new_record_never_reorders_the_ones_already_there() -> None:
    names = [str(n) for n in range(20)]
    before = chosen(5, names, "seed", "suppliers")
    after = chosen(5, [*names, "new"], "seed", "suppliers")
    assert len(before) == 5
    assert after - {"new"} <= before
    assert chosen(5, reversed(names), "seed", "suppliers") == before


def test_the_sample_on_the_public_home_is_a_real_draw() -> None:
    """The home says a draw picks the sample (landing-legal A8), so its example is one."""
    root = Path(__file__).parents[3]
    fixture = json.loads((root / "apps/web/src/content/landing-fixture.json").read_text("utf-8"))
    pack = (root / "catalog/frameworks/ens_rd311_2022/requirements.yaml").read_text("utf-8")
    shown = fixture["rehearsal"]
    group_of = {
        r["id"]: r["id"].rpartition(".")[0]
        for r in yaml.safe_load(pack)["requirements"]
        if r["attributes"]["selection_rules"][1]["rule"] != "n.a."  # BÁSICA, MEDIA, ALTA
    }
    assert shown["sample"] == [p.code for p in draw(group_of, 10, shown["seed"])]
