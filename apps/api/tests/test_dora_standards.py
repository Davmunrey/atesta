"""DORA technical standards (dora-technical-standards spec). Quotes come from the captured
Journal texts and corrigenda named in each pack's SOURCES.md."""

import pytest
from test_source_coverage import catalog, pack

ARTICLES = {
    "dora_rts_2024_1773": range(1, 11),
    "dora_rts_2025_532": range(1, 7),
    "dora_its_2024_2956": range(2, 7),
    "dora_rts_2025_301": range(1, 7),
    "dora_its_2025_302": range(1, 9),
    "dora_rts_2025_1190": (4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15),
}
TEMPLATES = (
    *("0101", "0102", "0103", "0201", "0202", "0203", "0301", "0302", "0303"),
    *("0401", "0501", "0502", "0601", "0701", "9901"),
)
ANNEXES = {
    "dora_its_2024_2956": ["anx1.1", *(f"anx1.b{t}" for t in TEMPLATES)],
    "dora_its_2025_302": ["anx2.1", "anx2.2", "anx2.3", "anx2.4", "anx4.1"],
    "dora_rts_2025_1190": [f"anx.{n}" for n in range(1, 8)],
}


def texts(key: str, code: str) -> tuple[str, str]:
    (found,) = (r.attributes for r in pack(key).requirements if r.id == code)
    assert found.official_text_es and found.official_text_en
    return found.official_text_es, found.official_text_en


@pytest.mark.parametrize("key", ARTICLES)
def test_each_standard_is_a_draft_with_its_articles_and_annexes(key: str) -> None:
    found = pack(key)
    expected = [f"art.{n}" for n in ARTICLES[key]] + ANNEXES.get(key, [])
    assert [r.id for r in found.requirements] == expected
    assert found.metadata.attributes.assessment_enabled is False
    assert all(r.title_en and r.attributes.official_text_en for r in found.requirements)
    prefixes = {r.id.rsplit(".", 1)[0] for r in found.requirements}
    assert {g.prefix for g in found.metadata.attributes.groups_es} == prefixes


@pytest.mark.parametrize("key", ARTICLES)
def test_each_requirement_keeps_an_unreviewed_documentary_control(key: str) -> None:
    found = pack(key)
    manual = {c.id for c in catalog().controls.values() if c.manual}
    assert all(m.reviewed_by is None for m in found.mappings)
    for r in found.requirements:
        assert {m.control_id for m in found.mappings if m.requirement_id == r.id} & manual, r.id


def test_the_supplier_standards_quote_the_journal() -> None:
    es, en = texts("dora_rts_2024_1773", "art.10")
    assert es.startswith("La política establecerá la exigencia de documentar el plan de salida")
    assert en.startswith("The policy shall contain requirements for a documented exit plan")
    _, en = texts("dora_rts_2025_532", "art.6")
    assert "\n\n(c) the ICT third-party service provider subcontracts an ICT service" in en


def test_a_register_template_names_each_cell_by_its_column() -> None:
    es, en = texts("dora_its_2024_2956", "anx1.b0303")
    assert "\n\nB_03.03.0010\nNombre de la columna: Número de referencia" in es
    assert "\nTipo: Alfanumérico\nInstrucciones de cumplimentación: Conforme a" in es
    assert "\nFill-in Option: Mandatory" in en


def test_the_register_templates_carry_their_corrigendum() -> None:
    """32024R2956R(01), OJ L 2025/90725."""
    es, en = texts("dora_its_2024_2956", "anx1.b0501")
    assert "3. «CRN» para el número de registro de la sociedad" in es
    assert "3. ‘CRN’ for Corporate registration number" in en
    assert "Country Code+Underscore" not in en and "Código de país + guion bajo" not in es
    assert "Currency of the amount reported in B_05.01.0100" in en
    for text in texts("dora_its_2024_2956", "anx1.b0601"):
        codes = [p.split("\n")[0] for p in text.split("\n\n") if p.startswith("B_06.01.")]
        assert codes == [f"B_06.01.{n:04}" for n in range(10, 110, 10)]
    es, en = texts("dora_its_2024_2956", "anx1.b0701")
    assert "3. No se ha evaluado" in es and "7. No se ha evaluado" not in es
    assert "3. Assessment not performed" in en and "7. Assessment not performed" not in en


def test_the_incident_reports_keep_their_fields_by_stage() -> None:
    counts = {"anx2.1": ("1", 15), "anx2.2": ("2", 10), "anx2.3": ("3", 35), "anx2.4": ("4", 16)}
    for code, (stage, count) in counts.items():
        for text in texts("dora_its_2025_302", code):
            fields = [p for p in text.split("\n\n") if p.startswith(f"{stage}.")]
            assert len(fields) == count, code
    _, en = texts("dora_rts_2025_301", "art.5")
    assert "within four hours from the classification" in en


def test_penetration_testing_carries_its_corrigendum() -> None:
    """32025R1190R(02), OJ L 2026/91002: Article 7(1)(f)(iv) says any provider."""
    es, en = texts("dora_rts_2025_1190", "art.7")
    assert "nor provides services to, a provider that simultaneously performs blue team" in en
    assert "a threat intelligence provider that simultaneously performs" not in en
    assert "con un proveedor que realice simultáneamente tareas de equipo azul" in es


def test_security_testing_is_a_shared_control() -> None:
    dora = {m.requirement_id for m in pack("dora").mappings if m.control_id == SECURITY_TESTING}
    assert dora == {"c4.art24", "c4.art25", "c4.art26", "c4.art27"}
    tlpt = pack("dora_rts_2025_1190")
    mapped = {m.requirement_id for m in tlpt.mappings if m.control_id == SECURITY_TESTING}
    assert mapped == {r.id for r in tlpt.requirements}


SECURITY_TESTING = "ctl.security_testing"
