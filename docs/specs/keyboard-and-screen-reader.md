# Spec: keyboard and screen reader on the ENS journey (2026-12-24)

- Issue: #626. Builds on `ui-polish.md`, `guided-work.md` and `console-shell.md`.
- Status: built.
- Owner request, 2026-12-24: "Entonces lo que necesito es que mejores el producto al 100%".

## Problem

Measured in the running console with only the keyboard: opening, cancelling or saving an assessment removed the control
that had focus, and the person was sent back to the top of the page, some 40 Tab presses from the first measure. Nothing
said that the assessment was saved. Every page was titled "Atesta". axe's WCAG rules see none of this.

## Acceptance criteria

- [x] A button that gives way to a form hands its focus to the form's first field, and gets it back when the form closes.
  Focus moves only when it was lost, never from where the person has gone. It covers scope, reviewer sign-off,
  assessment, owner, control review and the supplier's profile.
- [x] Saving a scope, a review, an assessment, an owner or a supplier's profile is announced, once, from a status region
  that is always in the page.
- [x] A saved measure that leaves the list, as under "Pendientes", leaves focus on the list's heading.
- [x] A link to a measure (`#req-<code>`) focuses its row.
- [x] After following a link inside the page, focus is on the new page's content.
- [x] Each console page names the tab with its heading: "Marcos · Atesta". While it loads, its menu entry does.
- [x] axe with every rule on, best practices included, finds nothing on the ENS journey pages.
- [x] `keyboard.spec.ts` does the journey with only the keyboard, against the real API.

## Out of scope

- Public pages' titles: the landing redesign (#588) owns those files.
- Listening with a real screen reader (VoiceOver, NVDA): this container has none. The tests check what a screen reader is
  given: focus, names, landmarks and announcements.

## Design notes

`packages/ui`: `useFormFocus` (`focus.ts`) and `announce`/`Announcer` (`announcer.tsx`), used by the shell for both apps.
A scrolling table inside a panel with the same name is a `group`, not a second region. `main` takes focus as a place, so
it draws no ring.

## Test plan

Unit: `keyboard.test.tsx`. Browser: `keyboard.spec.ts`, in the three engines (#617).
