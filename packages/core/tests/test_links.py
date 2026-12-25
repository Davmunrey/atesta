"""What would stop if a record fails (linked-records spec)."""

from atesta_core.links import dependents


def test_direct_and_indirect_dependents_say_what_they_go_through() -> None:
    links = {"shop": ["server"], "server": ["host"], "mail": ["host"], "payroll": ["other"]}
    assert dependents(links, ["host"]) == {"server": [], "mail": [], "shop": ["server"]}


def test_the_shortest_way_wins() -> None:
    links = {"shop": ["server", "host"], "server": ["host"]}
    assert dependents(links, ["host"])["shop"] == []


def test_a_circle_ends_and_what_failed_is_not_its_own_dependent() -> None:
    links = {"a": ["b"], "b": ["a"], "c": ["b"]}
    assert dependents(links, ["a"]) == {"b": [], "c": ["b"]}


def test_nothing_failed_or_nothing_depends() -> None:
    assert dependents({"a": ["b"]}, []) == {}
    assert dependents({"a": ["b"]}, ["a"]) == {}
