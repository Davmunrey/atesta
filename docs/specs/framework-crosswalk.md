# Spec: crosswalk between two framework packs (ISO/IEC 27001 and ENS first)

- Issue: #553. Builds on `reference-packs.md` and `requirement-register.md` (ADR-005, ADR-011, rules 9 and 10).
- Status: built (#553)

## Problem

An organization that holds ISO/IEC 27001 starts the ENS. It cannot see which of the 73 Annex II
measures its work already prepares, which ones it covers only in part and which are new. A
consultant answers that by hand, with the CCN's guide open beside the register.

CCN-STIC 825 (April 2026) answers it measure by measure: the related ISO references and one of
three levels, "análogo", "parcialmente análogo" or "nula". It also says the relation is an
interpretation, not arithmetic equivalence, and that a certificate gives no conformity by itself.

## What a crosswalk is

- **One file per pair:** `catalog/frameworks/<pack>/crosswalks/<other pack>.yaml`, held by the
  pack whose requirements it describes. Any two packs can have one (rule 9): no code names a
  framework, and there is no table.
- **One published source per file:** guide, edition, link and the hash of the PDF that was read.
- **One row per requirement of the pack,** all of them, with:
  - the level: `analogous`, `partial` or `none`;
  - the main references of the other pack, and the supporting ones;
  - the section and page of every part of the guide the row comes from;
  - a note in ES and EN where the guide contradicts itself or has a visible error.
- **A candidate until the owner signs it:** the reviewer's name and the date, both or neither.

The guide forbids reproduction, so nothing is copied from it: no analysis, no recommendation, no
table. The file holds identifiers, the level and the citation.

## What it does

- `GET /orgs/{org}/frameworks/{framework}/crosswalks` returns the crosswalks of a framework the
  plan opens. Each related reference carries the state the organization recorded in the other
  framework. If the plan does not include the other framework, or it is not active, the answer
  has identifiers only: no titles and no states.
- In the register, each measure shows its level, the related references with their state, and the
  citation. Filters list the measures of each level, so "what is new" is one click.

## What it never does

- It never fills in, proposes or changes an assessment, and never touches a score (ADR-005). An
  implemented ISO reference does not make an ENS measure implemented.
- It never replaces the mappings to common controls (ADR-011). Scores come only from those.

## Reading rules for CCN-STIC 825

- The guide states each measure twice: the summary table (section 5.2.3, pages 25 to 30, level by
  colour) and the detail (section 6, pages 30 to 88, level in words). Main references are the ones
  either part calls "control principal". The rest of section 6 is supporting.
- Section 7 (pages 88 to 93) relates further ISO controls to measures. They are supporting. Where it
  names a whole family (`mp.if`), every measure of the family gets the reference.
- When the two levels differ, the lower one is stored and the note says so.
- A clause group the pack does not have as a reference (6.1) becomes its parts (6.1.1 to 6.1.3).
- Not entered: the clause-by-clause comparison with the articles of the decree (section 5.2.2),
  because the ENS pack holds the measures and not the articles; and the category the guide
  suggests per measure, because its two parts disagree in places. Reinforcements (R1, R2...)
  still have to be checked against the decree.

## Acceptance criteria

- [x] The loader refuses a crosswalk that misses or repeats a requirement, names an unknown
      reference or pack, repeats a reference in a row, or is half signed.
- [x] A pack without crosswalks keeps its fingerprint.
- [x] The ENS crosswalk has the 73 measures, each with its level and at least two page citations.
- [x] The endpoint shows the other framework's recorded state only to members, only their own, and
      only when the plan includes that framework.
- [x] The register shows level, references, state, citation and the candidate notice in ES and EN.

## Out of scope

- The same view from the ISO side, and an export.
- Signing. A qualified person does that.

## Test plan

- Unit: schema and loader cases on the synthetic pack; the 73 rows and their counts on the real one.
- Real Postgres: states, isolation between organizations, plan limits.
- Web: the row, the filters and both languages; rendered at 1280 and 375 pixels, light and dark.
