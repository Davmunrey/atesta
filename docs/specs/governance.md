# Spec: governance (objectives, committees and management review)

- Issues: #604 (objectives), #605 (committees, minutes and decisions), #606 (management review).
- Builds on `internal-audits.md`, `risk-analysis.md`, `requirement-register.md` (corrective
  actions), `supplier-register.md`, `auditor-dossier.md`, `management-report.md` and
  `notifications.md`.
- Owner request, 2026-12-24: "Ponte con todo lo que queda para ser GRC tool".
- Status: built (2026-12-24)

## Problem

Management sets objectives, meets, decides and reviews how security is going. Atesta holds the
facts those people need (measures, risks, audits, incidents), but the objectives live in a slide,
the minutes in a folder and the yearly review is collected by hand from every register.

Requirements that ask for it, all mapped to the common control `ctl.security_governance` in
`catalog/frameworks/iso27001_2022/mappings.yaml`: ISO/IEC 27001:2022 5.1, 5.3, 6.2, 9.1, 9.3.1,
9.3.2 and 9.3.3. The registers are generic (rule 9): an indicator read from a self-assessment names
its framework as data, and no table, column or code path names one.

**Small organizations.** Governance is one entry in the menu and one page. Nothing about it shows
on the home, in the monthly report or in the dossier until something is recorded. No committee is
needed to record a meeting, and a management review needs only its date to start.

**What Atesta never does (ADR-005):** set a target, judge whether an objective was a good one,
draw the conclusion of a review or decide for a committee. It compares a value with the target a
person wrote, and lists recorded facts.

## Acceptance criteria

**Objectives (#604)**
- [ ] **Set and change (admins):** what is wanted, the indicator, its unit, "at least" or "at most"
  a target, the date, an owner who can contribute, and every how many months it is measured. Every
  change is a new version; saving without a change records nothing. Once it has values, its unit and
  source stay (409 `compliance.objective_measured`): an old value would be read in the new unit.
- [ ] **Measure (contributors and admins):** a value, its date (not in the future) and a note.
  Append-only: a second value for the same date corrects the first, which stays in the history.
- [ ] **Read from the self-assessment:** an indicator can instead be the share of a framework's
  applicable measures that are implemented, or of all its measures that are assessed. Atesta
  computes it from the register now and at each month's end; nobody enters it and a manual value is
  refused (409 `compliance.objective_automatic`).
- [ ] **Close (admins):** achieved, not achieved or dropped, with a note. A closed objective takes no
  values and no changes (409 `compliance.objective_closed`) until it is reopened. Closing it as
  achieved or not achieved writes an evidence statement on `ctl.security_governance`.

**Committees and meetings (#605)**
- [ ] **Committee (admins):** a name, its purpose and who sits on it. Every change is kept. It can be
  marked as no longer meeting.
- [ ] **Meeting (admins plan it):** a title, a date and, if any, its committee, whose members are
  offered as attendees. Contributors and admins write the attendees, agenda and minutes until it is
  approved. Only an admin changes the title, the date or the committee
  (403 `compliance.meeting_admin_plans`), cancels, with a reason, or resumes.
- [ ] **Two people writing at once:** a save names the version it started from. When someone else
  saved in between it is refused (409 `compliance.meeting_changed`) and nothing is lost.
- [ ] **Decisions (contributors and admins):** recorded until the approval, and withdrawn when they
  were a mistake. An admin turns a decision that needs work into a corrective action with an owner
  and a date, before or after the approval. It follows the corrective actions spec from there: there
  is one list of work, not a second kind of task.
- [ ] **A change never undoes another:** saving an objective, a committee or a meeting names the
  version its form was opened on, and is refused with 409 when someone changed it meanwhile.
- [ ] **Only what was read is approved:** an approval names the version and the decisions on screen.
  If either changed, it is refused (409 `compliance.minutes_changed`) and the page shows the new text.
- [ ] **Approve (admins), once:** who approves the minutes and when. It needs a meeting date that has
  arrived, attendees and minutes (409 `compliance.meeting_incomplete`). From then on the meeting is
  fixed (409 `compliance.meeting_approved`) and an evidence statement is written on
  `ctl.security_governance`. The next meeting can be planned in the same step: it copies the title,
  committee and attendees.

**Management review (#606)**
- [ ] A management review is a meeting of its own kind. Its page shows, from the records:
  - the decisions of the previous approved review and the state of their actions;
  - each framework in progress: measures assessed, implemented and overdue;
  - corrective actions: open, overdue, and closed since the previous review;
  - internal audits concluded since then, with their findings;
  - incidents since then, and those still open;
  - the open risks of the register by category, those above the limit, and how many await a decision;
  - the risk analyses in force: residual risk by level and next review;
  - suppliers in use, critical ones, and those never reviewed or overdue;
  - services in the continuity register, when there are any;
  - objectives: last value against target.

  "Since" is the date of the previous approved review, or twelve months before this one.
- [ ] A person adds what Atesta cannot know: changes in the context, feedback received and
  opportunities for improvement.
- [ ] Approving it keeps those figures as they were. The page then shows the kept ones, with their
  date, and never recalculates them.
- [ ] The page prints without forms, with the approval, as in the dossier.

**What falls due**
- [ ] `GET /orgs/{org}/routines/due` adds, within 30 days or past:
  - `meeting`: a meeting neither approved nor cancelled, on its date;
  - `objective`: an open objective, on its date;
  - `objective_check`: an open objective with a manual indicator, on the date its next value is due.
- [ ] They show in "Ahora" and in the monthly report. The daily digest and the weekly summary count
  them, and an objective's owner gets its notices.
- [ ] The auditor dossier lists the open objectives and the meetings approved in the last year.

**Everywhere**
- [ ] Every table has RLS on `organization_id`; another organization's record is 404. Auditors read.
- [ ] Audit events: `objective.created`, `.updated`, `.measured`, `.closed`, `.reopened`;
  `committee.created`, `.updated`; `meeting.created`, `.updated`, `.decision_recorded`,
  `.decision_withdrawn`, `.decision_actioned`, `.approved`. They carry no title, name or free text.
- [ ] Every text in Spanish and English.

**In view (design audit, 2026-12-24)**
- [ ] The summary line counts the open objectives off target, as their badges do: a fact, not a
  judgement (ADR-005).
- [ ] Recording a value or a decision opens its form from a button. On a phone, the figures of a review
  open from one too; on paper they are always there.

## Out of scope

- Electronic signature of minutes. The approval records who approved and when.
- Inviting people to a meeting by email or calendar.
- Attaching files to a meeting.
- Objectives, meetings or reviews written through API keys or the MCP server; they read what falls
  due through `list_due`.

## Design notes

Module `compliance`. `objectives.py` and `meetings.py` hold the registers. `management_facts.py`
reads the facts that the management review and the monthly report share, so both say the same.
`packages/core` gains `history.counts_at`: the state of the assessments at given moments.

Nine tenant tables: `objectives`, `objective_versions`, `objective_measurements`, `committees`,
`committee_versions`, `meetings`, `meeting_versions`, `meeting_decisions` and `meeting_approvals`.
All are append-only except `meeting_decisions`, updated once to withdraw a decision or to name its
corrective action. The figures a review keeps are JSON in `meeting_approvals`.

## Test plan

- **Core unit:** the state at a moment, before the first assessment, and an assessment changed later.
- **Postgres:** roles, isolation between organizations, history, automatic indicators, closing and
  reopening, the save that names an old version, approval and what it fixes, a decision racing the
  approval, the corrective action of a decision, the kept figures, what falls due, the digest and the
  dossier.
- **Web unit:** the page with and without records, the forms, the review's figures, ES and EN.
- **e2e:** set an objective, measure it, hold a management review and approve it, with axe at 375 and
  1280 pixels.
