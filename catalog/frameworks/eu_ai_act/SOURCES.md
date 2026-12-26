# EU AI Act source and mapping review record

Status: draft. Prepared on 2026-12-25; qualified review is pending. This pack cannot be scored.

## Source boundary

- **Act:** Regulation (EU) 2024/1689, as amended by Regulation (EU) 2026/1744. Consolidated text of 27 July 2026, CELEX `02024R1689-20260727`.
- **Captured** on 2026-12-25 from the EU Publications Office (`http://publications.europa.eu/resource/celex/02024R1689-20260727`, `Accept: application/xhtml+xml`):
  - Spanish SHA-256 `6983066fd7657913f0d34d3fde51b79f53b2ceb21ce3c7acb80e51d9a79949af`;
  - English SHA-256 `5e7719f77e8a606b257dc25958ee3222c4383300a5a34270a5b850a2ce8b8715`.
- **Why the consolidated text:** the amendment changes articles imported here and their dates. A consolidated text is published for reference; the authentic texts are the acts it merges.
- **Corrigenda:** the Spanish text merges `R(01)` and `R(04)`.
- **Extraction:** `apps/api/devtools/eu_act.py --consolidated`. It normalizes whitespace and drops the editorial marks of the consolidation. Every imported article has the same number of paragraphs in Spanish and English. Hashes follow the NIS2 rule (`catalog/frameworks/nis2/SOURCES.md`).
- **Imported:** 36 requirements, one per article: those that bind providers, deployers, importers and distributors of AI systems and providers of general-purpose models.
- **Excluded:** `coverage.yaml` accounts for every article, the inserted ones included, and the fourteen annexes; every unit not imported carries its reason. The annexes are lists and contents the articles refer to, read in the official source.
- **Reuse:** under Commission Decision 2011/833/EU, © European Union.

## Dates

From Article 113 of the consolidated text; the pack's applicability note gives them. A reviewer checks them against Regulation (EU) 2026/1744.

## Limits

- Grulla does not classify an AI system, nor say whether it is high-risk or prohibited.
- The time limits of Article 73(2) to (4) are clocks in the incident register. Each case shows the official text that defines it: Article 3(49) and (61), Article 73(1) to (4). Days count as 24 hours from the recorded time. Grulla sends no report, and a person decides whether Article 73(9) or (10) narrows the duty.
- Guidelines, harmonised standards and codes of practice are not included.

## Candidate mappings

78 mappings to common controls, chosen by subject. Each requirement keeps a documentary control. Every `reviewed_by` is null.
