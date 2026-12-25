# Spec: risk analysis

- Issue: #558. Builds on `recorded-routines.md` and `content-model-v2.md`.
- Status: built. Its issues are closed and the code is in `main` (2026-12-25; the criteria below were
  not checked again one by one).

## Problem

ENS op.pl.1 asks every system for a risk analysis: the most valuable assets, the most likely
threats, the safeguards and the residual risk. From category MEDIA it takes tables and a threat
catalogue (R1); in ALTA the residual risk is formally accepted (R2). NIS2 and ISO/IEC 27001 ask
for risk assessment too. Atesta has only the documentary control `ctl.risk_analysis`; the analysis
lives elsewhere, and nobody is told when it must be reviewed.

## Acceptance criteria

**Method**
- [ ] A method is content in `catalog/risk_methods/`: scales, impact and risk tables, asset types and
  threats, with sources and a reviewer. Code names no method and no framework (rule 9). An invalid
  file fails when it is read. The first method is MAGERIT v3 (`SOURCES.md` records what was read).
- [ ] `GET /orgs/{org}/risk-method` returns it, with the common controls a safeguard can name.

**Analysis**
- [ ] Contributors create an analysis with a title and a scope, empty or as a copy of an earlier one.
- [ ] **Assets** (at most 200): name, type, owner, a value per dimension (each optional) and the
  assets they depend on. A cycle is refused (422 `compliance.risk_dependency_cycle`).
- [ ] **Accumulated value:** per dimension, the highest among the asset and everything that depends
  on it, directly or not.
- [ ] **Threats** (at most 1000): one per asset and catalogue threat, with likelihood, degradation per
  dimension and safeguards. Later: residual likelihood and degradation, and a treatment (mitigate,
  avoid, share, finance or accept) with its action, person and date. Any treatment but accepting
  needs an action. Residual values may not exceed the potential ones and cover the same dimensions.
- [ ] Atesta computes impact and risk per dimension, potential and residual, and takes the worst as
  the threat's risk. A dimension with no accumulated value has no risk. Atesta never proposes a
  level (ADR-005).
- [ ] Every change is a new row: the latest revision wins and removing is a revision too.

**Acceptance of the residual risk**
- [ ] An admin records who accepted it, when, and the next review (at most 36 months later). It is
  refused while there is no threat, or while one lacks residual risk or treatment (409
  `compliance.risk_incomplete`).
- [ ] It locks the analysis (409 `compliance.risk_analysis_approved` after that) and writes an evidence
  statement on `ctl.risk_analysis` with the number of assets, threats and residual risks per level.
- [ ] The next review appears in "Ahora", the monthly report, the dossier, `GET /routines/due` (30 days
  ahead) and the daily digest, until a copy of the analysis is accepted.

**Export**
- [ ] `GET .../export.csv?lang=` gives one row per threat, with formula injection neutralised.

## Out of scope

- PILAR files: their structure is not published (`status-report-exchange.md`).
- Quantitative analysis, degrees of dependency, threat levels per profile.
- Writing an analysis through API keys or the MCP server.

## Design notes

- `atesta_core.risk` holds the arithmetic. `compliance/risk_method.py` reads the content from
  `ATESTA_CATALOG_DIR`, as billing reads `plans.yaml`: it needs no global table (ADR-012).
- Tables: `risk_analyses` (updated once, to accept), `risk_asset_revisions` and
  `risk_threat_revisions` (append-only). Writes lock the analysis row, so revisions are ordered and
  nothing is written after the acceptance.
- A change to an asset or a threat names the revision its form was opened on, and an acceptance names
  the version of the analysis on screen. If someone changed it since, the API answers 409
  `compliance.risk_analysis_changed` and saves nothing.
- An accepted analysis replaces every one it was copied from, also through drafts in between.

## Limits

- The tables' lowest degradation is 1%, so a safeguard never brings a risk to nothing.
- The method file is a candidate until a qualified person signs it. MAGERIT v3 dates from 2012.
- For R2 the method's tables are qualitative. Whether they are formal enough for a given system is
  the auditor's judgement; the page does not claim it.

## Test plan

- **Unit (core):** accumulated value over chains and diamonds, cycles, exposure.
- **Content:** complete, monotonic tables; known threats; refused invalid files.
- **Postgres:** the whole life of an analysis, refusals, roles, tenant isolation, audit events,
  evidence, due items, copy and CSV.
- **Web:** assets, threats, computed risk, acceptance; ES and EN, 1280 and 375 pixels, light and dark.
