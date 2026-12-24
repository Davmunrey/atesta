# Spec: supplier assessments

- Issue: #601. Builds on `supplier-register.md` and `recorded-routines.md`.
- ADR: ADR-012 amendment 13 (proposed): one named read policy for the supplier's link.
- Status: in progress

## Problem

The supplier register says who an organization depends on and when a person last reviewed them.
It does not help with the review itself: asking a supplier how it protects the service, reading
the answers, seeing how much risk is left and chasing what is missing. Today that is a
spreadsheet sent by email, and nobody can say later why a supplier was called "high risk".

**What Atesta never does:**
- contact a supplier: a person copies the link and sends it;
- decide whether a supplier is acceptable (ADR-005). The level is arithmetic over the answers a
  person has checked, with every step shown. The outcome is still the supplier review's.

## Acceptance criteria

**Questionnaires**
- [ ] **Write (admins):** a title, an introduction and 1 to 100 questions, each with:
  - its text, and optionally a help text and a topic;
  - its kind: a control question (yes, partly, no, not applicable) or an open question;
  - for a control question, its weight: normal (1), important (2) or essential (3).
- [ ] At least one question is a control question.
- [ ] **Starter:** the form offers a starter questionnaire written by Atesta, in Spanish and
  English. It names no framework and quotes no official text. It is a draft to edit.
- [ ] **History:** each change is a new version. An assessment keeps the version it was sent with.
- [ ] **Retire (admins):** a retired questionnaire sends no new assessments, and can be restored.

**Sending**
- [ ] **Create (admins):** for an active supplier, from a questionnaire in use, with an answer
  date 1 to 90 days ahead. The API returns the link once and keeps only the SHA-256 of its token.
  Ended suppliers are refused (409 `compliance.supplier_ended`).
- [ ] **New link (admins):** while it is unanswered, a new link with a new date replaces the
  earlier one, which stops working at once.
- [ ] **Cancel (admins):** while it is unanswered. The link stops working.
- [ ] At most 20 unanswered assessments per supplier.

**The supplier's page (public, no account)**
- [ ] The token travels in the URL fragment and in request bodies, never in a query string. The
  page is served with no referrer.
- [ ] It shows the organization's name, the title, the introduction, the questions and the answer
  date. Nothing else of the organization or the register, the supplier's own record included.
- [ ] It says that the answers go to that organization, and not to put secrets in them.
- [ ] **Answer once:** name, email and one answer for every question. After that the link says it
  was answered (410 `compliance.assessment_answered`), and never shows the answers again.
  - Each answer may have a comment of up to 2,000 characters. It is required for an open
    question, and to explain "partly" or "not applicable".
  - Each answer may have one HTTPS link to a document. A link that carries a credential is
    refused.
- [ ] A link that is unknown is 404. One that is past its date or cancelled, or whose organization
  is suspended, is 410 `compliance.assessment_closed`.
- [ ] **Guessing and flooding:** the token has 256 random bits, so guessing needs no counter. An
  unknown token costs one indexed read and writes nothing. A valid link writes once.
- [ ] A body over 512 KB is refused before it is read (413), and one without a declared length too
  (411).
- [ ] What was typed survives a reload of the same tab, and is erased once sent.
- [ ] **No files.** The evidence store keeps every object for 365 days and Atesta cannot delete
  one, so an open door would let a stranger fill it. A member uploads a received document as
  evidence on the control, where it is scanned for malware.

**The answers are untrusted data (rule 5)**
- [ ] They are shown as text, never as HTML or Markdown. A document link shows its domain and says
  that Atesta has not checked it.
- [ ] They are never sent to the assistant, and never appear in logs or audit metadata.
- [ ] They cannot be changed: the runtime role can only read and insert them.

**Evaluation and risk**
- [ ] **Evaluate (admins):** evaluating an answered assessment *is* a supplier review, with the same
  fields and rules (date, outcome, impact, measures). It adds, optionally, corrections: the value
  the person accepts for a control question instead of the one declared, with the reason. It can
  be evaluated again; the latest counts, and the earlier ones stay.
- [ ] The page computes the risk, with the corrections made so far, before the person decides.
- [ ] **Exposure, 1 to 4:** criticality (low 1, important 2, critical 3), plus 1 if the supplier
  handles personal data.
- [ ] **Gap:** the weight not covered over the weight that applies. Yes covers all of it, partly
  half, no none; not applicable is left out. If nothing applies, there is no gap to compute and
  the evaluation is refused (422 `compliance.assessment_nothing_applies`).
  - Gap level: 1 under 10 %, 2 under 30 %, 3 under 60 %, 4 from 60 %.
  - An essential question answered "no" makes the gap level at least 3.
- [ ] **Risk:** exposure × gap level. 1 to 3 low, 4 to 6 medium, 8 to 9 high, 12 to 16 very high.
- [ ] **Explainable:** the page shows both factors, the reason for each, and every question that
  adds to the gap with how much it adds, largest first.
- [ ] The result is stored with the version of the method. If the supplier's record changes so
  that its exposure is different, the page says the evaluation is out of date.
- [ ] **Evidence:** the review's own statement on `ctl.supplier_cloud_review`, which also names the
  questionnaire, both factors, the level and the corrections made. One act, one statement.

**Follow-up**
- [ ] **Add (admins):** what is pending from a supplier: title, detail, an owner, a due date and
  optionally the assessment and question it comes from.
- [ ] Admins change the owner and date, close it as done or dropped with a note, and reopen it.
  Its owner closes it as done. Each change is a new row.
- [ ] An auditor cannot be an owner.

**What falls due**
- [ ] `supplier_dues` stays the one source for "Ahora", the digest, the report and the dossier. It adds, for suppliers that have not ended:
  - `supplier_assessment`: unanswered, with its answer date within 30 days or past;
  - `supplier_evaluation`: answered and not evaluated;
  - `supplier_followup`: open, with its due date within 30 days or past.
- [ ] The daily digest and weekly summary count the ones with a date. A follow-up goes to its
  owner.

**Everywhere**
- [ ] Every table has RLS on `organization_id`; another organization's rows are 404.
- [ ] Auditors read everything and change nothing.
- [ ] `supplier_risks(session, org)` gives other parts of the product each active supplier's
  latest level, with its factors. Nothing is copied into a risk register without a person.
- [ ] Audit events for each change, with no name, email or free text. The supplier's answer is
  recorded without an actor.
- [ ] No new menu entry: questionnaires open from the suppliers page, assessments from the supplier.
- [ ] Every text in Spanish and English.

## Out of scope

- Sending email to suppliers, and reminders to them.
- Files from suppliers, and drafts kept on the server.
- Questionnaires in the official format of any framework.
- Writes through API keys or the MCP server.

## Design notes

Module `compliance`: `questionnaires.py`, `assessments.py` and `supplier_followups.py`; the
arithmetic is pure, in `atesta_core/supplier_risk.py`. Seven tenant tables, all append-only except
`supplier_assessments`, which is updated to replace its link or cancel it. Answers live in their
own table so that the append-only grant protects them.

Two submissions at once: the assessment row is locked, and its responses are unique.

## Test plan

- **Core:** each factor, the limits of each level, the essential rule, not applicable.
- **Postgres:** roles, isolation, versions, link replacement, expiry, cancellation, single answer,
  size limits, suspended organizations, immutability, evaluation, evidence, follow-ups, due items.
- **Web unit:** the editor, the public page, the explanation, untrusted text and links, ES and EN.
- **e2e:** write, send, answer without a session, evaluate, with axe at 375 and 1280 pixels.
