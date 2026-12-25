# Spec: DORA technical standards

- Issues: #561 (official text without repeated points), #562 (ICT supplier contracts, subcontracting
  and register of information), #563 (major incident reports), #564 (threat-led penetration testing)
- Builds on: `content-model-v2.md`, `reference-packs.md`, ADR-011, rules 9 and 10
- Status: built. Its issues are closed and the code is in `main` (2026-12-25; the criteria below were
  not checked again one by one).

## Problem

DORA leaves much of its detail to technical standards. The catalog had one of them, Delegated
Regulation (EU) 2024/1774. A financial entity preparing Articles 19, 26 and 28 to 30 found the
article but not what a report, a contract, the register of information or a test must contain.

The reader of official texts also printed nested points twice, so 25 requirements of DORA, its
first technical standard and NIS2 did not match the Official Journal.

## Which acts

The Publications Office lists twelve acts based on Regulation (EU) 2022/2554 (SPARQL query on
`cdm:resource_legal_based_on_resource_legal`, 2026-12-24).

| Act | Subject | In the catalog |
| --- | --- | --- |
| 2024/1772 | Incident classification | Articles 1 to 9 are incident criteria of the `dora` pack |
| 2024/1773 | Policy on ICT supplier contracts | `dora_rts_2024_1773` |
| 2024/1774 | ICT risk management | `dora_rts_2024_1774` |
| 2024/2956 | Register of information | `dora_its_2024_2956` |
| 2025/301 | Content and time limits of incident reports | `dora_rts_2025_301` |
| 2025/302 | Incident report templates | `dora_its_2025_302` |
| 2025/532 | Subcontracting | `dora_rts_2025_532` |
| 2025/1190 | Threat-led penetration testing | `dora_rts_2025_1190` |
| 2024/1502, 2024/1505, 2025/295, 2025/420 | Designation, fees and oversight of critical ICT providers | Not imported: they bind those providers, the overseers and the authorities |

## Acceptance criteria

**Official text (#561)**
- [ ] Every point and subpoint appears once, in the Journal's order. The signature and the annexes
      are not part of the last article.
- [ ] The catalog has no official text that repeats the points that follow it.
- [ ] The three affected packs keep their requirement ids, mappings and signatures; the texts, their
      hashes and the pack versions change.

**Packs (#562, #563, #564)**
- [ ] One draft pack per act, with assessments disabled and the official text in Spanish and English.
- [ ] An article is one requirement. An annex that says how to fill in a template or what a
      document must contain is one requirement per template, report stage or document.
- [ ] In a template, each field is one paragraph and each cell follows the name of its column.
- [ ] Corrigenda in Spanish or English are applied and tested: `32024R2956R(01)` and
      `32025R1190R(02)`.
- [ ] `coverage.yaml` accounts for every article and annex. Provisions addressed to authorities,
      definitions and entry into force are excluded with their reason.
- [ ] Every requirement maps to at least one documentary control, and no mapping is reviewed.

**Common control (#564)**
- [ ] `ctl.security_testing`, documentary, covers the scope, independence, execution and follow-up
      of security tests. It is also mapped to DORA Articles 24 to 27.

## Out of scope

- Filling in, validating or exporting the incident report templates. The register's are in `official-forms.md` and the incident reports' in `incident-reports.md`.
- Article 10 of 2024/1772 (significant cyber threats): the incident form has no threat record. Its notification can be prepared since `incident-reports.md`.
- Reviewing or releasing any pack, and scoring (a qualified person and the owner decide).

## Design notes

No code path knows these packs (rule 9). `eu_act.py` gains `annexes()`, which reads the templates.
Requirement codes use `art.<n>` and `anx<n>.<n>` because the register groups by the text before the
last dot. The register templates use `anx1.b0101` for template B_01.01, whose own dot would split
them.

## Test plan

- **Reader:** nested points once and in order, annex sections, columns, spanned and empty cells.
- **Catalog:** no repeated points in any pack; the exact units of each act's ledger.
- **Content:** ids, quotes in both languages and the corrected wording of each corrigendum.
- **Product:** the packs open in the console at 1280 and 375 pixels, light and dark.
