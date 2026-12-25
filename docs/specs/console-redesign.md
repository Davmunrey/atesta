# Spec: console redesign (2026-12-24)

- Issue: #570
- Builds on `console-shell.md`, `console-unification.md`, `ui-polish.md` and DESIGN.md.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one).
  The owner chose "Sí, aplicarla" for the visual direction on 2026-12-24.
- Owner request, 2026-12-24: "Full audit visual de la app, no me gusta nada… piensa como Product Owner y como cliente
  para mejorar todo".

## Problem

Seen on synthetic data at 1440 and 390 px, light and dark:

- The console has no hierarchy. Beige panels sit on a beige page, and underlined blue links are the only affordance.
- The home does not say where the organization stands: its one figure is body text, above eight lines of "Sin evaluar".
- A new organization gets two starts that disagree: NIS2's implementing act (162 requirements) and, below it, ENS.
- On the framework page the register starts about 1,270 px down a page of 11,180 px.
- The trial notice, the assistant button and, on a phone, the language switch take space from the work.

## Acceptance criteria

- [ ] **Palette:** the console has its own neutral tokens, light and dark. Every text pair, badges on their tint
  included, keeps 4.5:1. Public pages render as before.
- [ ] **Home:** the task list stays first. Beside it, the lead framework shows its measures assessed, a segmented bar, a
  legend that writes every segment, and its next step as a button.
- [ ] **Unstarted frameworks:** one line with their number once any framework is underway; before that, the list to
  choose from, starting with the checklist's framework.
- [ ] **One start:** the checklist and "Primeros pasos" never show together, and both lead with the framework that has
  selection axes, else the largest.
- [ ] **Framework page:** the register follows the self-assessment steps; progress, owners and sources come after it.
- [ ] **Measures:** a closed measure is one line from 48rem.
- [ ] **Chrome:** informative notices are one line without a box; the console's launcher is icon-only with its accessible
  name; on a phone the language switch is in the account menu.
- [ ] **Phones:** nothing scrolls sideways at 375 px, and touch targets stay at 44 px.

## Out of scope

Next steps, each with its own issue:

- creation forms opened from a button in the page header instead of standing open below each register;
- the open measure's inner layout, and working through measures one after another;
- the public site.

## Design notes

Only `packages/ui` and `apps/web` change; no API or data change. The operator portal takes the same look from the shared
package. This replaces two rules of `console-unification.md`: "one line per framework" on the home, and the highlighter
tab under console titles.

## Test plan

`contrast.test.ts` covers the new pairs; `home-tasks.test.tsx` covers the figure, the legend and the single start; the
existing browser suite covers the pages. Pictures of every screen, before and after, are attached to the pull request's
thread.
