# DORA RTS (EU) 2025/532: source and mapping review record

Status: draft. Prepared on 2026-12-24; qualified normative and mapping review is pending.
This pack cannot be scored, including when development draft visibility is enabled.

## Source boundary

- **Act:** Commission Delegated Regulation (EU) 2025/532 of 24 March 2025, OJ L, 2025/532, 2.7.2025 (CELEX 32025R0532).
- **Captured** on 2026-12-24 from the EU Publications Office repository (`http://publications.europa.eu/resource/celex/32025R0532`, `Accept: application/xhtml+xml`):
  - `Accept-Language: spa` resolved to manifestation `931c24dd-570a-11f0-a9d0-01aa75ed71a1.0007.03`, SHA-256 `69cbf92c5870ff3f50193ca31da2127cdf823a1d9da62198897ca28a35ddba81`;
  - `Accept-Language: eng` resolved to manifestation `931c24dd-570a-11f0-a9d0-01aa75ed71a1.0006.03`, SHA-256 `69b233ed441b06a268219635f8d53af8370261f5c39d47f47c965825442345d2`.
- **Extraction:** `apps/api/devtools/eu_act.py`. Every article has the same paragraphs in both languages, and the text of each article was compared with the capture character by character, whitespace aside.
- **Requirements:** 6. One per article, ids `art.<n>`.
- **Titles:** the official heading and its article or annex; a full stop at the end of a heading is left out.
- **Group headings:** taken from the official title of the act or of the annex.
- **Hash:** the SHA-256 per requirement hashes `{"id", "paragraphs_es", "paragraphs_en"}` as for the other EU packs.
- **Coverage:** `coverage.yaml` accounts for every article, with the reason for each one not imported.

## Corrigenda check (2026-12-24)

The Publications Office SPARQL endpoint lists no corrigendum of this act.

## Candidate mappings (draft1)

- **13 candidate mappings** for the 6 requirements, chosen by the subject each text names.
- **Every requirement keeps a documentary control.** None of these texts describes a setting the scanner observes, so no technical control is mapped.
- **No reviewer identity is invented;** every `reviewed_by` is null. Mappings are preparation aids, not equivalence claims.
