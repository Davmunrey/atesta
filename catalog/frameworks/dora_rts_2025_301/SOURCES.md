# DORA RTS (EU) 2025/301: source and mapping review record

Status: draft. Prepared on 2026-12-24; qualified normative and mapping review is pending.
This pack cannot be scored, including when development draft visibility is enabled.

## Source boundary

- **Act:** Commission Delegated Regulation (EU) 2025/301 of 23 October 2024, OJ L, 2025/301, 20.2.2025 (CELEX 32025R0301).
- **Captured** on 2026-12-24 from the EU Publications Office repository (`http://publications.europa.eu/resource/celex/32025R0301`, `Accept: application/xhtml+xml`):
  - `Accept-Language: spa` resolved to manifestation `36795cde-ef2b-11ef-981b-01aa75ed71a1.0007.03`, SHA-256 `190fbfbec28bccbda18e681e4e5f77cdda60da0146a1d350b7a9aa967e0b8cf2`;
  - `Accept-Language: eng` resolved to manifestation `36795cde-ef2b-11ef-981b-01aa75ed71a1.0006.03`, SHA-256 `052c6f97988fc7e0753c2fc64d7b9aa985b3aab309e4e6d7bfc54f11c4b83554`.
- **Extraction:** `apps/api/devtools/eu_act.py`. Every article has the same paragraphs in both languages, and the text of each article was compared with the capture character by character, whitespace aside.
- **Requirements:** 6. One per article, ids `art.<n>`. The English heading of Article 4 reads "Article Specific information…", as published.
- **Titles:** the official heading and its article or annex; a full stop at the end of a heading is left out.
- **Group headings:** taken from the official title of the act or of the annex.
- **Hash:** the SHA-256 per requirement hashes `{"id", "paragraphs_es", "paragraphs_en"}` as for the other EU packs.
- **Coverage:** `coverage.yaml` accounts for every article, with the reason for each one not imported.

## Corrigenda check (2026-12-24)

The Publications Office SPARQL endpoint lists one corrigendum, `32025R0301R(01)`, in French only. **None corrects the Spanish or English text.**

## Candidate mappings (draft1)

- **8 candidate mappings** for the 6 requirements, chosen by the subject each text names.
- **Every requirement keeps a documentary control.** None of these texts describes a setting the scanner observes, so no technical control is mapped.
- **No reviewer identity is invented;** every `reviewed_by` is null. Mappings are preparation aids, not equivalence claims.
