# DORA RTS (EU) 2025/1190: source and mapping review record

Status: draft. Prepared on 2026-12-24; qualified normative and mapping review is pending.
This pack cannot be scored, including when development draft visibility is enabled.

## Source boundary

- **Act:** Commission Delegated Regulation (EU) 2025/1190 of 13 February 2025, OJ L, 2025/1190, 18.6.2025 (CELEX 32025R1190), with corrigendum 32025R1190R(02).
- **Captured** on 2026-12-24 from the EU Publications Office repository (`http://publications.europa.eu/resource/celex/32025R1190`, `Accept: application/xhtml+xml`):
  - `Accept-Language: spa` resolved to manifestation `34cef789-4bdd-11f0-85ba-01aa75ed71a1.0007.03`, SHA-256 `b18cf8549018073f15b5369f8738b58d7aac2bed3b198a26d5b8f4f9b5d8d6e8`;
  - `Accept-Language: eng` resolved to manifestation `34cef789-4bdd-11f0-85ba-01aa75ed71a1.0006.03`, SHA-256 `cb0476668f958be5565c3bd7e14a5f3f24d3b049497f021cfa5884d030bbd6b2`.
- **Extraction:** `apps/api/devtools/eu_act.py`. Every article has the same paragraphs in both languages, and the text of each article was compared with the capture character by character, whitespace aside.
- **Requirements:** 18. One per article (`art.<n>`) and one per annex (`anx.1` to `anx.7`).
- **Annex I** is a table: each item is one paragraph, and its cell follows on its own line after the official name of its table column
- **Titles:** the official heading and its article or annex; a full stop at the end of a heading is left out.
- **Group headings:** taken from the official title of the act or of the annex; "Anexos I a VII" is Atesta's.
- **Hash:** the SHA-256 per requirement hashes `{"id", "paragraphs_es", "paragraphs_en"}` as for the other EU packs, after the corrigendum below.
- **Coverage:** `coverage.yaml` accounts for every article and annex, with the reason for each one not imported.

## Corrigenda check (2026-12-24)

- **Source of the list:** the Publications Office SPARQL endpoint lists two corrigenda:
  - `32025R1190R(01)`, German only;
  - `32025R1190R(02)` (OJ L 2026/91002, 26.11.2026), in every language including Spanish and English.
- **Captured** texts of R(02): ES SHA-256 `ea1f586c6d5f30470fd92dae866de4df8a3f8af9316b50694fa0ba9899a61eb7`, EN `98a0d7ef2d2c32076cce6a3ddab14e20488f3b6a51cf8c61a280a5de0e67fef2`.
- **Applied:** Article 7(1), point (f)(iv), now says "a provider that simultaneously performs blue team tasks" / "un proveedor que realice simultáneamente tareas de equipo azul", instead of a threat intelligence provider. The earlier wording was checked to appear once in each language.
- **Not applicable here:** its other corrections are to recitals, Articles 1 and 2 and Annex VIII, which are not imported.

## Candidate mappings (draft1)

- **37 candidate mappings** for the 18 requirements, chosen by the subject each text names.
- **Every requirement keeps a documentary control.** None of these texts describes a setting the scanner observes, so no technical control is mapped.
- **No reviewer identity is invented;** every `reviewed_by` is null. Mappings are preparation aids, not equivalence claims.
