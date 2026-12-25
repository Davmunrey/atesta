# Spec: monthly report for management

- Issue: #204. Builds on `readiness-cockpit.md`, `recorded-routines.md`, `auditor-dossier.md`, `insights.md`.
- Status: built. Its issues are closed and the code is in `main` (2026-12-25; the criteria below were
  not checked again one by one).

## Problem

In ENS SMEs, IT does the work and management reads a summary and signs. The dossier is per
framework and long. Management needs one page a month: what was done, where things stand, and what
falls due.

## Acceptance criteria

- [ ] **Endpoint:** `GET /orgs/{org}/report?month=YYYY-MM`. Any member may read it, auditors
  included. The month defaults to the current one; a malformed or future month gets 422.
- [ ] **Done in the month,** counted from the audit log within the month (Europe/Madrid boundaries):
  - measures assessed and assessments reviewed;
  - evidence recorded, by people and by tools;
  - policies approved, access reviews closed, trainings closed;
  - incidents recorded and closed, and incident notices recorded, late ones included (issue #669);
  - people who joined.

  Counts only: no names, no content.
- [ ] **Status now,** per framework in progress: assessed, implemented, overdue, and the last
  security officer review. The report says this is the current status, not the status at the end
  of the month.
- [ ] **What falls due:** the same items as "Ahora" (routines/due).
- [ ] **Opening it** records `organization.report_viewed`.
- [ ] **Web page** `/app/report`, for every member:
  - a month picker;
  - the three sections;
  - a "no es una certificación" line;
  - a signature block at the end, and a clean print, as in the dossier.

  Linked from the side menu and from the overview. ES and EN.

## Amendment 1: risk, change and email (#607, 2026-12-24)

The report says what happened, not whether the month went better than the ones before, and nobody
gets it unless they open it. Assessments are append-only, so the status at the end of a past month
is replayed from them and needs no snapshot.

- [ ] **Status at the end of the month,** per framework in progress: measures assessed and
  implemented as they stood then, with the change since the end of the month before. The current
  month reads up to now. Overdue measures and the last review stay as of today, and the page says so.
- [ ] **Six months:** what was done in the month asked beside the month before, and the measures
  implemented at the end of each of the last six months.
- [ ] **Risk, one section:** the open risks of the register by category: how many, above the limit
  management set, not evaluated and with an overdue review. A category with no limit says so and
  never reads 0. Then each risk above the limit with its residual level and treatment, and how many
  await a decision. All as of today. After it, each risk analysis in force, with its residual risk
  by level and its next review, and those still open. A key with `reports:read` reads the same
  report, these titles included. The method's own level names are used; there is no overall risk figure (ADR-005).
- [ ] **Corrective actions** open and overdue today, and closed in the month. **Objectives** open:
  last value against target (governance spec).
- [ ] **Left out when empty:** risk, corrective actions and objectives have no section until
  something is recorded.
- [ ] **Email `monthly_report`:** at 08:00 Europe/Madrid on the first of the month, about the month
  that ended, to owners and administrators, in the organization's language. Counts and a link to
  that month's report, never titles or names. Once per person and month: a job that could not run or
  a mail outage is made up for until the third day. It can be turned off per person, like the weekly
  summary. Nothing is sent for a month with no activity in an organization with no framework in
  progress. The weekly summary no longer links the report, so nobody is told twice.
- [ ] **The link** `/app/report?org=…&month=YYYY-MM` opens that month.

## Amendment 2: what management reads first, and one page (#625, 2026-12-24)

A director reads the first three lines. They were a signature block and a grid of counts.

- [ ] **The essentials** open the report, from recorded data only:
  - *where we stand:* the lead framework (the one the home leads with), its measures implemented, the
    change since the month before, and how many of them have no evidence;
  - *what got worse:* fewer measures implemented, more incidents than the month before, and items
    that fell overdue in the month and are still open, corrective actions and measures included;
  - *what needs a decision,* as of today: policies, continuity plans and minutes to approve, risks
    above the limit to treat or accept, complete risk analyses to accept, and objectives past their date.

  Each names its figure and links to the page that settles it. With nothing to say, it says so.
- [ ] **Without evidence:** beside the measures implemented, how many have none: no evidence on any of
  their common controls (ADR-011), a file with malware not counting, and none cited by their assessment, replayed at the end of each
  month like the rest. Every page that says this figure reads `compliance/coverage.py`.
- [ ] **Order:** the essentials, frameworks, what was done, then the detail. The signature is last.
- [ ] **One page:** a second version with the essentials, the frameworks and the counts, and no title
  written by a person, which could name one. It prints on one A4 page for an organization with up to
  three frameworks in progress.

## Amendment 3: the first report of a new company (#702, 2026-12-25)

- [ ] **Chosen and not started:** while no framework is in progress, the report names those the
  organization chose (a goal with "followed", never one nobody set) and links to the one the home leads with. With nothing chosen it says so.
- [ ] **No month before:** in the month the organization joined, "what got worse" says that there is
  no earlier month to compare with, unless something did get worse.
- [ ] **The picker** offers no month before the one it joined in. A month in the address still opens.

## Out of scope

- Sending it to people without an account.
- Status of anything but measures at the end of a past month.

## Test plan

- **Postgres:**
  - counts within the month and none from the next month;
  - another organization's events never appear;
  - 422 on a bad or future month;
  - auditors read it;
  - the audit event is written.
- **Web unit:** the sections, a month with no activity, ES and EN.
- **e2e:** the page at 375 and 1280 pixels, with axe.
