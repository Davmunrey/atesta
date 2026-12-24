"""Reference packs (reference-packs spec): identifiers of a licensed standard with Atesta's own
guides. The identifier sets were checked in the sources each pack's SOURCES.md names."""

import pytest
from atesta_api.modules.compliance.catalog_schema import Pack
from test_source_coverage import catalog, pack

CLAUSES = [
    *("4.1", "4.2", "4.3", "4.4", "5.1", "5.2", "5.3"),
    *("6.1.1", "6.1.2", "6.1.3", "6.2", "6.3", "7.1", "7.2", "7.3", "7.4"),
    *("7.5.1", "7.5.2", "7.5.3", "8.1", "8.2", "8.3", "9.1", "9.2.1", "9.2.2"),
    *("9.3.1", "9.3.2", "9.3.3", "10.1", "10.2"),
]
ANNEX_A = [
    f"A.{theme}.{n}"
    for theme, last in ((5, 37), (6, 8), (7, 14), (8, 34))
    for n in range(1, last + 1)
]
CRITERIA_PER_GROUP = {
    **{"CC1": 5, "CC2": 3, "CC3": 4, "CC4": 2, "CC5": 3, "CC6": 8, "CC7": 5, "CC8": 1, "CC9": 2},
    **{"A1": 3, "C1": 2, "PI1": 5},
    **{"P1": 1, "P2": 1, "P3": 2, "P4": 3, "P5": 2, "P6": 7, "P7": 1, "P8": 1},
}
CRITERIA = [f"{g}.{n}" for g, last in CRITERIA_PER_GROUP.items() for n in range(1, last + 1)]
REFERENCE = [("iso27001_2022", CLAUSES + ANNEX_A, 123), ("soc2", CRITERIA, 61)]


@pytest.mark.parametrize(("key", "ids", "count"), REFERENCE)
def test_a_reference_pack_lists_every_identifier_with_its_own_guide(
    key: str, ids: list[str], count: int
) -> None:
    found = pack(key)
    assert len(ids) == count
    assert [r.id for r in found.requirements] == ids
    assert found.metadata.attributes.content_state == "reference"
    assert found.metadata.attributes.assessment_enabled is False
    for r in found.requirements:
        assert r.attributes.official_text_es is None and r.attributes.official_text_en is None
        assert r.title_en and r.title_en != r.title_es
        assert "\n\nEvidencia: " in (r.attributes.guidance_es or "")
        assert "\n\nEvidence: " in (r.attributes.guidance_en or "")
    guides = catalog().used_controls(found)
    assert any(c.manual for c in guides) and any(not c.manual for c in guides)
    assert all(c.description_es and c.description_en and c.remediation_refs for c in guides)


@pytest.mark.parametrize(
    "key", ["iso27001_2022", "soc2", "nis2_ir_2024_2690", "dora_rts_2024_1774"]
)
def test_every_reference_keeps_an_unreviewed_documentary_control(key: str) -> None:
    found = pack(key)
    manual = {c.id for c in catalog().controls.values() if c.manual}
    assert all(m.reviewed_by is None for m in found.mappings)
    for r in found.requirements:
        assert _controls(found, r.id) & manual, r.id


def _controls(found: Pack, code: str) -> set[str]:
    return {m.control_id for m in found.mappings if m.requirement_id == code}


@pytest.mark.parametrize(
    ("code", "control"),
    [
        ("6.7.2", "ctl.security_architecture"),
        ("6.8.1", "ctl.security_architecture"),
        ("6.9.1", "ctl.threat_monitoring"),
        ("3.2.3", "ctl.activity_logging_review"),
        ("3.2.3", "ctl.m365_audit_logging"),
        ("11.3.2", "ctl.privileged_accounts"),
        ("11.7.1", "ctl.authentication_review"),
        ("11.7.1", "ctl.user_authentication"),
        ("2.3.1", "ctl.internal_audit_review"),
        ("12.3.1", "ctl.media_handling"),
    ],
)
def test_the_implementing_regulation_maps_each_point_by_its_subject(
    code: str, control: str
) -> None:
    found = pack("nis2_ir_2024_2690")
    assert control in _controls(found, code)
    assert "ctl.change_vulnerability_review" not in _controls(found, "6.8.1")


def test_the_dora_rts_maps_what_the_scanner_observes() -> None:
    found = pack("dora_rts_2024_1774")
    assert "ctl.privileged_accounts" in _controls(found, "t2c2.art21")
    assert "ctl.m365_audit_logging" in _controls(found, "t2c1.art12")
    assert "ctl.supplier_cloud_review" in _controls(found, "t2c1.art10")
