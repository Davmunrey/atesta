# Spec: European frameworks

- Issues: #819, and #879 for the second wave.
- Builds on: `content-model-v2.md`, `reference-packs.md`, ADR-011, rules 9 and 10
- Status: built, every pack a draft. The owner asked for it on 2026-12-25; that request replaces the
  "3+ customers asking" rule of `catalog/README.md` for these packs.

## Problem

A European software company that prepares ISO/IEC 27001 or SOC 2 is asked for more by its customers and by
the law: all of the GDPR and not only its security articles, the Cyber Resilience Act if it sells software, the AI
Act if it offers or uses AI, and the ISO standards on privacy, cloud and AI. The catalog had none of these, and its
GDPR pack stopped at Articles 32 to 34.

## What is added

| Pack | Content | Requirements |
| --- | --- | --- |
| `gdpr_art32` (now "GDPR") | Every article that binds a controller or a processor, official text | 50 |
| `eu_cra` | Cyber Resilience Act: Annex I point by point, and the duties of each role, official text | 36 |
| `eu_ai_act` | AI Act as amended in July 2026, official text | 36 |
| `nist_csf_2` | NIST CSF 2.0, the 106 subcategories, official text | 106 |
| `iso27701_2025` | Privacy management, identifiers and Grulla's guides | 108 |
| `iso42001_2023` | AI management, identifiers and Grulla's guides | 70 |
| `iso27017_2026` | Cloud security, identifiers and Grulla's guides | 37 |
| `iso27018_2025` | Personal data in the public cloud, identifiers and Grulla's guides | 25 |

### Second wave (#879)

| Pack | Content | Requirements |
| --- | --- | --- |
| `uk_cyber_essentials` | Cyber Essentials v3.3, the five technical controls, official text in English beside Grulla's guides | 30 |
| `vda_isa_2027` | The catalogue TISAX assessments use from 1 January 2027, official text in English beside Grulla's guides | 77 |

The licence of each source decided the wave (read on 2026-12-26):

| Source | Terms | Decision |
| --- | --- | --- |
| Cyber Essentials | Open Government Licence v3.0 | In, with its text |
| VDA ISA | CC BY-ND 4.0 with special terms | In, quoted unchanged |
| C5 of the BSI | [Non-commercial use only](https://www.bsi.bund.de/EN/Service/Nutzungsbedingungen/nutzungsbedingungen_node.html); any other needs its consent | Out until the BSI consents |
| CIS Controls, CSA Cloud Controls Matrix, ISO 9001 | Not read | Out |

## Acceptance criteria

**Content**
- [x] Official text is copied from its source in Spanish and English, with the hash of the capture in `SOURCES.md`.
- [x] An act that was amended or corrected in an imported article is read from its consolidated text.
- [x] An ISO standard keeps identifiers only. Titles and guides are Grulla's, in both languages, and end with the evidence
  to gather. No title equals the standard's.
- [x] `coverage.yaml` accounts for the whole source, with a reason for each unit left out.
- [x] Every requirement keeps a documentary control. No new mapping is reviewed and no pack can be scored.
- [x] The 14 requirements of the GDPR that existed keep their id, text and mappings, the signed ones included.

**Common controls**
- [x] Two documentary controls are added because no existing guide covers their subject: `ai_governance` and
  `product_conformity`.

**Guided start**
- [x] Someone who sells software or connected devices is shown the Cyber Resilience Act; someone who offers or uses AI, the AI
  Act. Whoever says a customer asked for one of the ISO standards or the NIST framework is shown it.
- [x] Each proposal names the official source, and none says that a law applies.

**Text published only in English (#879)**
- [x] A requirement can carry Grulla's guide in both languages beside the official English text and its hash. The page
  shows both, each one labelled, and the measure API returns both.
- [x] The licence of a text is on its pack, on the page of the framework and in the measure API, with its attribution.
- [x] No logo is used and nothing suggests an endorsement.

**No code for a framework**
- [x] The packs need no table, migration or code path in the product (rule 9). Only the reader of official texts, a
  development tool, learns the markup of consolidated acts.

## Out of scope

- Reviewing or releasing any pack, and scoring.
- The reporting time limits of the Cyber Resilience Act (Article 14) and the AI Act (Article 73) in the incident register:
  `incident-situations.md`.
- Classifying a product or an AI system: a person decides, with the official text at hand.
- CIS Controls, C5, the CSA Cloud Controls Matrix and ISO 9001: each has its own licence. They come on demand.
- The maturity level that a TISAX assessment asks for, and the questionnaire of the Cyber Essentials bodies.
- A page for each new framework on the public site.

## Risks

- **A new framework looks like more work than it is.** Most mappings point to controls that ISO/IEC 27001 already uses, so
  evidence recorded once serves the new framework too.
- **ISO identifiers were read in samples and public lists,** not in a licensed copy. Each `SOURCES.md` says which.
- **Consolidated texts are not the authentic ones.** `SOURCES.md` names the acts they merge.

## Test plan

- **Content:** the units of each source, quotes in both languages, exact identifier sets, a documentary control per
  requirement, no reviewer on a new mapping.
- **Reader:** a consolidated article keeps numbers, letters and nested points and drops the editorial marks; a table row with
  more cells than its header is read whole.
- **Guided start:** the loader accepts the new rules, and the copy test covers them.
- **Rendered app:** a requirement with official text and one with a guide, at 1280 and 375 pixels and in dark mode.
