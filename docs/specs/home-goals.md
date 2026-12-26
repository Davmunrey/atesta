# Spec: audit date, followed frameworks and one list of work (2026-12-24)

- Issues: #576 (audit date, pace, weakest areas), #577 (Mi trabajo complete), #578 (frameworks followed).
- Builds on `readiness-cockpit.md`, `rbac.md`, `console-redesign.md` and `guided-work.md`.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one).
  The owner chose the next phase with the direction of #570 on 2026-12-24.
- Owner request, 2026-12-24: "Respecto a funcionalidades, Dashboard, mejoras y facilitación, como si fueras un cliente".

## Problem

The home says how many measures are assessed, not whether that is enough for the audit's date or where most is left.
Every organization sees every framework, and a person's pending work is split between the home and "Mi trabajo".

## Acceptance criteria

**Audit date, pace and areas (#576)**
- [ ] An admin records, changes or removes the date of a framework's audit on the home.
- [ ] The home shows the days left, the open measures (not implemented and not "not applicable") and how many a week that
  takes: open measures divided by the weeks left, rounded up, with less than a week counted as one. A past date says so.
- [ ] The home lists up to three of the pack's own groups with the most open measures, each with its counts and a link
  that lands on the group.
- [ ] No forecast and no score (ADR-005).

**One list of work (#577)**
- [ ] "Mi trabajo" shows the person's open measures and, apart, the organization's routines that need someone, saying
  that routines have no assigned person. Finished and not applicable measures leave the list.

**Frameworks followed (#578)**
- [ ] An admin ticks the frameworks the organization follows. By default all are, and at least one stays ticked on screen.
- [ ] One not followed leaves the home, the checklist, the tasks, "Mi trabajo", the client portfolio and the reminders. On
  "Marcos" it folds at the end, still reachable. Nothing recorded is deleted and no score changes.
- [ ] Each change writes the audit event `framework.goal_set`.

- [x] An organization that has chosen does not follow a framework that arrives later until someone chooses it. One that
  never chose follows every framework, new ones included. Setting an audit date is not a choice (#840).

**What the choice reaches (#738, #739)**
- [x] A significant incident starts the reporting deadlines of the followed frameworks only: on the incident, the home, the
  plan, the portfolio and the emails. A personal data breach keeps its deadline whatever is followed, because that duty does
  not depend on choosing a framework. A deadline already met stays, and the incident names the frameworks left out.
- [x] The record stays honest: a closed incident and its closing evidence name the frameworks left out, the dossier of a
  framework counts its own overdue deadlines even when it is not followed, and the answer in Slack or Teams names them too.
- [x] A closed incident keeps the choice of the day it was closed. Closing asks first when a framework not followed also
  sets deadlines, and who cannot choose the frameworks is sent to an administrator.
- [x] Following a framework again brings its deadlines back. What fell due meanwhile is told at once, and only once.
- [x] Among the frameworks with recorded work, the home leads with the one audited next (today counts). With no audit to
  come, it leads with the one furthest along.

## Out of scope

- Several audits per framework, and reminders of the audit date.
- An owner for routines: it needs a decision on who may assign them.

## Design notes

`framework_goals` is a tenant table with RLS (rule 3), append-only. No row means followed and
no date. A row that changes what is followed is a choice, and keeps in `offered` what was followed
until then. A framework that is in no such list and has no row arrived later, and is not followed. `POST /api/v1/orgs/{org_id}/frameworks/{framework_key}/goal` is admin only. No framework-specific code (ADR-011).

## Test plan

Database tests for the route, roles, isolation and each list that skips a framework not followed; unit tests for the
pace, the areas, the choice and Mi trabajo; one browser test that sets a date and stops following a framework.
