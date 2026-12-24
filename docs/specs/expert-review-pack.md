# Spec: Review package for the qualified reviewer

- Requirement ids: MF-06
- Status: built (issue 554). Signing itself is issue 210.
- ADRs: ADR-005, ADR-011

## Problem

A mapping stays a candidate until a qualified person signs it (control-model-schema spec). Of the
106 ENS mappings, 97 are unsigned and 73 of those share one generic rationale. A reviewer paid by
the hour would have to open the BOE text and the control guide for each one, compare them, and
send the result in a message that someone types into the catalog by hand.

## Acceptance criteria

- [x] `catalog/frameworks/<pack>/review_notes.yaml` holds one note per unsigned mapping, in Spanish
      and English: the official codes the control addresses (`covers`), the reason, and a proposed
      change where Atesta thinks the mapping is wrong. It also holds the open questions that touch
      several mappings.
- [x] The notes are Atesta's case, not a review. The product never reads them, they never enter
      the catalog fingerprint, and they carry no signature field.
- [x] What is missing is computed, never written: the official codes of the measure that `covers`
      leaves out. Reinforcements are listed only when the selection table requires them at some level.
- [x] A test fails when an unsigned mapping has no note, when a note cites a code that is not in
      the official text of its measure, or when a question names an unknown mapping.
- [x] `review_pack build <pack> --out file.xlsx` writes a workbook: instructions, mappings,
      questions, official text by requirement with the controls that address each one, control
      guides, and signature.
- [x] `review_pack read <pack> file.xlsx` reports the decisions. With `--write` it records
      `reviewed_by` and `reviewed_on` on the approved rows only.
- [x] Reading refuses the whole workbook when the reviewer's name, role, qualification or date is
      blank, when the date is in the future, when a decision is not one of the offered ones, when
      a change or a rejection has no comment, when a mapping is repeated or unknown, when it is
      already signed, or when its text, guide, rationale or note changed after the workbook was
      built.
- [x] The tool never supplies a name, a date or a decision.
- [x] No code path names a framework (rule 9).

## Out of scope

- Signing: the signing pull request runs `read --write` on the reviewer's own workbook, cites its
  SHA-256, and updates `SIGNED` in `apps/api/tests/test_mapping_signoffs.py` (#210).
- Changes the reviewer asks for. Those mappings stay unsigned, are corrected in their own pull
  request and go back in a new workbook.
- Releasing the pack, and any screen in the product.

## Design notes

- `apps/api/devtools/review_pack.py`, with the workbook's words in `review_pack_labels.yaml`
  (Spanish and English). Only repository files are read; nothing goes to the network.
- `openpyxl` (MIT) is a development dependency. No service ships it.
- A row's fingerprint is the SHA-256 of what the reviewer sees for it: official text, application
  clauses, selection rules, control guide and checks, rationale, source and note. Editing any of
  them after the build makes the row stale, so a signature never lands on text its author did not
  read.
- An official code is a bracketed code that starts with the measure's id. The BOE prints four of
  them with stray dots or spaces (`[mp.s 4.1]`); they are normalized for comparison only.
- "Complete" means that every base requirement is addressed at least in general terms. It is
  Atesta's reading of its own guide and is what the reviewer is asked to confirm or correct.

## Test plan

`apps/api/tests/test_review_pack.py`: notes against the pack, the build, a signed round trip on a
copy of the pack, and one case per refusal.
