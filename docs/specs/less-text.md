# Spec: less text at first sight, the detail one click away (2026-12-24)

- Issues: #642 (help on demand), #643 (side panel).
- Builds on `design-pass.md` and `console-redesign.md`.
- Status: built (in `main`, 2026-12-25). The owner, 2026-12-24: "Menos texto en primer plano y mejor ponerlo bajo ? Que sea pop up no? Piensa bien a
  nivel UX/UI para que sea top top como para que los clientes disfruten".

## Problem

A framework page began with five blocks of explanation and forms, and showed 215 words of help on arrival. Most pages and
panels opened with sentences that only help on the first visit.

## The pattern

| What it is | Where it goes |
| --- | --- |
| State, figure, next action, legal notice, warning, error | In view, always |
| What a page or a panel is for | Behind the help button beside its title (`help`) |
| The detail behind a figure, a create form, a destructive form | In the side panel (`SidePanel`) |
| A secondary section of the same page | Folded (`<details>`) |

`description` is for what a person must read, or for a record's own facts. An empty list keeps its explanation in view: there
is nothing else on the page to read.

## Acceptance criteria

**Help (#642)**
- [x] `PageHeader` and `Panel` take `help`, which `HelpTip` shows in a native popover beside the button, and from the bottom
  on a phone. 44 px target on phones, Escape and an outside click close it, and it is not printed.
- [x] The button is named after its title ("Ayuda: Políticas") and stays outside the heading.

**Side panel (#643)**
- [x] A framework page starts with one row of figures: scope, assessment, review, maturity, corrective actions and export.
  Each opens its detail. The measures start in the first screen at 1280 x 900.
- [x] Without a scope the page asks for it in place, since it is the first thing to do.
- [x] Create forms open in the side panel. So do assigning many measures, the script of a template, an incident's classification and closing an
  organization. An incident already marked significant keeps asking for its classification in the page.
- [x] It is a native modal `<dialog>`: focus stays inside, Escape closes it and focus returns to the button.
- [x] Closing after typing asks first, once, whichever way it is closed.
- [x] A link from Mi trabajo to a corrective action opens the panel with them.

**Corrections from the design audit (#660 to #664)**

The owner, 2026-12-24: "Revisa todo y audita según taste skill, impecable y los repos de diseño que haya en GitHub con mayores
estrellas por favor".

- [x] #660: a supplier's contract and review forms open in the side panel; the page has one primary button.
- [x] #661: the page of a measure is titled with its name and cannot collapse. The selection table is headed by the first line
  of the official paragraph, and the whole paragraph opens with the official text.
- [x] #662: a legal article, a framework and a measure read by name, never by their catalog code. Consecutive activity rows that
  read the same are one row with its count.
- [x] #663: the only owner is not offered to remove themself; the choice of frameworks opens in the side panel; a draft is said
  once when every framework is one; a record that needs action is red only when something is past its date.
- [x] #664: the notices are a named region, and a table inside a titled panel is a named group, not a second region.
- [x] #696: a questionnaire is sent to a supplier from the side panel. Its link, shown once, takes the form's place until the
  person closes the panel with its button. What is shown once also survives a second Escape, here and for tokens and webhooks.

Kept on purpose: the home's records stay below its tasks. The tasks are the first five things to do; the records are the only
place that says which registers are up to date.

## Out of scope

- The dossier and the monthly report, which take `HelpTip` in their own work.
- The measure itself: the form stays beside the official text, because people read one to fill in the other.

## Test plan

Unit tests for the help button, the panel, the unsaved question and the figures; the browser suite in both colour schemes at
375 and 1280 px, where the modal and the popover are real.
