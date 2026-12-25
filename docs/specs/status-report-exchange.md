# Spec: maturity levels and the INES status report

- Issues: #541 (incident file), #542 (maturity). Builds on `requirement-register.md` and `recorded-routines.md`.
- Status: built. Its issues are closed and the code is in `main` (2026-12-25; the criteria below were
  not checked again one by one).

## Problem

RD 311/2022 asks public bodies for a yearly security status report. They file it in INES, the CCN
platform, and ask their suppliers for the same data. INES wants a maturity level per Annex II
measure and figures about the year's incidents. Atesta holds the measures and the incidents, but
not in the form INES asks for, so people work the data out again by hand.

## What the public sources document

Read on 2026-12-24. "Documented" means that a public source gives enough to build the exchange.

| Exchange | Source | Documented? |
|---|---|---|
| Incidents into INES, XML | CCN-STIC 844, Annex III (October 2018) | Yes: elements, dates, values |
| Maturity levels and the IM and IC indices | CCN-STIC 824 (May 2020), 2.1, 7, 14.2 | Yes: scale and formulas |
| Maturity levels into INES, XML from PILAR | CCN-STIC 844 (May 2020), section 8 | No: it says the file exists, not its structure |
| PILAR project, XML import and export | CCN-STIC 470G1 (August 2014), 9.1.1 | No: menu entries only |
| MAGERIT value model, XML | MAGERIT v3, Book II, appendix 3.1 | Yes, but no source found says that PILAR or INES reads it |

Atesta builds the first two. It does not write a file "for PILAR": nothing public says what PILAR
would accept. A sample file exported by PILAR would settle that.

## Acceptance criteria

**Maturity (#542)**
- [ ] A pack may declare a `maturity_scale`: levels in order with their points (0 to 100), the
  scope axis that holds the category, the level each category requires, the compliance index the
  guide calls adequate, and the guide reference. Any pack may use it (rule 9).
- [ ] The assessment of a measure takes an optional level of that scale. A level on a pack with no
  scale, an unknown level, or a level on a measure that does not apply is refused (422
  `compliance.maturity_invalid`). Atesta never proposes a level (ADR-005).
- [ ] An API key's proposal carries no level. Confirming one keeps the level already recorded,
  unless the measure stops applying.
- [ ] `GET .../maturity` returns, for every measure, whether it applies, whether the scope requires
  it, its level, points and adjusted points, and the two indices:
  - **maturity index:** the mean of the points of the applicable measures;
  - **compliance index:** the mean, over the applicable measures that the scope requires, of
    `points × 100 / points required by the category`, capped at 100. It needs a recorded category.
- [ ] Each index says how many of its measures have a level. While any lacks one, the page says
  that the figure is partial. A measure with neither a decision nor a proposal is counted apart.
- [ ] `GET .../maturity.csv` gives the same rows in Spanish or English, for typing into INES.
  It emits `framework.maturity_exported`.

**Incident file (#541)**
- [ ] A pack may declare an `incident_exchange`: its platform, classes, impact levels, names the
  file may not carry, and the guide references.
- [ ] A contributor records the class and impact of an incident under a pack
  (`POST .../incidents/{id}/ratings`). It is an update of kind `rated`: append-only, the latest
  per framework wins. It is allowed on a closed incident, because the report is filed after the
  year ends and it changes neither the closing nor its evidence.
- [ ] `GET .../frameworks/{key}/incidents.xml?year=` returns the file. An incident belongs to the
  year in which the organization detected it.
- [ ] While an incident of the year lacks class and impact, the file is refused (409
  `compliance.incidents_unrated`): a file with fewer incidents would under-report. A name the
  annex forbids is refused too (422 `compliance.exchange_name_refused`).
- [ ] The file carries no title, note or person. The export emits `incidents.exported` with the
  year and the count.

## The file

| Element | Value |
|---|---|
| `LUCIA/@constituency` | the organization's name |
| `LUCIA/@date_start` | `<year>-01-01 01:00:00`, as in the annex's example |
| `TICKET/date_created` | when the incident was recorded in Atesta |
| `TICKET/date_starts` | when the organization detected it (`aware_at`) |
| `TICKET/date_resolved` | when it was closed; `1970-01-01 01:00:00` while open |
| `TICKET/status` | `abierto` or `resuelto` |
| `TICKET/cyber_incident_classification`, `impact` | the pack's strings, verbatim |

Two choices the annex leaves open:
- **Time zone:** the file has none. Atesta writes Europe/Madrid time, because the annex's "unknown"
  date, `1970-01-01 01:00:00`, is the Unix epoch in that zone.
- **Impact text:** the annex lists "I0 – Irrelevante" to "I5 - Crítico", with two kinds of dash, and
  asks for an exact match. Atesta writes each string as printed.

## Out of scope

- Sending anything to INES or PILAR. INES shows its own preview before it saves an import.
- Maturity ranges such as L2-L3, which CCN-STIC 824 allows for a group of systems.
- Reading or writing PILAR files, until their structure is known.

## Limits

- CCN-STIC 824 (May 2020) predates RD 311/2022. The scale and formulas are applied to the 73
  measures of the current Annex II. The pack marks this content as a candidate until reviewed.
- Acceptance by the live INES platform is untested: it needs a CCN account.

## Test plan

- **Unit (core):** the indices, including CCN-STIC 824's own adjusted value (70 at category ALTA
  gives 77.78); the file's bytes for open and closed incidents, summer time and escaping.
- **Catalog:** a scale or exchange that contradicts its pack is refused; the ENS pack's values.
- **Postgres:** levels, proposals, the indices and the CSV; ratings on open and closed incidents;
  the file, both refusals, roles, tenant isolation and audit events.
- **Web:** the level in the form, partial indices, rating an incident, the download; ES and EN,
  1280 and 375 pixels, light and dark.
