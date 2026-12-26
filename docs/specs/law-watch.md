# Spec: regulatory watch

- Issues: #602 (Spanish acts) and #873 (EU acts). Builds on `notifications.md`, `requirement-register.md` and `billing-entitlements.md`.
- Status: built (2026-12-24: every criterion has a test; the two candidates below wait for the live API)

## Problem

When a law behind a framework is amended, an organization has to notice, find which provisions
changed and decide whether its measures are still enough. Atesta holds the official texts and
says nothing.

**What Atesta never does:** interpret an amendment, or change an assessment because of one
(ADR-005). The notice gives facts copied from the official source and links to it.

## Source

- **Production source:** the BOE open data API for consolidated legislation
  (<https://www.boe.es/datosabiertos/documentos/APIconsolidada.pdf>, read on 2026-12-24). Its
  index gives the date of the latest version of every block of an act, and each block names the
  act behind each version.
- **EU acts:** the EU Publications Office query endpoint
  (<https://publications.europa.eu/webapi/rdf/sparql>, read on 2026-12-26). For each act it lists the acts
  that amend or repeal it and its corrigenda with their languages. It does not name the provisions: a person
  reads them in the Official Journal.
- **Second check:** <https://github.com/legalize-dev/legalize-es>, a third-party copy of the same
  data in Markdown. It is not a source for a customer notice: its upkeep depends on others.
- Consolidated texts are informative. Every record links to the BOE, where the official
  publication is.

## How a change reaches a customer

1. A weekly run asks the BOE for blocks amended after each act's `checked_through` date, and the Publications
   Office for whatever touches an EU act and the file does not have.
2. If there are any, the run fails and prints a draft record. Nobody is told anything yet.
3. A person checks the draft against the official source, and it enters `catalog/law_watch.yaml` by pull request.
4. With the next release, each organization that follows an affected framework sees it, and its
   owners and admins get an email.

The running service never calls either source. That keeps its outbound traffic closed, and no customer
reads a change that nobody has looked at.

## Acceptance criteria

**Catalog: `catalog/law_watch.yaml`**
- [x] `acts`: identifier, official title, link, the frameworks it belongs to and
  `checked_through`, the last publication date compared with the official source.
- [x] An EU act is named by its CELEX number. `settled` lists the corrigenda of its Spanish or English text that the
  pack already carried when the watch started. They are read and never shown.
- [x] Every EU act that a pack quotes is watched: a test compares both.
- [x] `changes`: the act, the amending act with its official title, the publication date, the date
  it enters into force when known, the provisions with the kind of change (amended, added,
  repealed or corrected), the requirements of each framework that cite those provisions, and `recorded_on`.
- [x] `history: true` marks a change recorded when the watch started. It is shown and never
  notified. Until a person has checked it at the BOE, its requirements stay unknown (`null`).
- [x] The file is refused if it names an unknown framework, requirement or act, or repeats a change.

**Detection: `uv run python -m apps.api.devtools.law_watch`**
- [x] Prints a draft for each amending act found and exits 1; exits 0 when there is nothing.
- [x] The requirements are the ones whose `source` link points to the amended block. A block can
  hold many: Annex II of the ENS is a single block, so an amendment lists every measure, and the
  person who reviews the draft narrows it.
- [x] It looks 180 days further back than the last check, because the BOE consolidates a text after
  publishing its amendment, and it reports the provisions a recorded change lacks.
- [x] When no requirement cites the block, the draft says it is unknown (`null`), never that none
  is affected (`{}`): a pack can quote the EU act instead of the Spanish one.
- [x] An answer it cannot read is an error, never "nothing changed".
- [x] For EU acts there is no date window: an amendment, a repeal, or a corrigendum of the Spanish or English text is new
  when the file does not have it. An answer that lacks a watched act, or something the file has, is an error.
- [x] A weekly workflow runs it with read-only permissions. It is not a required check.

**API**
- [x] `GET /api/v1/orgs/{org}/law-changes` (every member): the acts behind the frameworks the
  organization can open, their changes from newest to oldest, for each one the requirements that
  may be affected with what the organization recorded on them, and its reviews, newest first. It also
  names the frameworks with no watched act.
- [x] `POST /api/v1/orgs/{org}/law-changes/{change}/reviews` (admins): `no_action`, or
  `action_needed` with a note, which is then required. Append-only, with the audit event
  `law_change.reviewed`, which carries no note.
- [x] `action_needed` opens one corrective action, with the note as its detail, in the first
  framework the change touches. The organization sets its owner and date there, and the review
  links to it.
- [x] Two admins deciding at once open one corrective action: a review sends how many it had seen,
  and a stale one gets 409.
- [x] The page says that no measure is affected only when a person checked it. It says apart when
  nobody could tell, and when the measures belong to a framework outside the plan.
- [x] A change is **pending** when it is not history, has no review, and the organization already
  existed or joined within 30 days of its recording, so that nobody who joins before the release
  misses it.

**Notices**
- [x] `GET /routines/due` lists pending changes as `law_change`, so they show among pending work.
- [x] New notice type `law_change`: one email per change to each owner and admin, sent by the daily
  job. Each person can turn it off. If mail is down it is tried again that day and every day until
  someone reviews the change.

**Web**
- [x] A page inside "Marcos", with no menu entry of its own: the frameworks page says what is
  waiting and links to it. It has the pending changes first, the review form, the earlier
  changes and what is watched, with the date of the last check.
- [x] It says that the notice informs and does not replace legal advice.
- [x] Official titles keep their language, marked with `lang`: Spanish from the BOE, English for EU acts, and Spanish for a
  corrigendum with no English text.

## Out of scope

- A second email when a provision is added to a change the organization has already reviewed.
- Case law and guides, and drafts of an act before the Official Journal publishes it. The page says which frameworks are not watched.
- New acts that amend nothing Atesta watches, such as a future transposition of NIS2. The
  transposition record covers that one (`nis2-transposition.md`).
- Updating a pack's official text: a separate, reviewed catalog change.

## Design notes

- The record lives outside the packs, as `plans.yaml` does. A new change must not alter a pack's
  fingerprint, because packs are immutable once imported.
- Module `compliance`, files `law_catalog.py` and `law_changes.py`. One tenant table, `law_change_reviews`.
- No framework is named in code (rule 9): the file ties acts to frameworks.

## Candidates to check

| Candidate | Check |
|---|---|
| The API answers in the shape its documentation shows | First run of the workflow: boe.es is blocked in the development container |
| A block's identifier is the anchor of the consolidated page | Seen in the LOPDGDD pack, captured from the API on 2026-11-23; confirm on the first ENS change |

- The two amendments of EU acts published before the watch started are `history` with their provisions and requirements,
  because both were read in the Official Journal: Regulation (EU) 2026/1744 on the AI Act, whose articles were also
  compared between both texts, and Regulation (EU) 2025/327 on the Cyber Resilience Act.

## Test plan

- **Unit:** the catalog file and each reason to refuse it; detection on synthetic API answers,
  including repealed, added and unreadable ones.
- **Postgres:** roles, isolation, plan limits, pending changes, history, emails sent once, the
  preference, and the audit event without the note.
- **Web unit and e2e:** the page with and without pending changes, the review, axe at 375 and
  1280 pixels.
