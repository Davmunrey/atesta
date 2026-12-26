"""Reference packs (reference-packs spec): identifiers of a licensed standard with Grulla's own
guides. The identifier sets were checked in the sources each pack's SOURCES.md names."""

import pytest
from atesta_api.modules.compliance.catalog_schema import Pack, RequirementContext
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
PRIVACY_PER_GROUP = {
    **{"A.1.2": 9, "A.1.3": 11, "A.1.4": 10, "A.1.5": 5},
    **{"A.2.2": 7, "A.2.3": 2, "A.2.4": 4, "A.2.5": 9},
}
# Annex A.1 and A.2 number their controls from 2; A.3 has one level less.
PRIVACY = [f"{g}.{n}" for g, last in PRIVACY_PER_GROUP.items() for n in range(2, last + 1)] + [
    f"A.3.{n}" for n in range(3, 32)
]
AI_PER_GROUP = {"A.2": 4, "A.3": 3, "A.4": 6, "A.5": 5, "A.6.1": 3, "A.6.2": 8}
AI_PER_GROUP |= {"A.7": 6, "A.8": 5, "A.9": 4, "A.10": 4}
AI = [f"{g}.{n}" for g, last in AI_PER_GROUP.items() for n in range(2, last + 1)]
AI_CLAUSES = [*CLAUSES, "6.1.4", "8.4"]
CLOUD_PRIVACY_PER_GROUP = {"A.2": 1, "A.3": 2, "A.5": 1, "A.6": 2, "A.8": 1, "A.10": 3, "A.11": 13}
CLOUD_PRIVACY = [
    f"{g}.{n}"
    for g, last in {**CLOUD_PRIVACY_PER_GROUP, "A.12": 2}.items()
    for n in range(1, last + 1)
]
REFERENCE = [
    ("iso27001_2022", CLAUSES + ANNEX_A, 123),
    ("soc2", CRITERIA, 61),
    ("iso27701_2025", CLAUSES + PRIVACY, 108),
    ("iso42001_2023", AI_CLAUSES + AI, 70),
    ("iso27018_2025", CLOUD_PRIVACY, 25),
]


@pytest.mark.parametrize(("key", "ids", "count"), REFERENCE)
def test_a_reference_pack_lists_every_identifier_with_its_own_guide(
    key: str, ids: list[str], count: int
) -> None:
    found = pack(key)
    assert len(ids) == count
    assert len(found.requirements) == count
    assert {r.id for r in found.requirements} == set(ids)
    assert found.metadata.attributes.content_state == "reference"
    assert found.metadata.attributes.assessment_enabled is False
    for r in found.requirements:
        assert r.attributes.official_text_es is None and r.attributes.official_text_en is None
        assert r.title_en and r.title_en != r.title_es
        assert "\n\nEvidencia: " in (r.attributes.guidance_es or "")
        assert "\n\nEvidence: " in (r.attributes.guidance_en or "")
    guides = catalog().used_controls(found)
    assert any(c.manual for c in guides)
    # Nothing the scanner observes speaks about how an organization manages its AI.
    assert any(not c.manual for c in guides) is (key != "iso42001_2023")
    assert all(c.description_es and c.description_en and c.remediation_refs for c in guides)


def test_the_cloud_pack_says_which_controls_it_leaves_to_another() -> None:
    """ISO/IEC 27017:2026 numbers 5.1 to 5.39, 6.1 to 6.8, 7.1 to 7.14 and 8.1 to 8.36."""
    found = pack("iso27017_2026")
    ids = {r.id for r in found.requirements}
    controls = {
        f"{t}.{n}" for t, last in ((5, 39), (6, 8), (7, 14), (8, 36)) for n in range(1, last + 1)
    }
    assert len(ids) == 37 and ids <= controls
    assert {"5.38", "5.39", "8.35", "8.36"} <= ids  # the ones this edition adds
    assert found.metadata.attributes.content_state == "reference"
    assert found.coverage is not None
    left = {u for e in found.coverage.entries if e.status == "excluded" for u in e.units}
    assert controls - ids <= left and not ids & left


@pytest.mark.parametrize(
    "key",
    ["iso27001_2022", "soc2", "nis2_ir_2024_2690", "dora_rts_2024_1774"]
    + ["iso27701_2025", "iso42001_2023", "iso27017_2026", "iso27018_2025"],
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


ESSENTIALS = [
    f"{t}.{n}" for t, last in ((1, 7), (2, 6), (3, 4), (4, 10), (5, 3)) for n in range(1, last + 1)
]
AUTOMOTIVE_PER_GROUP = {
    **{"1.1": 1, "1.2": 3, "1.3": 4, "1.4": 1, "1.5": 2, "1.6": 3, "2.1": 4, "3.1": 4},
    **{"4.1": 3, "4.2": 1, "5.1": 2, "5.2": 9, "5.3": 4, "6.1": 3, "7.1": 2, "8.1": 13, "8.2": 7},
    **{"9.1": 1, "9.2": 1, "9.3": 1, "9.4": 1, "9.5": 3, "9.6": 2, "9.7": 2, "9.8": 1},
}
# The catalogue withdrew 3.1.2 and kept its number.
AUTOMOTIVE = [f"{g}.{n}" for g, last in AUTOMOTIVE_PER_GROUP.items() for n in range(1, last + 1)]
AUTOMOTIVE.remove("3.1.2")


@pytest.mark.parametrize(
    ("key", "ids", "count"),
    [("uk_cyber_essentials", ESSENTIALS, 30), ("vda_isa_2027", AUTOMOTIVE, 77)],
)
def test_a_pack_published_only_in_english_carries_its_text_beside_the_guide(
    key: str, ids: list[str], count: int
) -> None:
    found = pack(key)
    manual = {c.id for c in catalog().controls.values() if c.manual}
    assert len(ids) == count
    assert [r.id for r in found.requirements] == ids
    assert found.metadata.attributes.content_state == "reference"
    assert found.metadata.attributes.assessment_enabled is False
    # The console groups by the code without its last number: a group with no heading shows bare.
    headed = {g.prefix for g in found.metadata.attributes.groups_es}
    assert {i.rpartition(".")[0] for i in ids} == headed
    assert all(m.reviewed_by is None for m in found.mappings)
    for r in found.requirements:
        assert r.attributes.official_text_en and r.attributes.source_sha256
        assert r.attributes.official_text_es is None
        assert "\n\nEvidencia: " in (r.attributes.guidance_es or "")
        assert "\n\nEvidence: " in (r.attributes.guidance_en or "")
        assert _controls(found, r.id) & manual, r.id


def test_each_pack_with_a_licensed_text_names_its_licence_and_claims_no_endorsement() -> None:
    essentials = pack("uk_cyber_essentials").metadata.license_notes
    assert "Open Government Licence v3.0" in essentials and "does not endorse" in essentials
    automotive = pack("vda_isa_2027").metadata.license_notes
    assert "CC BY-ND 4.0" in automotive and "not approved by the licensor" in automotive


def test_the_english_text_is_the_publishers_own() -> None:
    essentials = {
        r.id: r.attributes.official_text_en or "" for r in pack("uk_cyber_essentials").requirements
    }
    assert "within 14 days* of release" in essentials["3.4"]
    assert "authentication to cloud services must always use MFA" in essentials["4.4"]
    automotive = {
        r.id: r.attributes.official_text_en or "" for r in pack("vda_isa_2027").requirements
    }
    assert automotive["1.1.1"].startswith(
        "To what extent are information security policies available?"
    )
    assert (
        "Requirements (must)\n+ A policy" not in automotive["1.1.1"]
    )  # the first point is another
    assert (
        "+ A policy exists, and is approved by the organization’s management."
        in automotive["1.1.1"]
    )
    assert not any("intentional invisible text" in t for t in automotive.values())


BASE = {"section": "1", "guidance_es": "Guía", "guidance_en": "Guide"}


@pytest.mark.parametrize(
    "extra",
    [
        {"official_text_en": "Text"},  # no hash of what was copied
        {"source_sha256": "a" * 64},  # a hash of nothing
        {"official_text_es": "Texto", "official_text_en": "Text", "source_sha256": "a" * 64},
    ],
)
def test_a_guide_stands_only_beside_a_hashed_english_text(extra: dict[str, str]) -> None:
    RequirementContext.model_validate(BASE)
    RequirementContext.model_validate(
        {**BASE, "official_text_en": "Text", "source_sha256": "a" * 64}
    )
    with pytest.raises(ValueError):
        RequirementContext.model_validate({**BASE, **extra})
