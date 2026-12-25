# Spec: second design pass on the console (2026-12-24)

- Issues: #637 (create form), #638 (register groups), #639 (home on a phone and task tags), #640 (assistant button),
  #641 (empty lists).
- Builds on `console-redesign.md`, `home-roles.md` and `console-unification.md`.
- Status: built (in `main`, 2026-12-25). The owner asked for a full visual audit "como Product Owner y como cliente" on 2026-12-24 and left the
  choices to Claude.

## Problem

Walking 24 pages at 1280 and 375 px: list pages kept their create form always open, the ENS page was 8,740 px tall
(15,161 on a phone), a phone showed the framework's figure below every task, most tasks had the same "Pendiente" tag, the
floating assistant button covered controls, and empty pages did not say what they were for.

## Acceptance criteria

**Create form (#637)**
- [x] A list page opens its form from the header's main button, through `useCreatePanel`, `CreateButton` and `CreatePanel`
  (`create-panel.tsx`). Focus goes to the first field, and back to the button on close.
- [x] Saving closes it, except where the result is shown only once (a training link, a token).

**Register groups (#638)**
- [x] Over 20 measures, only the group with the next pending measure starts open. One button opens or closes all.
- [x] A search or a filter shows its results open. A link to a measure or a group, and assessing in a chain, open theirs.
- [x] Where there is a register, the shared control guides fold under their heading, below it.

**Home (#639)**
- [x] In one column the lead framework's figure comes before the tasks. Each figure is seen once at any width.
- [x] Five tasks show and the rest fold under their count. Legal clocks and overdue tasks never fold.
- [x] A task with no clock and not overdue names its area instead of a state.

**Assistant (#640)**
- [x] On phones, in the console, its button is in the top bar with a 44 px target and its own icon, since the
  bar already shows the seal.

**Empty lists (#641)**
- [x] Each says what the register is for and what to do first, in Spanish and English.

## Out of scope

- Pages that are not in main yet: they adopt `create-panel.tsx` at their turn.
- The dossier, which has its own work.

## Test plan

Unit tests for the form, the folding, the task limit and the links; the browser suite for polish at 375 and 1280 px in both
colour schemes.
