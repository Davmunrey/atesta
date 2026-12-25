# Spec: tasks for people and a plan with dates (2026-12-25)

- Builds on `requirement-register.md` ("Corrective actions"), `risk-register.md`, `home-goals.md` and `notifications.md`.
- Issues: #678 (tasks), #679 (someone in charge), #680 (the plan).
- Status: built (in `main`, 2026-12-25). The owner, 2026-12-25: "Importante, poder añadir tareas a personas, porque al final puede que haya
  tareas delegadas no? Poner timelines, digamos que esto es como gestión de proyectos no?", and "tú siempre decides" on
  product and design (2026-12-24).

## Problem

Whoever leads compliance in a small company does little of it alone: systems, people and outside providers do most. Today
Atesta gives a person a measure, a corrective action or a risk's task, and nothing else. "Ask the provider for the backup
report" has no place. Policies, suppliers, audits and continuity plans fall due with nobody in charge. Nobody can hand on
what they were given, and no page shows who does what and by when, so that lives in a spreadsheet or a project tool.

## Acceptance criteria

**Tasks for people**
- [x] Anyone who contributes (owner, admin, member) adds a task: what, an optional detail, who does it, when it starts and
  its deadline. It needs no framework and no risk.
- [x] Whoever added a task, or an admin, changes its person and dates, drops it and reopens it. Whoever has it closes it as
  done, with a note of what was done.
- [x] Whoever has a task, a corrective action or a measure hands it to another person, with a note if it is a task or an action. The deadline
  stays: only who set the work may move it. The history keeps who had it.
- [x] A person who is given work by someone else gets a notice, at most one a day, with no title in it. It can be turned off.
- [x] An external auditor neither sees tasks nor receives them.

**Someone in charge**
- [x] An admin puts a person in charge of a policy, an access review, a training campaign, a supplier, an internal audit, a
  continuity service, a risk analysis, an incident, a meeting, a rights request or a processing activity. Whoever is in charge can hand it on.
- [x] What falls due on it reaches that person's daily digest and "Mi trabajo". Without anyone in charge it reaches
  everybody, as before.

**The plan**
- [x] Who is in charge of an incident gets the notices of its reporting clocks, like the owner and the admins.
- [x] A general task is not a corrective action: the monthly report and the management review do not count it.
- [x] "Plan" shows every open piece of work with who has it and its dates: measures, tasks, corrective actions, what falls
  due in the records, and the audit dates of the frameworks followed.
- [x] It groups by person or by month, and filters by person. Late work, and work without a person or a date, is counted
  and one click away.
- [x] Opening a line shows its detail in the side panel, where a person who may do so changes who has it and by when.
- [x] Many measures of one framework with the same person and date are one line, not seventy.
- [x] On a phone it is a list by date. With the keyboard and a screen reader, every line reads as text: the bars only repeat
  what the text says.

## Out of scope

- Dependencies between tasks, percentages of progress, hours, costs and boards. Atesta plans compliance work; it does not
  replace Jira or Planner.
- Tasks for someone without an account: a link to ask for evidence is #654.
- Any effect on a score or a measure's state (ADR-005). Closing a task proves nothing by itself.
- Recurring tasks: what recurs is already a record with its own review.

## Design notes

- **One record for a task.** A task is a corrective action with neither framework nor risk, so its history, its rules, "Mi
  trabajo" and the digest are the ones that exist. The `one_parent` constraint allows none. `starts_on` joins
  `corrective_action_updates`, with a check that it is not after `due_on`.
- **Who may.** One rule for the three kinds: whoever sets the work (an admin; for a task, also who added it) changes
  everything, and whoever has it changes only who has it.
- **`record_owners`.** A tenant table with RLS (rule 3), append-only: kind and id of the record, the person, who set it and
  when. The latest row is current. The record's existence is checked in the organization when it is written; the kinds are a
  closed list. An objective, a risk and a supplier's follow-up name their own person: there it is changed.
- **API.** `GET` and `POST /api/v1/orgs/{org_id}/tasks`, `POST …/tasks/{id}/plan|close|reopen`; `POST …/record-owners`;
  `GET …/plan`. All for contributors. The plan is read from the sources of the due digest, never stored.
- **Notice.** `work_assigned`, optional. The job carries the event's id, and the event the person's id: no titles (rule 2).
- **Audit events.** `corrective_action.*` as today, and `record.owner_set`.
- **Web.** `/app/plan`, a loose entry of the menu after "Mi trabajo". Bars are CSS over a list; no chart library.
  "Mi trabajo" and the home open a task or an action in the plan's side panel, where it is finished or handed on. "Given by
  me" is a filter by person: whoever hands work out finds it again.

## Risks

- A plan nobody keeps is worse than none. So most of it fills itself in: the dates come from the measures and the records.
- Seventy measures given to one person on one day would hide the rest. Hence the joined lines.

## Test plan

- **Postgres:** roles for each change, handing on, isolation, append-only, dates the wrong way round, the notice and its
  receiver, the digest and "Mi trabajo" of who is in charge, what the plan lists and leaves out.
- **Unit:** the time scale, the joined lines, the grouping, the filters, the texts in both languages.
- **Browser:** an admin gives a task to a member, the member hands it on, and it is closed; 1280 and 375 pixels, light and
  dark, keyboard only, axe.
