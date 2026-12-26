import pytest
from atesta_api.modules.billing.api import (
    Feature,
    Plan,
    connector_limit,
    has_feature,
    has_framework,
    parse_grants,
)
from atesta_api.platform.content import catalog_dir

KNOWN = frozenset({"fw_a", "fw_b"})  # synthetic pack ids (rule 10)
RAW = {
    "plans": {
        "under_20": {"fw_a": ["low"]},
        "from_20_to_49": {"fw_a": "all"},
        "from_50": {"fw_a": "all"},
    },
    "addons": {"second_pack": {"fw_b": "all"}},
}


def test_every_plan_has_every_feature_and_no_limit_of_connections() -> None:
    """A plan is the size of the staff and nothing else (ADR-009 amendment 4)."""
    assert [p.value for p in Plan] == ["under_20", "from_20_to_49", "from_50"]
    for plan in Plan:
        assert all(has_feature(plan, f) for f in Feature)
        assert connector_limit(plan) is None


def test_an_addon_unlocks_and_is_offered_only_for_what_a_plan_lacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atesta_api.modules.billing import api

    monkeypatch.setattr(api, "_grants", lambda: parse_grants(RAW, KNOWN))
    assert api.offered_addons() == {"second_pack"}
    without = frozenset(Feature) - {Feature.TRUST_CENTER}
    monkeypatch.setitem(api.PLAN_FEATURES, Plan.UNDER_20, without)
    assert not has_feature(Plan.UNDER_20, Feature.TRUST_CENTER)
    addons = frozenset({Feature.TRUST_CENTER})
    assert has_feature(Plan.UNDER_20, Feature.TRUST_CENTER, addons=addons)
    assert api.offered_addons() == {"second_pack", "trust_center"}


def test_framework_grants_from_data(monkeypatch: pytest.MonkeyPatch) -> None:
    from atesta_api.modules.billing import api

    monkeypatch.setattr(api, "_grants", lambda: parse_grants(RAW, KNOWN))
    assert has_framework(Plan.UNDER_20, "fw_a", "low")
    assert not has_framework(Plan.UNDER_20, "fw_a", "high")
    assert has_framework(Plan.FROM_20_TO_49, "fw_a", "high")
    assert not has_framework(Plan.FROM_20_TO_49, "fw_b")
    assert has_framework(Plan.FROM_20_TO_49, "fw_b", addons=frozenset({"second_pack"}))


@pytest.mark.parametrize(
    "raw",
    [
        {"plans": {"under_20": {}, "from_20_to_49": {}}},
        {"plans": {**RAW["plans"], "under_20": {"unknown": "all"}}},
        {"plans": {**RAW["plans"], "under_20": {"fw_a": "some"}}},
    ],
)
def test_invalid_grants_are_refused(raw: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        parse_grants(raw, KNOWN)


def test_repository_plans_file_is_valid() -> None:
    from atesta_api.modules.billing import api

    api._grants.cache_clear()
    plans, _ = api._grants()
    assert set(plans) == {p.value for p in Plan}


def test_a_plan_may_grant_every_framework(monkeypatch: pytest.MonkeyPatch) -> None:
    from atesta_api.modules.billing import api

    raw = {"plans": {**RAW["plans"], "from_50": "all"}}
    monkeypatch.setattr(api, "_grants", lambda: parse_grants(raw, KNOWN))
    assert has_framework(Plan.FROM_50, "fw_b")
    assert has_framework(Plan.FROM_50, "a_pack_added_later")
    assert not has_framework(Plan.UNDER_20, "fw_b")


def test_feature_addons_are_the_feature_values_only() -> None:
    from atesta_api.modules.billing.api import Entitlements

    granted = Entitlements(Plan.UNDER_20, frozenset({"evidence_export", "second_pack"}))
    assert granted.feature_addons == frozenset({Feature.EVIDENCE_EXPORT})


def test_every_plan_opens_every_pack_and_one_added_later() -> None:
    from atesta_api.modules.billing import api

    api._grants.cache_clear()
    packs = api.known_frameworks(catalog_dir()) | {"synthetic_alpha"}
    assert "ens_rd311_2022" in packs
    assert all(has_framework(plan, pack) for plan in Plan for pack in packs)
