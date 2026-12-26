# Spec: auditor's package

- Requirement ids: FR-10, NFR-05 (docs/prd.md)
- Issues: #871 (a period), #872 (one file). Builds on `auditor-dossier.md`, `verifiable-dossier.md`, `scanner-connectors.md` and `organization-closure.md`. Decisions: ADR-005, ADR-021
- Status: built

## Problem

An auditor who looks at a period (a SOC 2 Type 2 examination, a surveillance audit) asks whether a control held
all along. The dossier shows only its latest reading, although every scan keeps its results. And the signed copy
travels apart from the documents it lists: somebody downloads them one by one, and the auditor checks them one by
one, without knowing which are missing.

## Acceptance criteria

**A period (#871)**
- [x] The dossier covers the last 3, 6 or 12 months up to the moment it is generated. The reader chooses; 12 is the default.
- [x] **What a reading is:** a scan that evaluated at least one of the control's checks. Its result is the control's
  own rule (`atesta_core.controls`) over the latest scan of each connection at that moment, also when that
  scan is from before the period.
  - One that could not tell is not a reading: it makes the time without one longer.
  - One with nothing to look at, and one that is left to a person, are counted apart.
  - A connection that has ended counts up to its last scan, and no further.
- [x] Each automated control says: how many readings, from when to when; how many failed, and in which stretches;
  the longest time without a reading, from the first day of the period to the day of the dossier. A stretch starts at the first reading that
  failed and ends at the first that did not. The newest ten are listed, and the rest are counted.
- [x] The summary says how many controls were read in the period and how many failed at some point.
- [x] The evidence names the implemented measures with a control that failed at some point, beside the other
  points an auditor would ask about.
- [x] The page, the downloads and the verifiable copy say the same. A copy issued before has no period, and says nothing about it.
- [x] It says what was read and when. It gives no score, and no verdict on the period (ADR-005).

**One file (#872)**
- [x] `GET /orgs/{org}/frameworks/{key}/dossier/package`, for an owner or an administrator: a ZIP with
  `verifiable-copy.json`, a complete copy as `verifiable-dossier.md` describes it, and `documents/`, with each
  document that the copy lists, once.
- [x] A document passes the checks of a single download (`evidence-malware-scanning.md`). One that does not is
  left out, and so is one whose bytes were blocked in another upload; a file that is not the recorded one is an audit event, as in the export of all the files.
- [x] A document uploaded several times goes in once: the first upload that can be read.
- [x] An organization that cannot write (paused, or its trial ended) cannot issue it, as with a copy alone.
- [x] The role is checked again before each document. An outage before the first one is an answer, 503, and no copy
  is issued. The browser does not tell the page: when the copy has not joined the list in 90 seconds, the panel says so.
- [x] A request that another site starts is refused: it would issue a copy.
- [x] It counts as an issued copy: the list on the dossier, and `framework.copy_issued` with the fingerprint and how
  many documents were asked for.
- [x] `/verify` takes the ZIP as it takes the copy. It is read in the browser and never sent. The signature comes
  first; then the page says which listed documents are here, byte for byte, which are not, and which files the
  copy does not list.
- [x] A document that Grulla blocked, and somebody put back in the ZIP, is marked as blocked.
- [x] Nothing of a ZIP whose copy does not hold is shown or compared.
- [x] A ZIP that somebody unpacked and packed again still checks, inside a folder too. One without a copy is
  "not a verifiable copy". The ZIP is read strictly: its directory and its entries must agree, and every file in it is
  accounted for, except what a Mac adds by itself, when it can be read whole. A damaged file, or one that expands past the size of an upload, is said to be unreadable.
- [x] What unpacked by itself (Safari does it) still works: the copy first, then the documents, as before.

## Out of scope

- Statements and links: the copy holds their text. The page behind a link is not in the package.
- The findings behind each reading: they name people and settings of the customer.
- A period with its own first and last day. The readings of the last 12 months hold it.
- Sending the package. A person does.

## Design notes

- **No table and no migration.** `scan_check_results` is append-only, so the past is already there.
  `scanning.api.control_readings` reads it in the organization's context; the arithmetic is in
  `atesta_core.readings`, without I/O.
- **Today's mapping of checks to controls** applies to the whole period: a check added last month has no reading before.
- **Copy, format 1:** the new fields are optional, as `verifiable-dossier.md` asks.
- **The page trusts only the signed copy.** The names inside the ZIP are shown as text and decide nothing: each
  file is compared by its SHA-256.
- **Large packages:** the ZIP is built while it is sent, and the page reads it one entry at a time.

## Test plan

- **Unit (core):** stretches, gaps, readings that could not tell, two connections, one that ended.
- **Postgres:** the dossier over scans of a year, its period, isolation; the package's content, roles, blocked and
  altered documents, the audit event.
- **Web unit:** the words for each case; a ZIP stored and compressed, in a folder, damaged, without a copy, with a
  document changed, missing or foreign.
- **e2e:** the page with a package, both widths, axe. `.claude/skills/verify/flows.mts` downloads a real one and checks it.
