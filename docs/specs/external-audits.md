# Spec: the external audit, from its date to the next one

- Issue: #833. Builds on `internal-audits.md`, `audit-rehearsal.md`, `home-goals.md`,
  `work-plan.md`, `queue.md` and `governance.md`.
- Requirement ids: none
- Status: built on a branch (2026-12-25), not in `main`. The owner leaves product and design to the agents: "tú siempre
  decides" (2026-12-24).

## Problem

A certified company is audited again every year. It knows the date and little else: what the last auditor found is in a
PDF, nobody checked that the corrections worked, and the internal audit and the management review are remembered three
weeks before. Grulla knows the date of the audit and nothing about the audit itself, so between one audit and the next
it has nothing to say about it.

What a certification body looks at each year is written down. ISO/IEC 17021-1:2015, the standard those bodies follow:

- **9.6.2.2:** each surveillance audit includes internal audits and management review, the actions taken on the
  nonconformities of the previous audit, continuing operational control and any changes, among others.
- **9.4.9 and 9.4.10:** the client analyses the cause of each nonconformity and says what it corrects, within a defined
  time; the body verifies that it worked.
- **9.1.3.2 and 9.1.3.3:** surveillance in the first and second years and recertification in the third, before the
  certificate expires; at least one surveillance per calendar year, the first within 12 months.

Read in the copy published at law.resource.org on 2026-12-25. Other schemes set other periods, so none of these
periods is in the code: a person gives each date (rule 9).

## What it never does

- Say that the audit will be passed, give a percentage or call the company ready (ADR-005, `claims-honesty.md`). A step
  is done when its record says so, and the page says that it is Grulla's own list and not the auditor's.
- Decide whether a correction worked. A person checks it and says what they looked at.

## Acceptance criteria

**One register, two kinds of audit**
- [x] An audit is internal, or external: certification, surveillance or renewal. The kind is chosen when it is planned
  and does not change. An external audit names at least one framework.
- [x] The date of an external audit is the framework's audit date, everywhere it is shown (home, plan, pace). It moves
  with the audit and goes when it is cancelled or finished. While the audit stands, the date is changed in it: setting
  another one on the home is refused (409 `compliance.audit_date_in_register`) and the home links to the audit.
- [x] Finishing an external audit records who audited, the conclusion and, optionally, by when the findings must be answered, until
  when the certificate is valid, and the next audit: its kind and date. The next audit is planned at once with the same
  frameworks, scope and criteria.
- [x] An external audit writes no evidence statement: it is not the internal audit a framework asks for. The dossier
  lists internal audits only.

**Nonconformities, until they are closed**
- [x] Anyone who contributes records the cause of a nonconformity; a later one replaces it and both are kept.
- [x] When its corrective action is done, an admin checks whether it worked and says what they looked at. If it
  did not, the action opens again with that note. If it did, the nonconformity is closed. Reopening the action later
  opens the nonconformity too.
- [x] Each nonconformity reads: unanswered, being corrected, to be checked, closed, or its action was dropped. In an
  external audit it is unanswered until it has both a cause and an action. This holds for internal audits too, where
  the cause is optional.

**Preparation**, on the page of an external audit that is not finished
- [x] Steps with a date each, counted back from the audit, and done only when the records say so:

  | Step | Weeks before | Done when |
  |---|---|---|
  | Nonconformities of earlier audits | 8 | all of them are closed |
  | Internal audit | 8 | one finished since the last external audit covers each framework |
  | Risk analysis | 8 | an accepted one is in force on the day of the audit |
  | Measures | 6 | every one is assessed, and each implemented one has evidence |
  | Rehearsal | 6 | there is one since the last external audit, with nothing left to answer |
  | Management review | 4 | one is approved since the last external audit |
  | What falls due | 2 | nothing recorded is overdue or falls due before the audit |

  The weeks are Grulla's own and the page says so. An audit planned with less than ten weeks ahead gets the same
  steps closer together. The internal audit, the risk analysis and the management review are asked only when a framework
  of the audit maps a requirement to their common control (rule 9).
- [x] The internal audit, the rehearsal and the management review also reach the queue, the plan and the
  daily digest, 30 days before their date, unless the internal audit or the review is already planned before the
  external one. Whoever is in charge of the audit gets them. The other steps are already there as their own records.
- [x] **What changed** since the last external audit: the measures whose declaration is different, how many were assessed
  for the first time, and what is new in each register. With no earlier audit recorded, it covers the 12 months before the audit's
  date, or begins the day it is planned if that is sooner, and says from when.
- [x] **What there is to show** since then: how many access reviews, approvals, trainings, tests and the like were
  recorded, in how many different months, and the last one. A register the frameworks ask for with nothing recorded says so.
- [x] An external auditor sees neither the preparation (403) nor its steps.

**Between audits**
- [x] After an external audit with no next one planned, the queue asks for it.
- [x] The end of the certificate falls due like any other date.

**Everywhere**
- [x] RLS on the new table; another organization's audit is 404. People only, not API keys.
- [x] Audit events `external_audit.*`, and `internal_audit.finding_cause` and `.finding_checked`, with no title or text.

## Out of scope

- The audit plan and the sample of the auditor: `auditor-questions.md` and the dossier's own work.
- Reading the auditor's report. It is linked.
- Reminding of a period that a scheme sets: a person gives the dates.
- Several certificates of one framework with different scopes: each is its own audit, and the framework shows the soonest date.

## Design notes

- `internal_audits.kind`, fixed; `internal_audit_reports` gains `answers_due_on` and `certificate_until`. The names of the tables and
  the route stay: one register, and API clients keep working.
- `internal_audit_followups` (append-only): a cause, or a check with its result.
- `packages/core/audit_cycle.py`: the state of a nonconformity and the dates of the steps, with no I/O.
- `audit_steps.py` reads the steps; `audit_preparation.py` serves them with what changed and what there is to show.
- The audit date stays in `framework_goals`. The register writes it, so there is one date to read.

## Test plan

- **Unit:** the dates with long and short notice, and each state of a nonconformity.
- **Postgres:** kinds, roles, isolation, the date on the home, finishing with the next audit, cause and check, reopening, each step
  open and done, what changed, what there is to show, what falls due and leaves, the auditor.
- **Web unit:** the form by kind, the preparation, the states, the home's link.
- **Browser:** the whole cycle on the running product, at 1280 and 375 pixels, light and dark.
