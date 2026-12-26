# Cyber Resilience Act source and mapping review record

Status: draft. Prepared on 2026-12-25; qualified review is pending. This pack cannot be scored.

## Source boundary

- **Act:** Regulation (EU) 2024/2847, OJ L, 2024/2847, 20.11.2024, CELEX `32024R2847`.
- **Captured** on 2026-12-25 from the EU Publications Office (`http://publications.europa.eu/resource/celex/32024R2847`, `Accept: application/xhtml+xml`):
  - Spanish SHA-256 `a5fc185c63c88c3be5697c94b36089e03ba7c6597e444dd9bb214ddba4b4c761`;
  - English SHA-256 `fe0cca4a0caec50e7cf5a91432b94a19b211f86be8584fdba56372bdcea571ed`.
- **Amendment read:** Regulation (EU) 2025/327, Article 104, OJ L, 2025/327, 5.3.2025, CELEX `32025R0327`. It replaces Articles 13(4) and 31(3) and inserts Article 32(5a), and the pack carries that wording since draft 2.
  - Captured on 2026-12-26 from the Publications Office: Spanish SHA-256 `5fdfe5ee29f2d07bc47e92fdfcaa93c597ab9050d0c70ab49b706d10e871e694`; English SHA-256 `bf331ac48264118fb0461f793123a2726da88195a11d4bccb2075fd6326909da`.
  - Only the footnote mark `(*1)` after the Regulation's name was left out of Article 32(5a).
  - It applies from 26 March 2027 (Article 105), before the Cyber Resilience Act does. No consolidated text of the Act exists yet.
- **Corrigenda read:** none changes an imported unit.
  - `R(01)`, English: the title of the Regulation.
  - `R(02)`, OJ L, 2025/90555: recitals 8 and 52 and Article 64(10).
  - `R(04)`, OJ L, 2025/90828: the number of a point in Article 67.
  - The Publications Office lists the other four, `R(03)` and `R(05)` to `R(08)`, in other languages only.
- **Extraction:** `apps/api/devtools/eu_act.py`, whitespace normalization only. Every imported unit has the same number of paragraphs in Spanish and English. Hashes follow the NIS2 rule (`catalog/frameworks/nis2/SOURCES.md`).
- **Imported:** 36 requirements. Annex I point by point (security properties in Part I, vulnerability handling in Part II); the articles that bind manufacturers, authorised representatives, importers, distributors and open-source software stewards; Annexes II, V and VII.
- **Excluded:** `coverage.yaml` accounts for the 71 articles and eight annexes; every unit not imported carries its reason. Articles 1 to 4 define which products are covered. Annexes III and IV classify products. Annex VIII holds the conformity assessment procedures.
- **Reuse:** under Commission Decision 2011/833/EU, © European Union.

## Dates

From Article 71(2): the Regulation applies from 11 December 2027, Article 14 from 11 September 2026 and Chapter IV from 11 June 2026.

## Limits

- Grulla does not say whether a product is covered, nor its class.
- The reporting time limits of Article 14(2) and (4) are clocks in the incident register. Each case shows the official text that defines it: Article 3(42), Article 14(1), (2)(c), (3) and (5). Days count as 24 hours from the recorded time. Grulla sends nothing to the single reporting platform.
- Implementing acts and harmonised standards are not included.

## Candidate mappings

72 mappings to common controls, chosen by subject. Each requirement keeps a documentary control. Every `reviewed_by` is null.
