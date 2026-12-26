# Control catalog

Grulla's core IP, framework-agnostic (ADR-011): common controls, framework packs, and the
many-to-many mappings between them. Versioned with the code; every catalog release re-indexes the
RAG corpus (ADR-010).

## Layout

```text
catalog/
  client_questions.yaml     Topics that clients' security questionnaires ask about
  plans.yaml                What each plan opens
  start.yaml                The questions of the guided start and what each answer proposes
  risk_methods/             The risk analysis method (MAGERIT) as content
  law_watch.yaml            Spanish and EU acts Grulla watches and their recorded amendments (facts only)
  by_hand/                  Services without a connector: what to upload by hand from each (manual-evidence-guides spec)
  controls/                 Common Grulla controls, one YAML per control
  frameworks/<pack>/
    pack.yaml               Framework metadata and version
    form.yaml               Optional: tables to fill in for an authority (official-forms spec)
    reports.yaml            Optional: reports to an authority, filled in by stages (incident-reports spec)
    requirements.yaml       Requirements copied from the official text
    mappings.yaml           Requirement -> control mappings
    review_notes.yaml       Grulla's case for each unsigned mapping, for the qualified reviewer
    coverage.yaml           Every unit of the source: covered by requirements or excluded with a reason
    crosswalks/<pack>.yaml  Optional: how a published guide relates this pack to another one
    SOURCES.md              Provenance: captures, hashes, normalization and limits
```

All twenty-four packs are drafts: ENS, NIS2 and its Implementing Regulation, GDPR, LOPDGDD, DORA with
seven technical standards, the Cyber Resilience Act, the EU AI Act, NIST CSF 2.0, ISO/IEC 27001, 27017, 27018,
27701 and 42001, SOC 2, Cyber Essentials and VDA ISA 2027 (TISAX). Others come on demand.

## Rules

- Requirement ids, titles and levels are copied from official sources and verified by a qualified
  reviewer before release. Never written from memory. A licensed standard keeps its identifiers
  only; its titles and guides are Grulla's own and are labelled so.
- Every mapping records `source` and `reviewed_by` (MF-06).
- Every `prowler_checks` id must exist in the pinned Prowler version (validated in CI).
- `manual: true` controls are organizational: evidence comes from documents, not scans.
- A new pack ships only with 3+ customers/deals asking and >= 60% mapping to existing controls. The owner can ask
  for one without the customers, as with the seven of 2026-12-25 (`docs/specs/european-frameworks.md`).

## Qualified review

`uv run python -m apps.api.devtools.review_pack build ens_rd311_2022 --out review.xlsx` writes the
reviewer's workbook, and `read ens_rd311_2022 review.xlsx` checks the one they return
(`docs/specs/expert-review-pack.md`). A new unsigned mapping in a pack with `review_notes.yaml`
needs its note there. Only `--write`, run on a workbook the reviewer signed, fills `reviewed_by`.

## Preparation content

See [the preparation inventory](PREPARATION.md) for the six planned frameworks.
`iso27001_2022` (123 references) and `soc2` (61 criteria) are reference packs: identifiers with
titles and guides written by Grulla, and candidate mappings. The text of both standards is
copyrighted and never stored (`docs/specs/reference-packs.md`).
`iso27017_2026`, `iso27018_2025`, `iso27701_2025` and `iso42001_2023` are reference packs too.
`uk_cyber_essentials` and `vda_isa_2027` are published only in English: each requirement has its official
English text beside Grulla's guide in both languages.
`eu_cra`, `eu_ai_act` and `nist_csf_2` hold official text in Spanish and English
(`docs/specs/european-frameworks.md`).
`nis2` contains 23 requirements from Articles 20, 21 and 23 of Directive (EU) 2022/2555 in
Spanish and English (read its `SOURCES.md`). `gdpr_art32` contains 50 requirements from
the articles of Regulation (EU) 2016/679 that bind controllers and processors, and `dora` 22 articles of Regulation (EU)
2022/2554, both in Spanish and English. The DORA technical standards that bind a financial entity
have one pack each (`docs/specs/dora-technical-standards.md`). Official EU text is captured with
`apps/api/devtools/eu_act.py`.

`ens_rd311_2022` contains the 73 Annex II measures from the official BOE publication, with
category/dimension tables and application clauses. Most of its mappings and guides are
candidates awaiting qualified review; `docs/status/dashboard-readiness.md` counts them per pack. Read the pack's `SOURCES.md` for provenance,
technical limits and missing scope. No draft is a certification or a customer assessment.

Run `uv run python -m apps.api.devtools.preview_catalog` to validate all repository packs.
The optional `--import` writes immutable drafts only to a loopback `atesta_dev` database,
using `ATESTA_MIGRATION_DATABASE_URL` and an explicit development `ATESTA_ENV`. Exact reimports
are no-ops; changed existing rows fail transactionally and require an explicit migration.
This command does not publish reviewed/released packs or update production. A hosted database is
loaded by `python -m atesta_api.ops.catalog --load` after each version's migrations (deployment
runbooks); it never releases a pack either.
Configure the optional owner-capable URL separately from the application login; the commented
example in `apps/api/.env.example` documents its shape. Validation without `--import` needs no
database credentials. `uv run --env-file apps/api/.env python -m apps.api.devtools.preview_catalog --import`
loads local settings explicitly; it does not infer the migration URL from the application URL.

Preview packs set `assessment_enabled: false`: they remain visible with the existing local
draft flag but cannot receive scan scores. Candidate technical mappings retain documentary
review. Preparation controls do not establish equivalence to a normative requirement.
