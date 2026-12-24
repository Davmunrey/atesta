# DORA RTS (EU) 2024/1773: source and mapping review record

Status: draft. Prepared on 2026-12-24; qualified normative and mapping review is pending.
This pack cannot be scored, including when development draft visibility is enabled.

## Source boundary

- **Act:** Commission Delegated Regulation (EU) 2024/1773 of 13 March 2024, OJ L, 2024/1773, 25.6.2024 (CELEX 32024R1773).
- **Captured** on 2026-12-24 from the EU Publications Office repository (`http://publications.europa.eu/resource/celex/32024R1773`, `Accept: application/xhtml+xml`):
  - `Accept-Language: spa` resolved to manifestation `67edcd9e-328d-11ef-a61b-01aa75ed71a1.0007.03`, SHA-256 `a77019b4092e7ef267a0b337fc0a557e069fcd236febae5a2fa1a5af9b8a9d07`;
  - `Accept-Language: eng` resolved to manifestation `67edcd9e-328d-11ef-a61b-01aa75ed71a1.0006.03`, SHA-256 `a0b6ea1a8b7ceedcd18a80524187b58ba2c1764be0ef4d20c48c5818b0ff7072`.
- **Extraction:** `apps/api/devtools/eu_act.py`. Every article has the same paragraphs in both languages, and the text of each article was compared with the capture character by character, whitespace aside.
- **Requirements:** 10. One per article, ids `art.<n>`.
- **Titles:** the official heading and its article or annex; a full stop at the end of a heading is left out.
- **Group headings:** taken from the official title of the act or of the annex.
- **Hash:** the SHA-256 per requirement hashes `{"id", "paragraphs_es", "paragraphs_en"}` as for the other EU packs.
- **Coverage:** `coverage.yaml` accounts for every article, with the reason for each one not imported.

## Corrigenda check (2026-12-24)

The Publications Office SPARQL endpoint lists no corrigendum of this act.

## Candidate mappings (draft1)

- **22 candidate mappings** for the 10 requirements, chosen by the subject each text names.
- **Every requirement keeps a documentary control.** None of these texts describes a setting the scanner observes, so no technical control is mapped.
- **No reviewer identity is invented;** every `reviewed_by` is null. Mappings are preparation aids, not equivalence claims.
