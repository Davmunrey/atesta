# DORA ITS (EU) 2025/302: source and mapping review record

Status: draft. Prepared on 2026-12-24; qualified normative and mapping review is pending.
This pack cannot be scored, including when development draft visibility is enabled.

## Source boundary

- **Act:** Commission Implementing Regulation (EU) 2025/302 of 23 October 2024, OJ L, 2025/302, 20.2.2025 (CELEX 32025R0302).
- **Captured** on 2026-12-24 from the EU Publications Office repository (`http://publications.europa.eu/resource/celex/32025R0302`, `Accept: application/xhtml+xml`):
  - `Accept-Language: spa` resolved to manifestation `e91f75d5-ef2b-11ef-981b-01aa75ed71a1.0007.03`, SHA-256 `e7b7b645f97435dda2b2e99f40a145470ed80cdaf0ed5a814ce5db2b50db1b59`;
  - `Accept-Language: eng` resolved to manifestation `e91f75d5-ef2b-11ef-981b-01aa75ed71a1.0006.03`, SHA-256 `a0b89676a743477ba1f7d1c074435dae31a835f6155928ab61b2623c76b13a32`.
- **Extraction:** `apps/api/devtools/eu_act.py`. Every article has the same paragraphs in both languages, and the text of each article was compared with the capture character by character, whitespace aside.
- **Requirements:** 13. One per article (`art.<n>`), one per block of Annex II (`anx2.1` to `anx2.4`, the number that opens its fields) and one for Annex IV (`anx4.1`).
- **Template layout:** each field is one paragraph. It opens with its number and name, and each cell follows on its own line after the official name of its table column. The header row is the only text left out
- **Titles:** the official heading and its article or annex; a full stop at the end of a heading is left out.
- **Group headings:** taken from the official title of the act or of the annex.
- **Hash:** the SHA-256 per requirement hashes `{"id", "paragraphs_es", "paragraphs_en"}` as for the other EU packs.
- **Coverage:** `coverage.yaml` accounts for every article and annex, with the reason for each one not imported.

## Corrigenda check (2026-12-24)

The Publications Office SPARQL endpoint lists one corrigendum, `32025R0302R(01)`, in French only. **None corrects the Spanish or English text.**

## Candidate mappings (draft1)

- **18 candidate mappings** for the 13 requirements, chosen by the subject each text names.
- **Every requirement keeps a documentary control.** None of these texts describes a setting the scanner observes, so no technical control is mapped.
- **No reviewer identity is invented;** every `reviewed_by` is null. Mappings are preparation aids, not equivalence claims.

## Reports (`reports.yaml`, draft2)

- **What it is:** the incident report (77 columns: the 76 fields, with field 1.3 in two) and the cyber threat notification (21 columns: 20 fields, with field 2 in two), as an organization fills them in (`docs/specs/incident-reports.md`).
- **Titles, options and notes** are those of Annexes II and IV in Spanish and English, with the first letter in capitals. `apps/api/tests/test_authority_reports.py` compares them with `requirements.yaml`, and the stages of each field with its "Mandatory for" lines.
- **Sheets, columns and the spelling of each option** come from the CNMV's two workbooks, `Plantilla_DORA_IR.xlsx` and `Plantilla_DORA_SCT.xlsx`, captured on 2026-12-24. Their address and SHA-256 are in `reports.yaml`. They are the English templates of the European Supervisory Authorities.
- **The workbooks are not in this repository.** The CNMV's legal notice grants no licence by default.
- **Procedure:** "Comunicación de incidentes" of the CNMV (20 February 2025, SHA-256 `1c2718ddb377ddf1fa1628732c34b7d7317e1e256bd3cf04669a5c72e173ef93`) asks for the workbook. The operational instructions of the European Supervisory Authorities (16 September 2026, SHA-256 `b39891ae3c337ab8fc43aac3874c67090e3782df82a2aa22628e059fc8139777`) ask for amounts in thousands.
- **Conditions between fields** are written for the software only where the official text names another field or criterion. Any other case keeps its official words as a note.
- **Checked by hand:** both workbooks were filled in with every field and read back; only the answer sheets changed.
- **Not checked:** no report has been sent to the CNMV or to another authority.
