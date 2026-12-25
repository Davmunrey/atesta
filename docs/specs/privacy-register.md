# Spec: privacy (2026-12-24)

- Issues: #608 (record of processing and processors), #609 (impact assessments), #610 (rights requests) and #611
  (breaches). Builds on `supplier-register.md`, `recorded-routines.md`, `auditor-dossier.md`, `management-report.md` and
  `notifications.md`.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one)
- Owner request, 2026-12-24: "Ponte con todo lo que queda para ser GRC tool", with "Adelante con todo, tú siempre
  decides" for product choices.

## Problem

An organization that handles personal data keeps its record of processing in a spreadsheet, its processors in another,
and its requests and breaches in email. Atesta already knows the suppliers that handle personal data and the incidents
that affect it, but holds nothing of what Regulation (EU) 2016/679 (GDPR) and Organic Law 3/2018 (LOPDGDD) ask to be
written down.

This is for Atesta's customers. Atesta's own compliance as a company is not part of it.

**What Atesta never does:**
- decide whether processing is lawful, an assessment is needed, a request must be granted or a breach must be notified
  (ADR-005);
- send anything to the AEPD, another authority or the person concerned.

## Content: official texts, read from one file

`privacy_rules.yaml` holds the lists, the time limits and the official text behind each one:

| Content | Source |
|---|---|
| Rights, time limits, legal bases, conditions for special categories, transfers, contents of the processing contract, the record, the assessment and prior consultation, exceptions to telling people | GDPR, consolidated text of 4 May 2016, in Spanish and English, with its corrigenda |
| Record and data protection officer, blocking, repetitive access, cases of greater risk | LOPDGDD, BOE consolidated text, only in Spanish |
| Criteria that call for an assessment | AEPD list under Article 35(4), in Spanish and English |

- The texts are copied, whitespace aside, and the file records the SHA-256 of each source (rule 10).
- The short labels, the choice of texts and how the page explains them are Atesta's. `reviewed_by` is null until a
  qualified person reviews them, and every privacy page says so.
- No code or table names a framework or a law (rule 9). A framework reads this work through the evidence it leaves on
  `ctl.privacy_management`.

## Acceptance criteria

**Record of processing (#608)**
- [ ] **Who answers for it (admins):** the organization's name and contact, its representative, the data protection
  officer and their contact, and a review period from 1 to 36 months.
- [ ] **Activity (contributors and admins):** name; role (controller, joint controller or processor); on whose behalf
  or with whom; purpose; people; data; whether it includes special categories or criminal data; legal basis and its
  detail; condition for special categories; recipients; transfers and their safeguard; retention; security measures;
  its processors; and the date it ended, not in the future.
  - A controller or joint controller needs a legal basis, people and data. A processor names on whose behalf it acts,
    and a joint controller names the others.
- [ ] **History:** every change is a new version, and saving without a change records nothing.
- [ ] **What is missing** is listed as a fact: condition for special categories, safeguard of a transfer, retention,
  security measures, a processor without a contract recorded, the check of whether an assessment is needed, and a
  needed assessment without a decision. An activity that ended lists nothing. A processor owes no assessment.
- [ ] **Processors** are suppliers of the register, chosen in the activity. A supplier's page records its role, the
  contract of the register that covers it, which contents of Article 28(3) it has, and how it may subcontract.
- [ ] **Confirm (admins):** date, not in the future, and notes. Needs at least one current activity (409
  `compliance.privacy_register_empty`). Writes evidence and sets the next date.
- [ ] **For an authority:** a printable page, and a CSV in the reader's language with the same columns.

**Impact assessments (#609)**
- [ ] **Check (contributors and admins):** the official criteria the activity meets, whether an assessment is needed,
  and why. The page quotes each criterion and the AEPD's rule of two or more; the person decides.
- [ ] **Assessment (contributors and admins):** description, necessity and proportionality, up to 50 risks to people with
  likelihood, impact, measures and the level that remains, the officer's advice, and the views of the people concerned.
  Each save is a new text.
- [ ] **Decision (admins):** on the latest text only (409 `compliance.impact_assessment_stale`): go ahead, consult the
  authority first, or do not go ahead; with its reasons and an optional next review. Writes evidence.
- [ ] "Consult" and "stop" hold until an administrator decides again: a new check does not lift them.
- [ ] The page quotes Article 36(1) when a high risk remains, and says when the activity changed after the decision.

**Rights requests (#610)**
- [ ] **Record (contributors and admins):** a reference, the right, the date received, how it arrived and optionally
  the activity. No name, contact or document of the person is asked for, and the form says so (data minimisation).
- [ ] **Deadline:** one month from receipt, on the same day of the month or its last day. It does not move to the next
  working day, so it is never later than the legal one. It is stored, so a later change of the rules does not move it.
- [ ] **Entries:** note; identity asked for; identity confirmed; one extension to three months from receipt, dated
  within the first month (422 `compliance.privacy_extension_late`) and with its reasons; one answer with its outcome:
  granted, granted in part, refused, no data about the person, or passed to the controller. All but the first need text.
- [ ] Asking for identity never moves the deadline by itself: the page says that the time may be suspended and that a
  person must judge it.
- [ ] After the answer, the request takes no more entries (409 `compliance.privacy_request_answered`). The answer writes
  evidence that says whether it was on time.
- [ ] Erasure and rectification requests quote the Spanish duty to block the data.

**Breaches (#611)**
- [ ] **Record (contributors and admins)** on an open incident: role; nature (confidentiality, integrity, availability);
  what happened; people and data affected, with approximate numbers; consequences; measures; risk for people (unlikely,
  likely, high, or not assessed yet) with its reasons; and the date people were told, or the exception that applies.
- [ ] The clocks that need personal data stop when the risk is recorded as unlikely or the organization is only the
  processor, and return if that changes. They also start when a breach is recorded on an incident that was not
  flagged. A notice marked as sent keeps its clock. If the organization knew of the breach after the incident,
  those clocks count from that time.
- [ ] A processor records the date it told the controller.
- [ ] Closing the incident adds the breach to its evidence statement.

**What falls due**, through `due_items`, so "Ahora", the digest, the report, the dossier, API keys and the MCP server
read one source:
- `privacy_request`: every open request, with its deadline;
- `privacy_register_review`: the next confirmation within 30 days, or overdue; without a date when there are
  activities and nobody has confirmed them;
- `impact_assessment`: a needed assessment without a decision; `impact_review`: its next review within 30 days, or
  overdue;
- `incident_breach`: an open incident that affects personal data without a breach record.

**Everywhere**
- [ ] One menu entry, "Privacidad", with the record, the requests and the links to incidents and suppliers.
- [ ] The record never reads as up to date while a current activity's assessment ended in "stop" or "consult the
  authority", or its review date has passed.
- [ ] Every table has RLS; another organization's record is 404. Auditors read and never write.
- [ ] Audit events carry keys and numbers, never names or free text (rule 2).
- [ ] The monthly report counts requests received and answered and confirmations. The dossier lists current activities
  and the requests answered in its period.
- [ ] Every text in Spanish and English.

## Out of scope

- Privacy notices, consent records, cookies, and letters to the person.
- The AEPD's breach form: the page gives its contents, and the person fills it in on the AEPD's site.
- Suspending a deadline, weekends and public holidays.
- Writing through API keys or the MCP server, and attached files.
- A GDPR pack beyond Articles 32 to 34.
- The Digital Omnibus changes to GDPR deadlines: a proposal on 2026-12-24, with no text in the Official Journal.

## Design notes

- **Module** `compliance`: `privacy.py` (record), `privacy_impact.py`, `privacy_requests.py`, `breaches.py`,
  `processors.py`, `privacy_rules.py` (loads the YAML) and `privacy_models.py`.
- **Tables,** all append-only: `privacy_profiles`, `processing_activities`, `processing_activity_versions`,
  `privacy_reviews`, `impact_screenings`, `impact_assessments`, `impact_decisions`, `privacy_requests`,
  `privacy_request_updates`, `incident_breaches`, `supplier_processing`.
- Unique partial indexes keep one extension and one answer per request, also under two simultaneous saves.
- Keys from `privacy_rules.yaml` are checked by the API, not by the database, so a change in the rules needs no migration.
- **Security:** no new scope, dependency or outbound call. The free text may describe sensitive processing: it is
  never logged and never reaches audit events.

## Test plan

- **Content:** each key once, both languages where the source has them, a citation for each text, the sources' hashes.
- **Postgres:** roles, another organization, history, what is missing, processors, confirmation and evidence, the CSV,
  stale decisions, deadlines at month ends, extension and answer once, clocks that stop and return, what falls due,
  the digest, the dossier and the report.
- **Web unit:** the page and its sentence, forms, quoted texts, ES and EN.
- **e2e:** an activity with a processor, an assessment, a request answered and a breach, with axe at 375 and 1280.
