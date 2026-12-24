# Framework preparation inventory

Observed on 2026-11-13. These are the six frameworks in the product's planned initial order,
not a claim that every organization needs every certification or that all regimes are certifications.

| Pack | Actual content | Preparation controls | Assessments enabled |
| --- | --- | --- | --- |
| ENS | 73 Annex II measures; 78 candidate mappings; qualified review pending | 26 shared guides, including six technical examples | No |
| NIS2 | 23 requirements from Art. 20, 21(1)-(4) and 23(1)-(4), official ES and EN; 37 candidate mappings; coverage ledger for all 46 articles and 3 annexes; national measures notified by the 27 Member States as context (none for Spain on 2026-11-24, unsigned); Spanish transposing law and Implementing Regulation (EU) 2024/2690 pending | 21 guides (preparation and mapped) | No |
| ISO/IEC 27001:2022 | Reference pack: 123 identifiers (30 of clauses 4 to 10, 93 of Annex A) with Atesta guides, ES and EN; 220 candidate mappings; no ISO text | 44 guides (mapped) | No |
| GDPR Articles 32 to 34 | 14 requirements, official ES and EN (Art. 32 except para. 3, 33, 34(1)-(3)); 26 candidate mappings; coverage ledger for all 99 articles; LOPDGDD not imported | 19 guides (preparation and mapped) | No |
| DORA | 22 requirements, one per article (Art. 5-14, 16-19, 23-30), official ES and EN; 66 candidate mappings; coverage ledger for all 64 articles; seven technical standards in their own packs (`docs/specs/dora-technical-standards.md`) | 21 guides (preparation and mapped) | No |
| SOC 2 | Reference pack: 61 criterion identifiers with Atesta guides, ES and EN; 133 candidate mappings; no AICPA text | 43 guides (mapped) | No |

The 26 common guides consist of 20 documentary reviews and six technical configuration
examples. They are shared, not multiplied by framework. A preparation reference is not a
normative mapping. ENS, NIS2, GDPR (Art. 32 to 34) and DORA contain requirement-to-control candidates, all
unreviewed, and a coverage ledger of their source (`coverage.yaml`). Framework-specific scope, applicability, limitations and sources are in pack.yaml.

## How to use a template

1. Establish jurisdiction, entity/system scope and the applicable version with the responsible
   reviewer. Do not infer applicability from company size, cloud provider or a sales request alone.
2. Inventory existing evidence and settings against suggested preparation topics. Record
   missing evidence, failed observations and unassessed areas separately; none means approval.
3. Use each guide's prerequisites, configuration/review steps, evidence and verification.
   Customer-system changes happen outside Atesta under the system owner's change process.
4. Obtain authoritative, appropriately licensed requirement text; add reviewed applicability
   and mappings. No ISO/AICPA criteria are reconstructed from memory or copied without rights.
5. Complete real collection, documentary review and catalog release gates before enabling scores.

No evidence-upload, assignment, exception approval, legal assessment or remediation execution
workflow is implemented by these templates. The dashboard exposes preparation content and
missing work; those actions remain separate product tasks.
