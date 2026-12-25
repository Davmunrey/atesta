"""The guided start's proposal (guided-start spec, #631)."""

from atesta_core.start import Rule, propose, to_find_out

CUSTOMER = Rule("customers", "public", "fw_public")
SUPPLIER = Rule("customers", "supplier", "fw_public")
ASKED = Rule("asked", "iso", "fw_iso")


def test_each_framework_is_proposed_once_with_every_reason_in_the_rules_order() -> None:
    found = propose(
        [CUSTOMER, SUPPLIER, ASKED], {"asked": ["iso"], "customers": ["supplier", "public"]}
    )
    assert [(p.framework, p.rules) for p in found] == [
        ("fw_public", (CUSTOMER, SUPPLIER)),
        ("fw_iso", (ASKED,)),
    ]


def test_no_answer_and_i_do_not_know_propose_nothing() -> None:
    rules = [CUSTOMER, ASKED]
    assert propose(rules, {}) == []
    assert propose(rules, {"customers": ["unknown"], "asked": []}) == []
    assert to_find_out({"customers": ["unknown"], "asked": ["iso"]}) == ["customers"]
