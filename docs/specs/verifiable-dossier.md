# Spec: verifiable dossier

- Requirement ids: FR-10, NFR-05 (docs/prd.md)
- Issues: #726, #824, #825. Builds on `auditor-dossier.md`, `document-downloads.md`, `claims-honesty.md`. Decision: ADR-021
- Status: built

## Problem

The dossier leaves Atesta as a printout, a Word file or a spreadsheet. The external auditor or the
customer who receives it cannot tell whether it is what Atesta held, or whether someone changed a
line on the way. They ask for access, for screenshots, or take it on trust.

## Acceptance criteria

- [x] **Issue a copy.** An owner or an administrator creates a verifiable copy from the dossier page
  and gets one `.json` file. They choose what it holds:
  - **complete:** what the dossier page shows;
  - **applicability:** the counts and the statement of applicability, for a reader who should not see
    incidents, risks or suppliers. The copy says that it is an extract.
- [x] **Only what the page shows.** The file is built from a closed list of fields. It names whoever assessed,
  reviewed or added a piece, as the page does (issue #812). The evidence that Grulla writes itself names people the
  same way, by name and role and never by email (issue #851); what was recorded before stays as it was. No user id, no
  internal note, no link or contact that the page leaves out. A test compares the list with what the page reads.
- [x] **Signed in a published standard:** JSON Web Signature (RFC 7515), ES256. The public keys are at
  `GET /api/v1/dossier-copy-keys`, so any JOSE library checks a copy without Atesta's page.
- [x] **Check it at `/verificar`,** with no account. The file is read in the browser and never sent.
  Six different answers:
  1. authentic: the signature holds, and the page shows the dossier **from the signed bytes**;
  2. changed: the key is known and the signature does not hold;
  3. unknown origin: no known key signed it;
  4. not a verifiable copy: a PDF, a Word file or anything else;
  5. could not check: the keys did not arrive. It never reads as a failed check;
  6. authentic, but of a newer format than the page knows.

  Nothing from a file whose signature does not hold is ever shown.
- [x] **Check the evidence documents.** On a complete copy, the reader drops the documents they were sent, one
  or several. The page computes each SHA-256 and says which measures list it, or that none does and why
  that can be.
- [x] **The reader's own sample (#824).** On a complete copy, the reader says how many measures and the page
  draws them from the ones that apply, after the signature was checked and in the browser. So whoever
  issued the copy neither chose them nor knows them.
  - The draw is the product's own (`atesta_core.rehearsal.draw`: one from each group first, then at
    random), written again in `apps/web/src/lib/draw.ts`. A test on each side holds the same example.
  - The seed is shown and can be typed: the same copy and the same seed give the same measures.
  - Each measure links to its record and says what it rests on. The list saves as a Word file with room
    for what the reader checks. Nothing is sent or kept.
- [x] **The auditor's samples (#825).** A complete copy carries every sample that an external auditor
  requested on the framework (`auditor-questions.md`): its name, date, whether the measures were drawn or
  chosen, and each measure as enough, not enough or open. Never the auditor's notes nor the conversation. A
  drawn one carries its seed and the measures it was drawn from: the page repeats the draw and says
  whether it gives the same measures.
- [x] **What the measures rest on (#824).** The dossier, its files and a checked copy say how many of the
  measures that apply have a result that Atesta read from a connected system (a check that passed or
  failed), how many rest only on what people or other tools recorded, and how many on nothing. It comes
  from what a copy already holds, so older copies say it too. It counts; it does not grade.
- [x] **Age in view.** The date the copy was issued is in the heading of the result.
- [x] **What it does not prove,** in view beside the result: that what was declared is true, who is
  behind the organization's name, that nothing changed since, or that it is an electronic signature, a
  time stamp or a certification (claims-honesty).
- [x] **Paper.** The checked dossier prints with its fingerprint, so a page can be compared with the file.
- [x] **The organization's list.** Members see the last 20 copies of the framework: date, contents and
  fingerprint. Issuing writes `framework.copy_issued` in the audit log with the contents and the
  fingerprint. The copy itself is not kept.
- [x] **Without the key** (`ATESTA_DOSSIER_KEY`) the API starts, issues nothing (503) and the page says so.
- [x] Spanish and English, 375 and 1280 pixels, axe, keyboard; the console panel in light and dark. The
  public page is always light, as every public page is (`landing-legal.md`).

## Out of scope

- A ZIP with the evidence files: the documents travel apart and are checked one by one.
- A qualified electronic seal or time stamp (eIDAS): it needs a trust service provider.
- Revoking a copy. The page has no way to know that a later one exists, and says so.
- Signing the Word, Excel or PDF files, which are made in the browser: Atesta would be signing
  what a browser sent it.

## Design notes

- **No table, no migration, no new way into a tenant (ADR-012 unchanged).** The list is read from
  the audit log, in the organization's context. The public route returns public keys and nothing else.
- **Why the words "verifiable copy" and not "seal":** a "sello electrónico" is a legal term in eIDAS.
- **Payload, format 1:** `{format, contents, organization, prepared_by, dossier}`. The page must keep
  reading format 1 for good: `apps/web/tests/fixtures/verifiable-copy.json` is a real one and a test
  opens it. A new field is added as optional; anything else is a new format number.
- **Fingerprint:** SHA-256 of the signed payload bytes.
- **Dossiers cap evidence** at the 20 newest per control, so a genuine document may be missing. The page says it.

## Test plan

- **Postgres:** a copy verifies with the published key; changing one byte breaks it; roles; another
  organization gets 404; hidden values planted in every register never reach the file; audit and list.
- **Unit (API):** keys from the environment, retired keys, a private key among the retired ones is refused.
- **Web unit:** the six answers; a document that matches and one that does not; the committed format 1
  copy renders without reading a field it does not have; ES and EN.
- **e2e:** issue, download, check, tamper, both widths and themes, axe. Its database has no catalog, so
  the file is the committed one; `.claude/skills/verify/flows.mts` does the same with a real one.
