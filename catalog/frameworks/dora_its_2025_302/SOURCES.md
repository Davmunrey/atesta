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
