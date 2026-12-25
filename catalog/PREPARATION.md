# Framework preparation inventory

Counted on 2026-12-25. These are the six frameworks of the product's planned initial order,
not a claim that every organization needs every certification or that all regimes are certifications.
The [readiness inventory](../docs/status/dashboard-readiness.md#framework-packs) lists every pack with its
version and what it lacks; a test keeps its counts equal to the catalog.

| Pack | Content | Mappings (reviewed) | Common controls they use |
| --- | --- | --- | --- |
| ENS | 73 Annex II measures, official Spanish | 106 (9) | 42 |
| NIS2 | 23 requirements from Art. 20, 21(1)-(4) and 23(1)-(4), official Spanish and English; the national measures notified by the 27 Member States as context (none for Spain on 2026-11-24, unsigned). The Implementing Regulation (EU) 2024/2690 has its own pack | 51 (3) | 32 |
| ISO/IEC 27001:2022 | Reference pack: 123 identifiers (30 of clauses 4 to 10, 93 of Annex A) with Grulla guides; no ISO text | 220 (0) | 44 |
| GDPR Articles 32 to 34 | 14 requirements, official Spanish and English (Art. 32 except para. 3, 33, 34(1)-(3)). The LOPDGDD has its own pack | 39 (3) | 30 |
| DORA | 22 requirements, one per article (Art. 5-14, 16-19, 23-30), official Spanish and English; seven technical standards in their own packs (`docs/specs/dora-technical-standards.md`) | 66 (4) | 37 |
| SOC 2 | Reference pack: 61 criterion identifiers with Grulla guides; no AICPA text | 133 (0) | 43 |

No pack has assessments enabled for scoring. The 47 common controls, 24 documentary and 23 technical, are
shared, not multiplied by framework. A preparation reference is not a normative mapping. Each pack's
scope, applicability, limitations and sources are in its `pack.yaml`, and the coverage of its source in
`coverage.yaml`.

## How to use a template

1. Establish jurisdiction, entity/system scope and the applicable version with the responsible
   reviewer. Do not infer applicability from company size, cloud provider or a sales request alone.
2. Inventory existing evidence and settings against suggested preparation topics. Record
   missing evidence, failed observations and unassessed areas separately; none means approval.
3. Use each guide's prerequisites, configuration/review steps, evidence and verification.
   Customer-system changes happen outside Grulla under the system owner's change process.
4. Obtain authoritative, appropriately licensed requirement text; add reviewed applicability
   and mappings. No ISO/AICPA criteria are reconstructed from memory or copied without rights.
5. Complete real collection, documentary review and catalog release gates before enabling scores.

These templates record nothing by themselves. The evidence, owners, reviews and corrective actions of
each measure are kept in the framework's register (`docs/specs/requirement-register.md`). Grulla makes no
legal assessment and changes nothing in a customer's systems.
