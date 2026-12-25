# Spec: employee training and reports

- Issue: #823. The three parts share their links, their list and one migration. Builds on `recorded-routines.md`, `written-policies.md`, `notifications.md` and `english-only.md`.
- Status: built. The owner accepted ADR-012's amendment on sealed links on 2026-12-25.

A training used to be a link to the organization's own document and a count of who said they read it. Grulla could not say who
was missing, had nothing to read, checked nothing and reminded nobody; and an employee who saw something odd had nowhere to say
it. People who work for an organization still need no account for any of this.

**What Grulla never does:**
- decide whether a measure is met (ADR-005) or whether a report is an incident;
- read a directory to know who works there: an administrator writes the list;
- claim that its guides were reviewed: they say they are general guidance until `reviewed_by` names a person.

## Part A: people and reminders

- [x] **The list (admins):** name, work email and team, pasted as lines or from a CSV file read in the browser. The email
  identifies a person: adding one again updates the name and the team. At most 1,000 people, and 25 without a contracted plan, so
  that nobody uses a trial to write to strangers: without a plan, someone taken off the list still counts.
- [x] **Someone leaves:** no more emails, their links stop working and nobody counts them as missing. What they completed stays.
- [x] **Who a training is for:** everyone on the list, some teams, or whoever has the link, as before. The first two make it
  *addressed*: each person has a row, and whoever joins the list later gets the open trainings that are for them.
- [x] **Who is missing:** the training shows each person, those missing first, with their best result, their attempts and the last
  email. Closing it records on `ctl.people_awareness` how many it was for and how many completed it.
- [x] **The shared link proves nobody:** whoever has it can type any name. For someone on the list, only their own link completes a
  training. What is typed in the shared one is shown and counted apart, also in the evidence, and stops neither their emails nor
  their own link. Someone who was sent their own link and
  did not use it is still missing. Without mail the shared link is the only way, so nobody is asked again, but it is still told
  apart, as in the dossier.
- [x] **Emails:** one when the training starts and a reminder every week, every month or never, only to those missing and only
  until the closing date. Each carries that person's own link. The worker sends at most 50 in a job and queues the rest behind
  other work. Mail that is down is tried again; an address refused does not stop the others, and an account refused marks nobody as written to.
- [x] **A limit each day:** 2,000 training emails for an organization, and 25 without a contracted plan. The rest wait for the next
  day's job, if the training is still open. A training for people on the list lasts a year at most. Nobody is written to while the organization is stopped, its
  trial has ended without a plan or it has asked to close.
- [x] **Without mail** (no notifications key) everything works with the shared link, and the page says so.
- [x] **The rehearsal** asks about the last addressed training that some did not complete (`training_missing`).

## Part B: guides, questions and policies

- [x] **Grulla's guides:** eight, in English and Spanish, each with its points, an invented example and four questions with
  three options. They are files in `compliance/training_guides/`, serve a common control and name no framework (rule 9).
- [x] **What a training holds:** any of the guides, the organization's approved policies written in Grulla, and a link to its own
  material; at least one. A policy is read in the version approved when the training was created.
- [x] **The page (no account):** one part at a time, then the answers are sent together. 75% right passes. The page never carries
  the right answers; the reply says which were right and why, and asks again only those that were wrong. Only a pass is recorded as
  completed, and every attempt is kept.
- [x] **A reload loses nothing:** the answers and the part stay in the tab until the training is passed. So does what is typed in a
  report until it is sent. The cookies page says so.
- [x] **Limits:** 20 attempts for each person and 10,000 for each training, counted apart for the shared link, where anyone can
  type a colleague's email. The shared link takes 1,000 completions; people's own links are limited by the list.
- [x] **Closed means closed:** an answer that arrives while the training closes is refused, because the evidence is already written.
- [x] **Language:** the one the organization speaks to its employees.

## Part C: reports from employees

- [x] **One link for the organization (admins):** opened, replaced or closed from Incidents. Replacing it stops the earlier one at
  once. Each training offers it too, so replacing it does not shut out someone who has a training's link: the page says to close that training.
- [x] **The form (no account):** what happened, when it was noticed and, if they want, a name and how to reach them. It tells them
  to call as well when it is happening now, and not to write passwords.
- [x] **What arrives is untrusted text** (rule 5): shown as text, and in no log, email or audit event (rule 2).
- [x] **Deciding (contributors and admins):** it becomes an incident, whose time of awareness starts as the moment the report
  arrived and can be changed, or it needs nothing more, with a reason. Once, and append-only.
- [x] **Notice:** `employee_report`, optional, to owners and administrators, at most one an hour. The home shows how many wait.
- [x] **Limits:** 60 an hour and 200 waiting for each organization, about something noticed in the last ten years. Past them the page says to call.

## Links

`SealedLinks` seals the organization and the row under `ATESTA_NOTIFICATIONS_KEY`, bound to a purpose, so nothing about the link is
stored and an email can carry it again. The token travels in the fragment and in request bodies, never in a query (400), and a body over 64 KiB is refused before it is read (413). The
pages are served with `Referrer-Policy: no-referrer`. A stopped organization answers as a closed training or an invalid link.
Changing the key stops every link: the organization's report link is copied again and reminders carry new ones.

## Privacy

Grulla keeps, for the organization, each employee's name, work email, team, completions and attempts. The organization decides who
is on the list and answers for telling them. Someone taken off the list stays in the records of the trainings that were for them. Everything is in the organization's export and is erased with it.

## Out of scope

- Reading people from Microsoft 365 or Google: the connectors read no list of names for this today.
- Simulated scam emails: Grulla sends no deceptive message.
- A course editor, video and certificates.

## API

- `GET /orgs/{org}/training-guides`; `GET`, `POST` and `DELETE /orgs/{org}/training-people`.
- `POST /orgs/{org}/training-campaigns` takes `guides`, `policy_ids`, `audience`, `teams` and `remind`. The API for integrators
  keeps its contract: its trainings are a link to material, and it gives counts, never names.
- `POST /api/v1/training/link` and `/acknowledge`; `POST /api/v1/employee-reports/link` and `/employee-reports`.
- `GET /orgs/{org}/employee-reports`, `/link` (`POST`, `DELETE`), `/{id}/incident`, `/{id}/dismissal`.

## Test plan

- **PostgreSQL:** `test_employee_training.py`, `test_employee_reports.py`, and `test_audit_rehearsals.py` for the rehearsal.
- **Content:** `test_training_guides.py`.
- **Web unit:** `employees.test.tsx`, `outgoing.test.tsx`.
- **e2e:** `routines.spec.ts`, from the list to an incident, with axe at 375 and 1280 pixels.
- **Not covered:** delivery by a real mail service, and a native or expert reading of the guides.
