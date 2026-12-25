# Spec: audit rehearsal

- Builds on `requirement-register.md` (statement of applicability, `expected_evidence`, corrective actions),
  `recorded-routines.md`, `work-plan.md` and `claims-honesty.md`.
- Since #744 its questions are read on the document: `queue.md`, part 3.
- Issue: #688. Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one).
  The owner, 2026-12-25: "Quiero ser híper diferenciador y ser el mejor", and "Dale si" to
  the proposal that starts with this piece.

## Problem

A company learns what its evidence is worth on the day the auditor asks for it. Until then it looks at its own list, in
the order it likes, and believes its own "implemented". An auditor does the opposite: picks a sample the company does not
choose, asks for what the official guide lists for each measure, and follows the thread from what is said to what was
recorded. CCN-STIC 802 (April 2017) says so for the ENS: tests may rest on samples the audit team must justify
(section 3.3, paragraph 32), and evidence must be enough and relevant (section 3.4, paragraph 39).

## What it never does

- Say that the company would pass, grade anything, or give a percentage (ADR-005, `claims-honesty.md`). The rules are
  fixed and there is no AI: the same records and the same sample give the same questions.
- Classify a question as a nonconformity. That is the auditor's.
- Change a measure, a review or a score.

## Acceptance criteria

**The sample**
- [ ] A contributor (member, admin, owner) starts a rehearsal of one framework of the plan and says only how many
  measures: 5 to all. Atesta picks them.
- [ ] What may be picked: every active measure, except those a person or the recorded scope leaves out.
- [ ] Measures that no earlier rehearsal of the framework picked go first, so repeating covers the framework. Among
  those, one per official group, then at random. Each measure says why it is there: `group` or `random`.
- [ ] **Repeat the same sample:** the same measures and the same requests from the guide, asked again on today's
  records. The page says which questions of the first are no longer raised, and how many it did
  not look at again: their measure is no longer in the sample, or no longer declared done, so nothing is claimed.
  The records asked about before are asked about again, whatever else the register holds now.

**The questions**, fixed when the rehearsal starts
- [ ] What Atesta reads in the records and an auditor would not accept:

  | Kind | When |
  |---|---|
  | `unanswered` | nobody has assessed the measure |
  | `gap_without_plan` | declared partly or not implemented, with no open corrective action and no date |
  | `no_evidence` | declared implemented, with no usable evidence |
  | `only_words` | declared implemented, and none of its evidence can be opened: no link, no file, no scan |
  | `old_evidence` | declared implemented, and its newest evidence is over a year old |
  | `review_says_no` | declared implemented, and the review in force of one of its controls says otherwise |
  | `review_expired` | declared implemented, and the review of one of its controls has expired |
  | `check_fails` | declared implemented, and an automated check of one of its controls was not passed |

  One year is Atesta's own mark, and the page says so: neither guide sets one. A file with malware is not evidence, and one the
  download refuses (its scan pending or failed) is nothing to show.
- [ ] The thread: when a picked measure is mapped to the common control of a register, the rehearsal picks records of
  that register and asks about them, once per rehearsal: accounts to be removed in the latest closed access review with no record of what became of them (#815), how many
  people had to confirm a training or, when it was addressed to a list, why some did not complete it, a policy not approved or past its review, a supplier not reviewed, not acceptable,
  with no contract or with an expired document, a continuity plan not approved, not tested or whose last test did not
  work, a risk analysis not accepted or past its review, an incident of the last 12 months, open or closed, with a notice of this framework
  sent late or not sent in time, and an internal audit of this framework, or of none in particular, with nonconformities
  nobody answered. No rule names a framework (rule 9).
- [ ] What the guide lists: up to three items of the pack's `expected_evidence` per measure declared implemented or
  partly implemented, picked by the same draw, each with its reference. A pack without that list simply has none.
- [ ] One question for the whole rehearsal, `one_person`, when in at least three picked measures the same person declared the
  measure, reviewed its controls and wrote all its evidence.

**Answering**
- [ ] A contributor answers each question: "I can show it" or "I am missing it", and may change it. Atesta records what
  a person says and does not check it.
- [ ] An admin turns a question into a corrective action of the framework, with a person and dates, so it shows in
  "Plan" and "Mi trabajo". A question opens one action, and then its answer is fixed.
- [ ] The figures are counts: measures picked, questions raised by the records, requests of the guide, what is missing,
  what is still to be answered and how the actions stand.

**Everywhere**
- [ ] An external auditor does not see rehearsals (403) and no page mentions them to one. The corrective actions, as today, are in
  the dossier.
- [ ] RLS on both tables; another organization's rehearsal is 404. Only people, not API keys.
- [ ] Audit events: `audit_rehearsal.started`, `audit_rehearsal.answered`, `audit_rehearsal.actioned`, with no title or
  free text.
- [ ] Spanish and English. 375 and 1280 pixels, light and dark, keyboard, axe.

## Out of scope

- Reading what a document says. Atesta knows that a piece exists, when it is from and whether it opens, never whether it
  proves the point: the page says so.
- Interviews and technical tests on the systems.
- Samples across sites, and statistical confidence.
- Scheduling rehearsals.

## Design notes

- `packages/core/rehearsal.py`: the draw and the rules on one measure, with no I/O. The draw orders by
  SHA-256 of the rehearsal's id and the code, so it can be explained and tested.
- Module `compliance`, file `rehearsals.py`. Tables `audit_rehearsals` (append-only: framework, version, sample, whose
  sample it repeats) and `audit_rehearsal_questions` (updated to answer it and to name its corrective action).
- Questions keep the kind and a small detail (a record's id, title, count or date) as asked that day. No account and no
  person's name is copied.
- `evidence.api.pieces_by_control` gives the date, author and openness of each piece, never its content.

## Test plan

- **Unit:** the draw (size, unseen first, one per group, stable, repeat) and each rule on its own.
- **Postgres:** each kind from real records, roles, isolation, answers, one action per question, repeating, the auditor.
- **Web unit:** the list, the questions, answering, the texts in both languages.
- **Browser:** start, answer, open an action and see it in "Plan"; 1280 and 375, axe.
