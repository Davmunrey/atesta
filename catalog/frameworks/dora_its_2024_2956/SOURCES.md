# DORA ITS (EU) 2024/2956: source and mapping review record

Status: draft. Prepared on 2026-12-24; qualified normative and mapping review is pending.
This pack cannot be scored, including when development draft visibility is enabled.

## Source boundary

- **Act:** Commission Implementing Regulation (EU) 2024/2956 of 29 November 2024, OJ L, 2024/2956, 2.12.2024 (CELEX 32024R2956), with corrigendum 32024R2956R(01).
- **Captured** on 2026-12-24 from the EU Publications Office repository (`http://publications.europa.eu/resource/celex/32024R2956`, `Accept: application/xhtml+xml`):
  - `Accept-Language: spa` resolved to manifestation `504165c2-b050-11ef-acb1-01aa75ed71a1.0007.03`, SHA-256 `13ec72bbf008770a30b993d453d90b020b0d6409f5b57a814e3bd30b0e26a935`;
  - `Accept-Language: eng` resolved to manifestation `504165c2-b050-11ef-acb1-01aa75ed71a1.0006.03`, SHA-256 `164c3d0689483bfa624a0692555135016af1fdb496f7c058c321d0cdccc83f1b`.
- **Extraction:** `apps/api/devtools/eu_act.py`. Every article has the same paragraphs in both languages, and the text of each article was compared with the capture character by character, whitespace aside.
- **Requirements:** 21. One per article (`art.<n>`), one for the general instructions of Annex I (`anx1.1`) and one per template (`anx1.b0101` is template B_01.01).
- **Template layout:** each column of a template is one paragraph. It opens with the column code, and each cell follows on its own line after the official name of its table column. The repeated header row is the only text left out. Footnotes are left out
- **Titles:** the official heading and its article or annex; a full stop at the end of a heading is left out.
- **Group headings:** taken from the official title of the act or of the annex.
- **Hash:** the SHA-256 per requirement hashes `{"id", "paragraphs_es", "paragraphs_en"}` as for the other EU packs, after the corrigendum below.
- **Coverage:** `coverage.yaml` accounts for every article and annex, with the reason for each one not imported.

## Corrigenda check (2026-12-24)

- **Source of the list:** the Publications Office SPARQL endpoint lists one corrigendum, `32024R2956R(01)` (OJ L 2025/90725, 19.9.2025), in every language including Spanish and English.
- **Captured** texts: ES SHA-256 `cf3b42ce175a4109553d01f5a63d35fe0bb00dd102f4d7321048db5e85d5b7bf`, EN `14f6137244a74b120196f960d9ba2c7c0fee7140197cd20df05a75b0079bfe6c`.
- **Applied to Annex I,** each one checked to match a single place first:
  - B_05.01.0020: the list of code types, now numbered 3 to 6;
  - B_05.01.0090: the column name refers to B_05.01.0100;
  - B_06.01.0060 to B_06.01.0110 become B_06.01.0050 to B_06.01.0100;
  - B_07.01.0110: the third option is numbered 3, not 7.
- **Quotation marks:** the corrected list of B_05.01.0020 uses the marks of the rest of the annex («» in Spanish), where the corrigendum nests them inside its own quotation.

## Candidate mappings (draft1)

- **34 candidate mappings** for the 21 requirements, chosen by the subject each text names.
- **Every requirement keeps a documentary control.** None of these texts describes a setting the scanner observes, so no technical control is mapped.
- **No reviewer identity is invented;** every `reviewed_by` is null. Mappings are preparation aids, not equivalence claims.

## Form (`form.yaml`, draft2)

- **What it is:** the 15 templates as tables that can be filled in: 117 columns, their types, keys, references, conditions and option lists (`docs/specs/official-forms.md`).
- **Column and table names** are those of this act. `apps/api/tests/test_official_forms.py` compares them with `requirements.yaml`.
- **Codes, keys, checks and file format** come from the four documents of the European Banking Authority listed in `form.yaml` with their address and SHA-256, captured on 2026-12-24.
- **Where the act and the EBA data model differ,** the EBA's reporting FAQ of 28 March 2025 (questions 59 to 65) is followed: "Not Applicable" where there is no branch, and the provider's own code as recipient at rank 1.
- **Option names:** Spanish and English from Annex I and Annexes II to IV of the act. Licensed activities are in English only, as the EBA publishes them. Countries and currencies are stored as codes.
- **Compared with worked examples:** the two examples of the CNMV's 2026 help package go through the definition and come back equal, except two dates that the examples write in an invalid form and one optional column they fill with "Not applicable".
- **Not checked:** no package has been sent to the EBA or to a competent authority.
