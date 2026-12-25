# Spec: guided work (2026-12-24)

- Issues: #573 (one measure after another), #574 (assign many at once), #575 (evidence from the measure).
- Builds on `requirement-register.md`, `insights.md`, `control-evidence-statements.md` and `console-redesign.md`.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one).
  The owner chose the next phase with the direction of #570 on 2026-12-24.
- Owner request, 2026-12-24: "Respecto a funcionalidades, Dashboard, mejoras y facilitación, como si fueras un cliente".

## Problem

A person preparing an ENS audit repeats the same steps by hand for 73 measures: find the next pending one, open it,
start its form; give it an owner in a form of its own; and look for its evidence inside the technical section.

## Acceptance criteria

**One after another (#573)**
- [ ] The form's main button saves and opens the next pending measure the person may assess, its form open and its
  title focused. "Guardar" saves and stays.
- [ ] The order is the one on screen, within the search and filters in use; after the last it goes back to the first
  still pending. With none left, only "Guardar" shows.
- [ ] A new assessment starts with no implementation level chosen, and one is required when the measure applies, so
  moving fast never records a level nobody chose.
- [ ] A failed save stays on the measure with its error and what was typed.
- [ ] The home's "Evaluar las N medidas pendientes" opens the first pending measure, ready to assess.

**Many at once (#574)**
- [ ] An admin gives an owner and a due date to the measures shown, or to one group of them, in one step. The form says
  how many change. By default it leaves alone the measures that have an owner, and those finished or not applicable.
- [ ] `POST …/frameworks/{key}/assignments` takes the set in one request, all or nothing: admin only, every code must exist,
  the owner must be a member, and one audit event is written per measure, as a single assignment does.
- [ ] The home's "medidas abiertas sin responsable" task opens the form.

**Evidence from the measure (#575)**
- [ ] An open measure shows its evidence, its count and the actions to record or upload it beside the self-assessment.
- [ ] Evidence still belongs to the common control (ADR-011). With several controls the person picks one by its title.
- [ ] Who may record evidence does not change.

## Out of scope

- Assessing many measures at once: each needs its own judgement and justification (ADR-005).
- Suggesting an owner.

## Design notes

`apps/web` and the compliance module's register routes; no data model change: a bulk assignment writes the same
append-only rows as single ones.

## Test plan

Unit tests for the queue, the bulk form and the evidence block; database tests for the bulk route (roles, unknown
code, non-member owner, audit events, another organization); one browser test per flow.
