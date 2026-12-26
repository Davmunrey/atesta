# GDPR source and mapping review record

Status: draft. Articles 32 to 34 were prepared on 2026-11-23 and the rest on 2026-12-25; qualified review is pending.
This pack cannot be scored, including when development draft visibility is enabled. Its id is still
`gdpr_art32`, from when it held those articles only: records already made point to it.

## Source boundary

- **Act:** Regulation (EU) 2016/679 (GDPR), Official Journal L 119, 4.5.2016, p. 1, CELEX `32016R0679`.
- **Captured** from the EU Publications Office repository (`http://publications.europa.eu/resource/celex/<CELEX>`, `Accept: application/xhtml+xml`):
  - **Articles 32 to 34:** the Journal's text, on 2026-11-23.
    - Spanish: manifestation `3e485e15-11bd-11e6-ba9a-01aa75ed71a1.0023.03`, SHA-256 `7e6f4309e448e2532be3fd9464f3de7929a0e25b5c4c53239b320669b9bce33b`;
    - English: manifestation `3e485e15-11bd-11e6-ba9a-01aa75ed71a1.0006.03`, SHA-256 `962539af03738bf552319ff4ce42d69e5f95a576307c4dfed7bf87e81b646b9d`.
  - **Every other article:** the consolidated text `02016R0679-20160504`, on 2026-12-25. Its Spanish corrigenda change the wording of several articles imported here, so the Journal's first text would be wrong.
    - Spanish SHA-256 `a23521b339f218febb2d6d0c1c5178433b4f3aad13c7cc3a8ad89df881ff3d40`;
    - English SHA-256 `a681ff22f32f125749af6e96947224369efc132edb8a95b12637e357df1056de`.
- **Corrigenda:**
  - The consolidated version merges OJ L 127, 23.5.2018 (both languages) and OJ L 74, 4.3.2021 (Spanish). It lists no amendment.
  - No correction marker falls inside Articles 32 to 34, whose consolidated wording equals the Journal's apart from whitespace.
  - A consolidated text is published for reference; the authentic texts are the acts it merges.
- **Extraction and titles:**
  - **Extractor:** `apps/api/devtools/eu_act.py`, with `--consolidated` for the consolidated text. It normalizes whitespace and drops the editorial marks of the consolidation.
  - **Pairing:** every imported article has the same number of paragraphs in Spanish and English.
  - **Titles:** the points of Article 32(1) use their own text, without the letter and the closing punctuation, first letter capitalized. Every other requirement uses the official article title, plus its reference in Articles 32 to 34.
  - **Lead-ins:** each point of 32(1) carries the paragraph's lead-in; 33(3) and 34(3) carry their points.
  - **Hashes:** the hash per requirement follows the NIS2 rule (`catalog/frameworks/nis2/SOURCES.md`).
- **Imported:** 50 requirements.
  - One requirement per article: 5 to 11 (principles), 12 to 22 (rights), 24 to 31 (general obligations), 35 and 36 (impact assessment), 37 to 39 (data protection officer), 44 to 46, 48 and 49 (transfers).
  - Article 32(1), with each point (a) to (d) as its own requirement, and Article 32(2) and (4); Article 33(1) to (5); Article 34(1) to (3).
- **Excluded:** `coverage.yaml` accounts for all 99 articles; every unit not imported carries its reason in Spanish and English. Among them:
  - Article 23 speaks to the legislator, and Article 47 (binding corporate rules) to groups that ask an authority to approve theirs.
  - Article 32(3): adherence to a code of conduct or certification is an element to demonstrate compliance, not a duty.
  - Article 34(4) is a power of the supervisory authority.
- **Not imported:** national law. The security provisions of the Spanish LOPDGDD have their own pack; a reviewer must check national specifications.
- **Reuse:** under Commission Decision 2011/833/EU, © European Union.

## Candidate mappings

- 109 mappings link the 50 requirements to common controls. The 39 that existed for Articles 32 to 34 are unchanged, the three signed ones included.
- Each requirement keeps at least one documentary review.
- Technical observations support Article 32(1)(b) only partially.
- Every other `reviewed_by` is null.
- Mappings are preparation aids, not equivalence claims.

## Reporting clock (draft2, recorded-routines spec)

- `breach_notification`: 72 hours, from Article 33(1) ("a más tardar 72 horas después de que haya
  tenido constancia de ella" / "not later than 72 hours after having become aware of it"). It
  needs the personal-data flag. The quoted texts are the imported `official_text_es` and
  `official_text_en` of `art33.1`.
- Article 33(1) applies "where feasible" and not when the breach is unlikely to result in a risk;
  Grulla shows the clock and leaves that judgement to the organization (ADR-005).
