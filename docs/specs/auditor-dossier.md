# Spec: auditor dossier

- Issues: #185, #668 (results, documents and blocked files), #812 (who and when), #813 (one person), #814 (age), #226 (expected evidence), #636 (index and order), #635 (downloads: `document-downloads.md`). Builds on `requirement-register.md`, `control-evidence-statements.md`, `recorded-routines.md`, `claims-honesty.md`.
- Status: built (2026-11-23: every acceptance criterion is implemented and covered by the tests its test plan names)

## Problem

ENS SMEs prepare for an audit by collecting evidence from many places. IT does the work; management
reads a summary and signs. The auditor wants everything ordered by requirement. Today Atesta holds
the pieces on separate pages, and assembling them by hand takes days.

## Acceptance criteria

- [ ] **One dossier per framework,** at `GET /orgs/{org}/frameworks/{key}/dossier` and a printable web
  page. Any member may read it, auditors included. Opening it records an audit event,
  `framework.dossier_viewed`.
- [ ] **Index** (issue #636): the sections and, under the evidence, the framework's groups of measures,
  each linked. It stays in view beside the document on a wide screen, lists only the sections on a
  phone, where it stays folded behind a button, and prints on the first page. In the statement of applicability, each code leads to its evidence.
- [ ] **Cover:** framework, organization and when it was generated. The framework version, the catalog
  version and the empty signature lines close the document (issue #636). The cover also states that the dossier is not a certification (claims-honesty).
- [ ] **Management summary:**
  - measures to assess, which leave out the ones the scope excludes until a person confirms them (issue #621),
    as the monthly report does; assessed, implemented, partial, not implemented and not applicable;
  - what the measures that apply rest on: a result read from a connected system, only what people or other
    tools recorded, or nothing (issue #824);
  - overdue measures;
  - the latest security officer review (date, reviewer, conclusions), and how many of the measures assessed
    were assessed by whoever recorded it (issue #813). A fact for the reader, never a verdict;
  - the state of the routines: policies to review, open access reviews past their date, trainings
    to close, and open incidents with missed reporting deadlines.

  All of these are counts and dates, never a compliance score (ADR-005).
- [ ] **Statement of applicability:** the same rows as the applicability export.
  Each state carries its icon. On a phone each measure shows its code, state and name, and one button
  shows every decision and justification; paper always prints them.
- [ ] **Evidence by requirement:** for each requirement, its common controls, with:
  - the latest scan observation of each automated control, and what the scans of the period said of it
    (issue #871, `auditor-package.md`);
  - the latest review of each manual control: its result, its date, until when it holds and the
    reasoning. An expired one says that it no longer counts (issue #668);
  - the evidence linked to each control: statements (title, date, source, text, link) and uploaded
    documents (title, date, file name, SHA-256). A file the malware scan blocked says so and does not
    count as evidence. When a control has more than the 20 newest, the dossier says how many (issue #668).

  Each measure says who assessed it and when; each review, who made it; each piece, who added it, with
  their role today (issue #812). Whoever gave no name reads as their role, never as their email: a signed
  copy cannot be taken back. A piece that a tool sent names nobody. Whoever has left the organization
  reads as "someone who is no longer in the organization": Grulla does not show their account any more
  (ADR-012). An automated result carries the date of its scan; with several connections, the oldest one.

  Requirement text stays official; nothing is paraphrased. On screen each measure is one closed row with
  how many pieces it has and the date of the latest; a link to a measure opens its row, and one button opens
  all. Above the rows, the measures recorded as implemented whose review in force says otherwise (issue #672),
  the implemented measures without evidence, as the home counts them (home-roles spec), the ones whose newest
  evidence was over a year old the day the dossier was generated (issue #814), and the ones that one
  person assessed, reviewed and proved, by the rule of the audit rehearsal's `one_person` question (issue #813).
  The year is the rehearsal's mark too, and the page says that it is Grulla's own. Paper and the downloads hold everything.
- [ ] **Expected evidence:** when the pack gives a requirement an `expected_evidence` checklist
  (requirement-register spec, issue #226), the requirement shows it in a disclosure with each
  item's guide reference and the candidate note. The printed dossier shows it open.
- [x] **Samples of the external auditor (issue #825),** once there is one: each sample's name and date, how its
  measures were picked, and which are enough, not enough or open. All of them, always: the organization cannot
  leave one out. It says that the conclusions are the auditor's and that Grulla does not verify who they are.
- [ ] **Routines:**
  - policies with their latest approval;
  - access reviews, trainings and incidents closed in the last 12 months.
- [ ] **Printing:** the web page prints cleanly to PDF from the browser. Navigation is hidden, sections
  start on new pages, and links show their address.
- [ ] **Languages:** ES and EN for every label. Official texts stay in their published language.

## Out of scope

- Server-side PDF rendering and file attachments (evidence storage needs AWS).
- Signing inside Atesta: the last section has an empty signature block, as in the applicability export.
  A copy that a third party can check is in `verifiable-dossier.md`.

## Test plan

- **Postgres:** the dossier composes the pieces of a seeded organization; counts match the register;
  another organization's evidence never appears; the audit event is written; auditors can read it.
- **Web unit:** the summary, a requirement with its evidence, ES and EN.
- **e2e:** the page at 375 and 1280 pixels, with axe.
