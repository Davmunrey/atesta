# Spec: business continuity

- Issue: #600. Builds on `supplier-register.md`, `internal-audits.md`, `auditor-dossier.md`,
  `management-report.md` and `notifications.md`.
- Status: built

## Problem

An audit asks what happens when a service stops: how much it hurts as time passes, how fast it
must come back, how much data may be lost, what the plan is, and whether anyone has tried it. Atesta
has only the documentary control. The impact analysis, the plan and the tests live in separate
files, and nobody is told when a test is due.

Requirements that ask for it, all mapped to the common control `ctl.continuity_restore`:

- **ENS (RD 311/2022, Anexo II):** op.cont.1 to op.cont.4 and mp.info.6.
- **NIS2:** Article 21(2)(c), with points 4.1 and 4.2 of Implementing Regulation (EU) 2024/2690.
- **DORA:** Articles 11 and 12.
- **ISO/IEC 27001:2022:** A.5.29, A.5.30 and A.8.13.

One generic model (rule 9): no table, column or code path names a framework.

**What Atesta never does:**
- propose an impact, an objective or the outcome of a test (ADR-005). It records what a person
  states, and compares the times measured with the objectives as a fact;
- run a test, restore anything or open the links the organization records.

## Acceptance criteria

**Services: impact and plan**
- [x] **Record and change (contributors and admins):**
  - the service and what it does;
  - the impact of an interruption after 4 hours, 1 day, 3 days and 1 week: none, low, moderate or
    severe. It never falls as time passes;
  - the longest interruption it tolerates, the recovery time objective (RTO), not longer than that,
    and the recovery point objective (RPO, the data that may be lost). In minutes, up to a year;
  - what it depends on;
  - the plan: who leads it, what is done and with which alternate means, and an optional HTTPS link
    to the document. A link that carries a credential is refused (rule 2, #256);
  - how often the plan is reviewed and how often it is tested, from 1 to 36 months;
  - optionally, the date the service ended, not in the future.
- [x] A change names the version the form was opened on: if someone changed the service meanwhile, it
  is refused (409) and nothing is overwritten. The plan keeps the lines it was typed in.
- [x] **History:** every change is a new version, listed with what changed. Saving without a change
  records nothing.
- [x] **Ended services** stay in the register, raise nothing that falls due, and take no approval or
  test (409 `compliance.continuity_ended`) until the end date is removed.

**Approval**
- [x] **Approve (admins):** who approved the analysis and the plan, and when, not in the future. The
  request names the version it approves: if someone changed it meanwhile, it is refused (409
  `compliance.continuity_changed`).
- [x] A periodic review with no changes is another approval of the same version.
- [x] A later change of the analysis or the plan asks for a new approval. The earlier one stays.
  Changing only the periods or the end date does not.
- [x] The next review is the date of the latest valid approval plus the review period.

**Tests**
- [x] **Record (contributors and admins):** the date, not in the future; the kind (restore of a
  backup, switch to alternate means, or desk exercise); what was tried; the outcome the person
  chooses (worked, worked with problems, failed); the recovery time and the data loss measured,
  required for a restore or a switch and optional for a desk exercise; and what has to improve,
  required unless it worked. Tests are append-only.
- [x] Each test keeps the version in force on its date, also when it is recorded late (the first one
  if the service was recorded later). The page and the evidence use the objectives of that version.
- [x] The next test is the date of the latest test plus the test period. An older test recorded late
  does not move it.

**Evidence**
- [x] An approval and a test each write a statement on `ctl.continuity_restore`, in the language
  of the person who records it.

**What falls due**
- [x] `GET /orgs/{org}/routines/due` adds, for services that have not ended:
  - `continuity_unapproved`: the analysis or the plan changed, or was never approved;
  - `continuity_review`: next review within 30 days, or past, when the approval is valid;
  - `continuity_untested`: approved and never tested;
  - `continuity_test`: next test within 30 days, or past.
- [x] The same items show in "Ahora" and in the monthly report, which also counts the tests recorded
  in the month. API keys and the MCP server read them through `list_due`.
- [x] The daily digest and the weekly summary count reviews and tests.
- [x] The auditor dossier lists the services that have not ended with their objectives, approval and
  last test, and counts what is pending.
- [x] The register, its summary on the home and each service ask for action while the last test
  failed or had problems, until a later test works (#673).

**Everywhere**
- [x] Every table has RLS on `organization_id`; another organization's service is 404.
- [x] Audit events: `continuity.created`, `continuity.updated`, `continuity.approved` and
  `continuity.tested`. They carry no name or free text.
- [x] The page follows the records-page pattern (DESIGN.md), and "Registros" has a continuity row.
- [x] Every text in Spanish and English.

## Out of scope

- Linking a service to the assets of the risk analysis (#558) or to a supplier: a later issue, once
  both registers are in `main`. What it depends on is text for now.
- Turning a test's improvements into corrective actions automatically.
- Reading the results of backup jobs. Tools send them as evidence through the ingestion API.
- Writing services or tests through API keys or the MCP server.

## Design notes

Module `compliance`, file `continuity.py`. Four append-only tenant tables: `continuity_services`
(identity), `continuity_service_versions`, `continuity_approvals` and
`continuity_tests`. Changes to one service run one at a time, under an advisory lock.

## Test plan

- **Postgres:** roles, isolation, history, refused input, approval of a version that changed, ended
  services, the latest test by its date, evidence, what falls due, the digest, the dossier and the
  report.
- **Web unit:** the sentence, the list, the detail page, objectives met or missed, the forms, the
  durations, ES and EN.
- **e2e:** record a service, approve it and record a test, with axe at 375 and 1280 pixels.
