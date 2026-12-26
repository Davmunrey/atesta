---
name: Grulla
description: Charcoal, grey and mint, white panels and a watching crane, for reviewing recorded audit evidence.
colors:
  bg: "#ffffff"
  surface: "#f0f1f2"
  fg: "#1d1f22"
  muted: "#565a60"
  border: "#868c98"
  accent: "#c5efdf"
  accent-fg: "#1d1f22"
  primary: "#26282b"
  primary-fg: "#ffffff"
  link: "#33373c"
  danger: "#b3261e"
  success: "#1b6b45"
  warning: "#7d5200"
  danger-fg: "#ffffff"
  focus: "#26282b"
  chart: "#14907f"
  dark-bg: "#15171a"
  dark-surface: "#292c30"
  dark-fg: "#f2f3f5"
  dark-muted: "#adb3bf"
  dark-border: "#737a88"
  dark-link: "#a9e5d2"
  dark-danger: "#ff9d94"
  dark-success: "#b9dd7c"
  dark-warning: "#edc06a"
  dark-danger-fg: "#15171c"
  dark-focus: "#87d7be"
  dark-chart: "#1f9e8a"
typography:
  display:
    fontFamily: "Source Serif 4, serif"
    fontSize: "clamp(2rem, 4vw, 3rem)"
    fontWeight: 500
    lineHeight: 1.12
    letterSpacing: "-0.025em"
  dashboard-title:
    fontFamily: "Figtree, sans-serif"
    fontSize: "1.625rem"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Figtree, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 500
    lineHeight: 1.3
  body:
    fontFamily: "Figtree, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Figtree, sans-serif"
    fontSize: "0.875rem"
  metadata:
    fontFamily: "Figtree, sans-serif"
    fontSize: "0.8125rem"
  data:
    fontFamily: "IBM Plex Mono, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
rounded:
  sm: "0.375rem"
  md: "0.5rem"
  lg: "0.75rem"
spacing:
  base: "0.25rem"
  "2": "0.5rem"
  "3": "0.75rem"
  "4": "1rem"
  "5": "1.25rem"
  "6": "1.5rem"
  "8": "2rem"
  "10": "2.5rem"
  "12": "3rem"
  "14": "3.5rem"
  "20": "5rem"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.primary-fg}"
    rounded: "{rounded.md}"
    padding: "0.5rem 1rem"
  button-danger:
    backgroundColor: "{colors.danger}"
    textColor: "{colors.danger-fg}"
    rounded: "{rounded.md}"
    padding: "0.25rem 0.75rem"
  button-dashboard:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.fg}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "0.5rem 0.875rem"
  button-dashboard-hover:
    backgroundColor: "{colors.surface}"
  search:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.fg}"
    rounded: "{rounded.sm}"
    padding: "0.5rem 0.75rem"
    width: "100%"
  navigation-current:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.accent-fg}"
    rounded: "{rounded.sm}"
    padding: "0.625rem 0.75rem"
  collection-summary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.fg}"
    rounded: "{rounded.md}"
    padding: "1.5rem"
---

# Design System: Grulla

> **Rebrand (`docs/specs/brand-grulla.md`):** the product is called Grulla; `atesta` stays as the name of the code.
> Where this note and an older section below differ, this one wins.
> - **Colour:** charcoal `#26282b` (near Pantone 19-4007 Anthracite, approximate on screen) is the primary action on
>   light ground, the links, the focus, the console's bar and the bands of the public pages; `#17191b` is the public
>   footer. Greys do the rest. Red, green and amber only state an outcome.
> - **Mint `#87d7be` (Pantone 13-5714) is the one accent:** the stone of the mark, the action on charcoal, the key phrase
>   on charcoal and the primary action in dark mode. It is never text or a thin line on white (1.68:1): there the pale
>   `accent` is a ground under ink, and the stone is `#4fc3a1`. `accent` replaces the yellow in every place the older text
>   calls "the highlighter".
> - **Mint is not "done".** Done is the success pair, with its icon and words; in dark mode it is lime so that it cannot
>   be taken for the accent.
> - **Type:** Source Serif 4 for the wordmark, the titles of public pages and quoted law; Figtree for the console, the
>   buttons and running text; IBM Plex Mono for codes. A quotation is told from our own words by its marks, its rule and its source.
> - **Console titles** stay in the sans.

> **Console redesign, 2026-12-24 (#570, `docs/specs/console-redesign.md`; direction approved by the
> owner):** the signed-in apps leave the paper. Where this section and an older one below differ, this one wins.
> - **Palette:** white panels on a cool grey page, neutral greys, ink top bar, light and dark. The public pages
>   (`.public-surface` in tokens.css) took the same neutrals the same day, always light (#588): see "Brand system".
> - **Type:** Figtree throughout. Page titles are 1.625rem, weight 600, with no highlighter tab. Source Serif 4 stays in
>   the wordmark and, on public pages, in the law's own words.
> - **Primary action:** `primary` on `primary-fg`: ink in light mode, the highlighter in dark mode. Public pages
>   use charcoal on light ground and mint on charcoal. At most one per region.
> - **Highlighter:** it marks the current place in the navigation, the pressed filter and the home's key figure. It is
>   not a button colour in light mode and not a sign of "done": done is the success pair.
> - **Badges:** a tinted pill, icon plus text. Each state colour keeps 4.5:1 on its own tint (`*-soft`).
> - **Links:** a row's name is ink at weight 500, underlined on hover; every other link is underlined (`.text-link`), because its
>   colour is close to the text's.
> - **Shape and density:** panels use the large radius (0.75rem), still with a border and no shadow. With a mouse,
>   controls are 2.375rem tall; on touch they stay at 44px. The page is at most 82rem wide.
> - **Home:** "Now" first, and beside it from 75rem "Frameworks": the lead framework's measures assessed, a segmented bar
>   whose segments are all written in the legend, and the next step as a button. Frameworks nobody has started are one
>   line. "Records" follows. On a phone, one column in that order.
> - **One start:** a new organization sees the checklist or, for a role without it, "First steps"; never both, and
>   both lead with the same framework.
> - **Framework page:** the steps, then the register, then the figures and sources. A closed measure is one line on a
>   desktop: code, title, state.
> - **Chrome:** a notice that only informs is one quiet line. In the console the assistant launcher sits in the top bar.
>   Rules between rows and sections are `border-subtle`; `border` is for fields and buttons. On a phone the breadcrumbs are one link back to the parent.
>   On a phone the language switch is in the account menu.

> **Owner decision, 2026-11-23 (#163):** the authenticated app adopts a console structure, "estilo Microsoft, AWS",
> with Grulla's brand: an ink top bar with global search, grouped side navigation with drawn icons,
> breadcrumbs and page headers, content in panels, a KPI strip and status badges. Panels replace the
> earlier "ruled ledger, no cards" rule *inside the app only*; panels never nest, rows inside them stay
> ruled. Colours and type are unchanged; new tokens: `page`, `panel`, `border-subtle` and `topbar-*`
> (tokens.css). The public pages take the same neutral palette since 2026-12-24 (#588, landing-legal A6): see "Brand system". Spec: `docs/specs/console-shell.md`.

## Overview

**Creative North Star: "The watching crane"**

The approved identity uses charcoal, greys and one mint accent, with serif headings on the public pages. The dashboard extends this identity into a working review surface: readable rows, explicit labels and recorded provenance. It does not introduce a replacement visual world.

This record describes implemented styles, not the future landing composition. Source authority: `packages/ui/src/styles/tokens.css`, `packages/ui/src/styles/base.css`, `packages/ui/src/styles/components.css`, `apps/web/src/app/globals.css` and `apps/web/src/styles/dashboard.css`; inherited identity: decisions L4/L5 in `docs/specs/landing-legal.md`. The dashboard composition and behavior remain in `docs/specs/dashboard-overview.md`.

**Key Characteristics:**
- Figtree in the console, Source Serif 4 in the wordmark and the titles of public pages, IBM Plex Mono for identifiers.
- Flat white panels on a cool grey page, fine rules and restrained rounding.
- Pale mint selection; text labels accompany semantic result colors.
- A ruled framework ledger with disclosure in place and a quieter collection summary.

## Colors

Cool neutrals establish the reading surface; pale mint marks location and charcoal the primary action.

### Primary

`accent` is pale mint, paired with `accent-fg` for selected navigation. `primary` is the one main action: charcoal on light ground, mint in dark mode. `link` supplies functional charcoal, including collection progress and the input caret. These are distinct roles, not interchangeable decoration.

### Charts

`chart` is the one hue for single-series data marks (lines, bars, columns), distinct from `link`
so data never reads as a link. It passed the dataviz palette validator on both surfaces (lightness
band, chroma floor, contrast ≥ 3:1): `#14907f` on `panel` and `#1f9e8a` on the dark panel. Charts stay
single-series; counts that compete for colour become figures instead (insights spec).

### Neutral

`bg` is the page; `surface` groups supporting content; `fg` carries primary text; `muted` carries explanations and metadata; `border` separates rows and defines controls. `success`, `danger` and `warning` encode recorded outcomes. Neutral borders represent not-applicable distribution segments. Danger actions pair `danger` with `danger-fg`.

Inside console panels, `surface` is the second level (table header rows, row hover, inline forms) and `panel` the first; they must differ in both themes. Dark `surface` is `#292c30`, one step above the dark panel `#1c1f22`. Print forces the light palette on white paper whatever the screen's scheme.

Frontmatter `dark-*` entries record the existing dark-mode overrides of the corresponding CSS tokens, not additional application tokens. The authenticated workspace follows the operating system. Public surfaces explicitly retain the light palette. In dark mode the accent, the primary action, links and focus are mint.

**The Paired State Rule.** Change foreground and background together; state changes must retain readable contrast.

## Typography

Self-hosted Source Serif 4 supplies display type; Figtree supplies text and controls; IBM Plex Mono supplies recorded catalog versions and other codes. Dashboard section headings remain sans serif so the organization title is the strongest typographic landmark.

The frontmatter records the reused hierarchy. Dashboard titles reduce to (2rem) at the small-screen breakpoint. Scores use (0.9375rem), result counts (1.375rem) and evidence totals (2rem); these are dashboard data roles, not a replacement display scale. Counts, percentages and dates use tabular numerals where specified. Supporting copy is bounded at (60ch) for empty states and (72ch) for the assessment note.

**The Identifier Rule.** Reserve monospace for identifiers; human-readable labels and numerical summaries retain Figtree.

## Layout

Every console page, the portfolio (`/app`) and `/app/new` included, is the page header followed by panels on the page grid (console-unification spec). Page descriptions are bounded at 72ch, like other supporting copy. The assistant launcher sits in the top bar beside the account at every width (a labelled button; its icon alone on a phone), so nothing floats over the page; its panel opens under the bar on a desktop and from the bottom on a phone. The application header and workspace share a centered maximum width of (80rem). Default horizontal padding is (2rem), reducing to (1.25rem) at widths up to (40rem). At (64rem), the organization context becomes a (14rem) left rail with a (3.5rem) gap and a vertical divider; below this, the selector and wrapping navigation sit above the page.

The dashboard starts as one column with a (2.5rem) section gap. At (75rem), the ledger and supporting summary use `minmax(0, 1.6fr) minmax(16rem, 1fr)` with a (2rem) gap. Result counts use two columns, expanding to four from (40rem). Names and provenance wrap rather than forcing the page wider. The toolbar keeps refresh beside its explanatory text.

The spacing vocabulary derives from the existing quarter-rem unit. Content establishes separation through padding and ruled rows; supporting content receives a tinted container. This composition belongs to the dashboard, not every future product surface.

## Elevation & Depth

The inspected application uses no shadows. Depth comes from white panels against a slightly darker page, one-pixel borders and whitespace. Focus is an outline (2px) with a (2px) offset, not elevation. The current implementation uses (180ms ease-out) for button opacity and disclosure rotation; reduced-motion preferences shorten transitions and animations to (0.01ms).

## Shapes

Controls and navigation use the small radius; shared primary actions and the collection summary use the medium radius. Ledger rows stay open and ruled, without individual rounded containers. The mint of the brand mark is its stone, not a general-purpose section ornament. Progress and result-distribution bars are thin (0.375rem), with square ends.

## Components

**One shared set (ADR-017, `docs/specs/ui-package.md`).** Every Grulla web app (the console in `apps/web`, the operator portal in `apps/operator-web`) takes the design system from one package, `@atesta/ui` in `packages/ui`: the tokens, the self-hosted fonts and the base styles, the page frame (`PageHeader`, `Panel`, `Breadcrumbs`, `Loading`, `LoadError`, `Empty`), `Facts`, the list controls (`FilterBar`, `Pagination`), `FormField`, the app shell (`AppShell`, `AccountMenu`, `Notice`, `BrandMark`; #486), `Badge` and `ClockBadge` with the severity mapping, the icon set, `ErrorMessage` with the API error envelope, the provider of the texts, the number formats and the CSP build step. A component a second app needs moves into the package and is documented here in the same pull request; it is never copied into an app (tests in `apps/web/tests/unit/ui-package.test.ts`). The component styles live with the components, in `packages/ui/src/styles/components.css` (#441): buttons (`dashboard-button`, `button-primary`, `button-danger`), the field (`field`), the inline confirmation (`confirm-row`) and form actions (`form-actions`), the page header and breadcrumbs, panels and panel grids, badges, data tables (`table-region`, the stacked phone layout, `row-detail` and the returned-to row), the loading, error and empty states, and the phone and touch sizes of controls. Each app imports that file before its own stylesheets, so an app rule of the same specificity wins over it. An app's stylesheets hold only rules for its own screens; they may adjust a shared component in their own context (`.record-summary .badge`, `.panel.danger-zone`), but never define one, and a new shared component's styles go into the package with it (tested in `ui-package.test.ts`).

**App shell (`AppShell`, #486).** Every signed-in app has one frame: the ink top bar (a menu button when there is navigation, the lockup linking home, the app's own top-bar content, then the account menu), the grouped side navigation (a 15rem rail on desktop that collapses to 4rem and remembers it, a drawer below 64rem closed by Esc or the scrim), the notices row and the page (at most 90rem). The console puts its organization switcher and search in the bar. Another app names itself beside the lockup (`label`, its short form on phones): the operator portal reads "Operations portal" ("Operations" on a phone), so staff never mistake it for the console (ADR-017). `AccountMenu` is the quiet initial with the signed-in email, the app's own links and "Sign out". `Notice` is the one-line notice row: icon plus text, `overdue` in the danger pair for what blocks.

**What is in view and what is one click away (`HelpTip`, `SidePanel`; `docs/specs/less-text.md`).** State, figures, the next action, legal notices, warnings and errors are always in view. What a page or a panel is for goes in `help`, behind the 18px question mark beside its title: a popover of at most 22rem beside the button, from the bottom on a phone. `description` is kept for what a person must read and for a record's own facts. The detail behind a figure and any form that creates or destroys something open in the side panel: a modal at the right, 36rem wide, over a dimmed page, and from the bottom on a phone. It has one title, one close button and one primary action, and asks before it drops what someone typed. A secondary section of the page folds in place. A panel never opens another panel.

**Facts (`Facts`, `Fact`).** Recorded fields read as label and value rows: the label muted at 14px in a 8–12rem column, the value beside it, one column below 28rem of the panel's own width. The owner's billing details in the console and every metadata group in the operator portal use it; no screen draws its own definition list.

**Written documents (`PolicyDocument`, `.policy-columns`).** A document written in Grulla is read in a panel at most 72 characters wide, with its approval and its versions in a narrower column beside it from 75rem and below it on smaller screens. A missing detail is marked with the highlighter, and a form above the text asks for each one once. A change is named in words ("Added", "Removed"), never by colour alone. On paper only the text prints, with its version and SHA-256.

**Forms (`FormField`, `.form-grid`).** A form that records something sits in a panel as a grid of labelled fields, two columns from 48rem, long fields and checkbox groups across both. The label is above the field (`.field`), the hint below it in muted 13px text; a field the API refuses (`{"detail": {"code", "field"}}`, read by `ApiError.field`) gets a danger border, its error text in place of the hint, and focus, while the general message shows above the actions. A required reason that only the operations log keeps says so in its hint. Checkboxes are 18px (24px on touch) with the link colour, beside their label in a `.checkbox-row`. The primary action ends the form and stays disabled until the required fields are filled. A destructive action that names an organization asks for its exact name (`TypedName`: "Type “…” to confirm"), and its danger button stays disabled until the name matches; the API checks it again. Panels that hold destructive actions carry the danger border (`.panel.danger-zone`), and each action opens in place from a bordered button, with "Cancel" beside the action.

**Lists (`FilterBar`, `Pagination`).** A long list's filters sit above it in one wrapping row inside its panel: labelled fields (`.field`), a search submitted with its own button, and toggles as bordered buttons that show the highlighter pair when pressed (`aria-pressed`). Below the list, `Pagination` states the range ("1–50 of 53") and offers Previous and Next; it is absent when everything fits on one page. A filtered list that comes back empty says so and offers to clear the search and filters. A row with actions of its own (the portal's team) opens them below itself in a `row-detail` row, from a bordered "Manage" button with `aria-expanded`.

**Buttons.** Shared primary actions use the `primary` pair (charcoal, mint in dark mode), medium rounding and medium-weight text. Destructive actions use the danger pair (`.button-danger`), and the control that asks for one ("Remove", "Close the incident" with notices unsent) is a bordered `dashboard-button` followed by an inline confirmation (`.confirm-row`): the question, the danger action, then "Cancel". Dashboard refresh, retry and clear-search controls use a bordered white surface, small rounding and a surface-colored hover. Buttons, inputs and selects have a minimum height of (2.75rem). Disabled buttons retain their label with (0.6) opacity and a non-interactive cursor. Primary hover underlines text; keyboard focus uses the shared outline.

**Fields.** Search and organization selection use a one-pixel border, `bg` background and small rounding. Labels remain visible above the field. Search spans its available width; its caret uses the link color. Fields in console forms, selects included, share one style (`.field` in the package; `.routine-form` fields in the console carry the same declarations, kept equal by a test): one-pixel border, `bg` background, small rounding, link-coloured caret. A select is never left with the browser's default look. Placeholders inside the page use `muted` (7.0:1 on light `bg`, 9.3:1 on dark). Month pickers are selects labelled in the interface language, not `<input type="month">`, which follows the browser's language. Error messages use danger text and a danger border with an alert role.

**Places and the queue (#733, `docs/specs/queue.md`).** `AppShell` takes optional `tabs`. The console has three, Queue, Records and Audit, and an auditor has none.
- **Desktop:** three buttons, icon over label, at the top of an 18rem menu, with the surface behind the one that is on. The highlighter stays for the page or the task a person is on. In the rail they are icons.
- **Below 64rem:** `.tab-bar`, 3.75rem at the foot of the screen. Queue is the home and Records its page; Audit opens the drawer. The highlighter is behind the icon that is on.
- **A task in the menu:** up to three lines, then its date, countdown or area. "Later" is folded behind anything nearer. Overview, My work and Plan are one row at the foot.
- **`.next-bar`:** at the foot of a page opened from the queue, the next task and "Next task". When the open task is gone it says "This task has left your queue.", never that something is met.

**Navigation.** Organization links wrap horizontally on small screens and form a vertical rail on desktop. Current location uses the highlighter pair and medium weight, with `aria-current="page"`; hover uses the supporting surface. A visible-on-focus skip link reaches the main content.

**Framework ledger.** Native `details` and `summary` expose each recorded result in place; the first result starts expanded. Name, version and pending review text precede the right-aligned score and SVG chevron. Hover underlines the name; opening rotates the chevron. Expanded content contains labeled counts, a decorative distribution bar and readable scope/date/catalog provenance. Missing assessment and unavailable score remain explicit text states.

**Collection summary.** A single tinted container groups recent collections and evidence totals. Ruled rows preserve visible status labels, dates and coverage; native progress elements appear only when the expected count is known. Collection coverage and framework result distribution retain different meanings.

**Charts earn their place (console-unification spec).** A chart is drawn only when it says more than its figures:
- a trend needs at least 7 distinct days on which the value changed;
- actions per day need activity on at least 7 days;
- ranked bars need at least 2 people.

Otherwise a muted sentence or the table stands in for it.

**Data tables.** Tables sit in a scroll region that is also a size container. Below 36rem of their own width they stack: one ruled block per row, the first cell as its title, every other cell with its column name (`data-label`) in muted 13px text beside its value in the signed-in apps, above it on public pages. The markup stays a semantic table and nothing scrolls sideways on a phone (ui-polish spec).

**Touch and text floors.** No interface text under 13px (0.8125rem), chart ticks included: charts draw at their measured width so SVG text never scales down. Below 40rem or on coarse pointers, buttons, fields, disclosure summaries, breadcrumbs and standalone action links (`.action-link`) are at least 44px tall, and fields use 16px text so phones do not zoom. The document scroll padding clears the sticky top bar so focus and anchors are never hidden.

**State badges.** Every recorded state shows a drawn icon beside its label: done (circle check), partial (half-ruled circle), missing (triangle), not applicable (slashed circle), pending (clock). Colour reinforces, never carries, the state.

**Severity mapping (console-unification spec, 2026-11-24).** This table is the one source for how urgent a state looks. `Badge` and `ClockBadge` (`@atesta/ui/badge`) draw it from the state names in `@atesta/ui/severity` (`policyUnapproved`, `reviewLate`, `tokenRevoked`…); no console page sets a badge's colour or icon by hand, and a test fails if one does.

| Severity | Icon | Colour | Label | Used for |
|---|---|---|---|---|
| `clock` | clock | danger, semibold | the countdown: "32 h left", "3 days left" | a running regulatory clock (incident notifications) |
| `overdue` | circle with a bar | danger | "Overdue", or "Vencido hace 5 h" for a clock | anything past its date |
| `missing` | triangle | warning | "Missing" or the state, such as "Not approved" | something never recorded that should be |
| `pending` | clock | muted | "Pending", a date, or the state | housekeeping, not late |
| `done` | circle check | success | "Done", "Nothing pending" or the state | recorded and current |

An official form's tables and rows (official-forms spec) use it too: `overdue` when something stops the file, `missing` when a mandatory datum is empty or odd, `done` when complete, `pending` with no rows. A report to an authority (incident-reports spec) uses `missing` while its stage lacks a mandatory answer and `done` when it lacks none.

A running clock is never `pending`, and nothing that has a running clock reads "Nothing pending". Countdowns
read the deadline the API computed; hours below 72 h, days from there.

The operator portal uses the same table (operator-portal spec): an organization that is active is `done`, suspended `overdue`, closing `missing`; its connections' health is `done` when healthy, `missing` when one needs attention, `pending` while being set up or when there is none; complete billing details are `done`, incomplete `missing`.

Supplier assessments use the same table (supplier-assessment spec). A questionnaire sent is `pending` while it waits, `overdue` past its date, `missing` once answered and not evaluated, and `done` when evaluated. A risk level is `done` when low, `pending` medium, `missing` high and `overdue` very high. A level never stands alone: its page shows both factors and each answer behind it.

An uploaded evidence file's malware scan uses the same table (evidence-malware-scanning spec):
- being scanned: `pending` ("Being scanned");
- blocked as possible malware: `overdue`;
- could not be scanned: `missing`;
- no threats found: `done`.
Only `done` and the development store's "Not scanned" offer "Download".

A webhook uses the same table (api-integrators spec): an address that works is `done`, one failing `missing`, one paused `overdue`; a notice delivered is `done`, one waiting or cancelled `pending`, one that ran out of attempts `overdue`. A Slack or Teams channel or account (chat-notices spec) uses it too: one that works is `done`, one paused `overdue`.

**Records-page pattern (console-unification spec, replaces the record summary of #240).** Policies, access reviews, training, incidents, suppliers, internal audits, continuity, privacy, governance and integrations share one pattern, drawn by `RecordSummary` (`components/record-summary.tsx`) and nothing else:
- **Sentence:** one line, led by the register's state badge ("Needs action", a clock's countdown, or "Nothing pending"). It names only the figures that need action, inline: "1 policy with an overdue review and 1 policy not approved."
- **Nothing to do:** the sentence says why, with no figure.
- **No tiles:** no figure tiles, zeros or totals.
- **Order:** the register panel follows the sentence and is the page; creation forms come last. No sentence while the list loads, fails or is empty.

The home's "Records" reads each register with the same function (`useRecordStates`), so its badge and sentence match the page's.

**Risk register (risk-register spec, #603).** One "Risks" entry holds the register and the system analyses. Its page is a records page: the sentence, the register, the analyses, the limit, then the form.
- **Map:** residual impact by likelihood, a table whose every cell writes its level. The top level takes the danger ground and the next one the warning ground, so the tint only repeats the word. A cell with risks holds a button that filters the list. A phone shows only the cells that hold a risk.
- **State:** `missing` without an evaluation or when accepted above the limit, `overdue` above the limit or past its review, `done` within the limit, `pending` when its category has no limit. "No limit" is never shown as acceptable.

**Long records and official text (privacy-register spec).** A record with many written fields (`.record-facts`) is a list of label and value rows, one per line, with "Not recorded" for what is empty. Its form groups the fields under short headings (`.form-group`) and never asks for what the chosen role does not need. An official text sits one disclosure away from the option it explains (`OfficialText`), with its citation, and is marked `lang="es"` when it is published only in Spanish. A page that explains the law carries `LegalNotice`, which says whether a qualified person has reviewed the explanation.

**Home (console-unification spec, owner decision 2026-11-24: "Lista de tareas").** The organization's home answers "what do I do now":
1. the page header, with the organization name and the refresh action, and no summary sentence;
2. "Now", the queue: its first task large, as one link drawn with its button, then the rest, which gives way to the menu when the menu shows the queue (`queue.md`). Legal clocks come first, then overdue items, then my measures due this week, then the rest; within each group, soonest first;
3. getting started: the full checklist below 5 of 7 steps, one line ("6 of 7 · Invite your team →") from 5, nothing at 7;
4. "Frameworks": one ruled line per framework, its name as a link and its state. The lead framework's measures assessed is the key figure;
5. "Records".

No KPI strip, team chart, activity feed or scan list: their pages are in the navigation. A figure appears once per screen.

**Records at a glance.** When work is underway, the overview has a "Records" table, in the fixed order policies, access reviews, training, incidents, suppliers, internal audits, continuity, risks, privacy, and governance once an objective or a meeting is recorded. Only what needs something, or has work open within its dates, takes a row (#756): it links to its page and repeats the lead sentence of that page's record summary, with a badge only when something is late or an incident's legal deadline is running. The others are named and linked below the table, in one line for "Nothing pending" and one for "No records". While an incident's notification clock runs, the incidents row shows the `clock` severity with its countdown, never "Nothing pending". A row that is loading or failed says so and claims no state.

**Records (#844, `docs/specs/queue.md` part 2).** `/app/records` is one table of every register, under the headings of the menu (`.records-shelf`, a row of the table, so the columns line up). The order never follows the state. Each row has the sentence and the badge of its own page; an empty one is muted and has no badge. Above, one record summary for all of them.

**Stories (landing-legal A6 and A8, #588, #706).** Two, on the public content column, light only: the home tells an audit rehearsal with 80 sheets of six frameworks, and `/ens` tells the 73 measures.
- **Stage:** one sticky stage behind the scenes. The sheets never change identity. The home: loose, ten drawn, asked, answered, repeated, sorted by framework. `/ens`: loose, sorted into their official groups, filtered by category, one opened, coloured by state, gathered into the dossier.
- **Code:** the geometry is pure (`stage-layout.ts`, with `rehearsal-layout.ts` and `story-layout.ts` for each story); one engine (`use-stage.ts`) runs both from a script of scenes, follows the page's own scroll and writes only transform and opacity.
- **Directions (A12, #868):** the reader scrolls down and the stage moves in every direction, each for a reason. Sheets arrive from several sides and turn in the air; one turns over when its state changes; the question's card opens out of its sheet; question, answer and repeat pass sideways like a film; the camera draws back to the six frameworks. At rest everything lies flat, and nothing crosses the copy on the way.
- **Cards:** a card over the stage is never cut. On a phone, and on any screen short of room, it drops its details in steps (`data-tight`), never a part of a line.
- **Still version:** without motion, scripting or 30rem of height, each scene shows its own static figure. The stage is hidden from assistive technology.
- **Then, on the home:** a row per framework, the other registers, why Grulla for each reader, the questions, and the close on the CTA yellow, the one place the page is all colour. On `/ens`: the audit cycle, the categories, the questions and the list.
- **`/frameworks/<slug>` (A8, #707):** one component for every framework but the ENS, fed by its pack: what Grulla does, the requirements by group, one shared record, scope and limits. The draft notice stands beside the request.
- **Other registers (A7, #685):** tabs beside one product view, a column on a desktop and one scrolling row on a phone. The views take their columns, states and sentences from the console's messages. The selected tab has the highlighter and a rule.
- **`/ens-check` (A7, #686):** the assistant's five questions beside the scale of harm, then the measures under their official groups.
- **`/product`, `/audit-rehearsal`, `/auditors`, `/contact`, `/help` (A9):** the subpage frame, with its index and bands. On `/product` a register's table always sits on the right, wide enough for its columns. Help answers are the landing's disclosures, one topic per band.
- **Sample data:** one "Sample data" per product view group. Official text is not sample data.
- **Shadow:** one soft shadow (`--color-shadow`), only under the sheets of the story. The rest of the system stays flat.

**Objections in the margin (`components/margin-document.tsx`, `queue.md` part 3).** An audit rehearsal is read on the measure's page of the dossier. The page is a bordered sheet; the sentence objected to is marked with the accent and a number, and the objection with the same number stands beside it, answered there. The sheet is cut after each marked sentence, so below 46rem of its own width the objection follows the sentence. The mark says "asked about", never "wrong": no danger colour. What no sentence says goes below the sheet, as rows.

**Measure sheet (shared, `components/measure-sheet.tsx`).** The one view of a measure in the product (console-unification part 4). One anatomy: the code and title with the state, then two columns that sit side by side from 48rem of the sheet's own width, the record (the organization's own assessment, then the guide's expected evidence) beside the law (the official text as a ruled quotation with `lang`, then its source link). Two modes, never a third:

- *Sample* (no `row`): an open, static `article` for public pages (`/product`), inside a product frame, so its section labels are not headings. The record is sample data and names the Grulla team, never a person; the official text is an excerpt from the catalog at build time (`lib/catalog/ens-story.ts`), its last paragraph highlighted.
- *Console* (`row`): the register's disclosure row (`details.requirement-row`, `id="req-<code>"`, opened by a `#req-<code>` link). The record holds the inline self-assessment form (owner and due date, an agent's proposal, the form or the recorded fields); the law holds the official selection table, the applicability and the full official text behind a disclosure. The configurations, with the evidence panel and the manual review, sit below both columns as one disclosure; recorded results (meaning and next step) sit with them when the register leads. On the measure's own page (`row.page`) the page's title is the measure's name, its code and state stand below it, and the sheet is an open `article` that cannot close. The selection table is headed by the first line of the official applicability paragraph; the whole paragraph opens with the official text.

Its parts are shared too, so no other component draws them: the state badge (`AssessmentState`), "Your self-assessment" with the proposal from the official tables (`AssessmentIntro`), the recorded fields (`AssessmentFields`, also used by an agent's proposal) and the official text (`OfficialText`). The expected evidence (`expected-evidence.tsx`) has three variants: a disclosure in the console, open in the sample, and print in the dossier.

**Mapping table (shared, `components/framework-mapping.tsx`).** One common control and the requirement it answers in each framework, several where the pack maps several. Signed mappings omit the reviewer's name; draft ones say that they are drafts (A8). A `table-region` data table with the `public-table` look (the portfolio sample uses it too): it stacks by its own width on a phone. References link to the official source and stay in the source's language.

**Activity.** Audit actions read as sentences; an action without a label reads "Other action", database ids are never shown. A framework reads by its name and a measure by its code and its framework. Consecutive rows that read the same are one row with its count. Legal articles read as articles everywhere, never by their catalog code.

**Loading, empty and error states.** Every page load and records list uses the shared `Loading`, `LoadError` and `Empty` components. Loading is muted status text, never an empty status region; the overview alone adds static surface-coloured placeholders. A failed load shows the error and "Try again", which refetches. The page header and breadcrumbs stay in place while a page loads or fails. A 4xx answer is not retried, and a server or network failure is retried once, so errors show within seconds. Empty states explain the absence; search can be cleared. Refresh temporarily disables its control and changes its label. Development data stays visibly labeled and synthetic framework results are not presented as ENS/NIS2 assessments.

## Brand system

Introduced with the landing (#323, landing-legal amendment A1, accepted by the owner on 2026-11-23) and adopted by the
console (#330).

**Mark.** A crane standing on one leg with a stone in its raised claw: in the bestiaries, the bird on watch
drops the stone if it falls asleep, and the noise wakes it. Original work, in `apps/web/public/brand/grulla-mark.svg`
(fixed colours, for use outside the app) and `BrandMark` in `@atesta/ui` (`currentColor` plus the stone).
- **Size:** the whole crane from 1.5rem; below that, `small` draws the head and the stone. The small version is the favicon.
- **Colour:** charcoal on white, white on charcoal. The stone is `stone` on light ground and `stone-on-ink` on charcoal.
- **Treatment:** never without the stone, in flight, with a face, or in a state colour. In the lockup it faces the name.

**Lockup.** The mark (2.25rem) beside the live wordmark, "Grulla" in Source Serif 4 600, shown in lower case by CSS so
that assistive technology still reads a name. The lockup links home and the mark is decorative.

**Signature motif: the highlighter stroke.** One motif, used in four places only:
- the key phrase of the hero headline, as a band behind the lower half of the letters;
- the highlighted clause of the official text in a measure sheet;
- the 3rem × 4px tab on every section divider;
- the 3rem × 3px tab under the ink bar of every product frame.

It never marks state; status keeps its icon and label. On load it draws once, left to right; reduced
motion shows it drawn.

**Ink band.** The landing opens on ink. On other public pages ink is the closing band, which ends on a hairline in `--color-on-ink-muted` so it never merges with the ink footer. Muted text on ink uses `--color-on-ink-muted`, focus rings are white. The assistant launcher keeps a 2px keyline, so it stays visible on ink.

**Titles and quotations (public pages).** Titles and the law's own words are both set in Source Serif 4. A quotation always carries its quotation marks or its rule, and its source, so it is never taken for our copy.

| Role | Face | Size |
|---|---|---|
| Hero headline | Source Serif 4 600 | up to 4.5rem, tracking -0.035em, about 14ch |
| Section titles | Source Serif 4 600 | up to 3.25rem, at most 16ch |
| The law's words | Source Serif 4 400 | up to 2.375rem |
| Text and UI | Figtree | 1rem |
| Measure codes | IBM Plex Mono | 0.8125rem and up |

The floor stays 13px at rest; tiles scaled by the story are decoration.

**Colour roles (public pages).** The console's neutral palette, light whatever the OS theme.

| Role | Token | Value |
|---|---|---|
| Ground | `--color-bg` | #f6f7f9 |
| Panels and frames | `--color-panel` | #ffffff |
| Ink, text, the primary button and ink bands | `--color-fg` / `--color-ink` | #1d1f22 / #26282b |
| Muted text | `--color-muted` | #565a60 |
| Highlighter, the motif | `--color-accent` | #c5efdf |
| Mint, the request on ink and the landing's close | `--color-cta` | #87d7be |
| Links; focus | `--color-link`; `--color-focus` | #33373c; #26282b |
| Muted text on ink | `--color-on-ink-muted` | #c9ccd0 |

Every pair is checked by `tests/unit/contrast.test.ts`.

**In the console (#330).** The motif is used sparingly:
- **Top bar:** the lockup on ink (mark at 1.5rem, wordmark Source Serif 4 600).
- **Page titles:** the highlighter tab under every page title.
- **Key figure:** one per page, the home's measures assessed (on the lead framework's line). In light mode it gets the band behind ink. In dark mode it is set in the accent with no band. In print it is plain.

**Public pages, shared craft.**
- **Wrapping:** body text never breaks inside a word (`overflow-wrap: break-word`; the console keeps `anywhere` so long names can shrink their cell), and paragraphs use `text-wrap: pretty`.
- **Free corner:** the bottom-right corner stays free for the assistant launcher. On phones it is the seal alone, and on the landing it stays faded (still focusable, shown on focus) until the story has scrolled away, where scroll timelines and motion are available.

**Product frames.** Every product view on public pages sits in a frame: an ink bar carrying the mark,
the context and a "Sample data" label while the fixture is illustrative.

## Public site (#371, landing-legal amendment A3, accepted 2026-11-23)

The product is the proof. Every public page shows Grulla at work in neutral grounds, ink and the
highlighter, with one motion language. Honest facts replace logos and testimonials.

**Chrome**
- **Header:** the lockup, then the menus. Producto, Normas and Docs open panels of links with a one-line
  description each; Seguridad and Consultoras are plain links. Then
  the language switcher, Entrar and Solicitar acceso.
  - It is sticky on the page ground with a hairline. It hides on scroll down and returns on scroll up,
    never under reduced motion.
  - Panels are disclosure buttons with `aria-expanded`; Esc and an outside click close them.
- **Footer:** an ink band with the lockup, "Audit readiness. It does not certify compliance.", five columns (Product, Frameworks, Free without an account, Resources, Legal) that reach every page of `content/pages.json`. No proof strip (owner, 24/11/2026).
- **Links:** public pages link with plain anchors, so each navigation is a document load. That
  lets cross-document View Transitions morph the lockup and the page title, and nothing else: the rest
  of the page takes a press from the start. The console runs none (issue 709). Reduced motion or no
  support: a normal load.

**Space**
- **Between sections:** `--section-space`, 2.5 to 4 rem, on every public page. A section is its content, not the air around it.
- **Heading and copy:** beside content that fills the rest (`.landing-split`, `.framework-split`, 4 to 8), or side by side over
  content that takes the whole width (`.wide-head`). Never a short heading alone over half an empty screen.

**Honest proof**
- **No proof strip:** the owner removed it on 24/11/2026 (landing-legal amendment A5). Facts
  stay where they belong: the BOE text on the landing and /ens, read-only access, hosting and the
  AI rule on /security. No person's name appears on a public page; the reviewer is "el equipo de
  Grulla".
- **Customer logos:** a data file (`content/customers.json`) whose entries need a written-permission
  reference. The section does not render while the file is empty.

**Motion tokens**
- **Easings:** `--ease-decisive` (in-out) for entrances and stage changes, `--ease-soft` (out) for
  hovers, `--ease-entrance` (out) for figures and bars. Nothing overshoots (A4): the spring token is gone.
- **Durations:** 180 ms hover, 600 ms stage, 900–1400 ms entrances.

## Voice

Console and public copy address the reader as "you". The Spanish of what leaves Grulla says "tú", never "vosotros" or "usted" (owner decision 2026-11-24). Plain statements over slogans and triads. "Owner" names whoever is in charge of a measure; "processor" stays reserved for the GDPR processor. Policies, access reviews, training and incidents are "recurring records" (in Spanish "registros periódicos"), never "routines" or "rutinas" (#423); API identifiers such as `routines:write` keep their names.

## Do's and Don'ts

### Do:
- **Do** reuse semantic colors and their paired dark-mode overrides from the stylesheet.
- **Do** keep keyboard focus visible, labels explicit and reduced-motion behavior intact.
- **Do** preserve record provenance, text statuses and the distinction between missing results and zero values.
- **Do** let long names wrap and stack supporting dashboard content below the ledger on smaller screens.

### Don't:
- **Don't** nest panels, or turn each row inside a panel into its own card; rows inside a panel stay ruled (console-shell spec). Inside a panel, figures are a ruled definition list (`.stat-tiles`), never a bordered or filled box; the only filled areas inside a panel are the `surface` level (table headers, hover, inline forms) and notices.
- **Don't** use status color alone to convey an outcome or replace recorded results with decorative scores.
- **Don't** promote future landing-only colors, entrance animations or product views into implemented tokens.

Documentation evidence: source files above; `framework-ledger.tsx`, `overview-dashboard.tsx`, `scan-history.tsx`, `organization-nav.tsx`, local-font declarations and shared control usages; final screenshots at 1440px light, 375px light, 1280px dark and 524px light. The independent finish review reported ship. No new design decisions or detector claims are introduced here.

Not canonized: landing-planned closing-CTA yellow and entrance motion are absent from the shipped styles; the declared but unused large radius is omitted from this reused-system record. No implementation repair was made during documentation. The optional design engine is unavailable; the sidecar follows the shipped schemaVersion 2 reference, without fabricated tonal ramps or runtime-validation claims.
