# Auditor's questions

**Status:** built (issue #648).

## Problem

An external auditor reads the workspace but cannot say anything in it. Their doubts go out by email,
one spreadsheet per audit, and nobody knows which measure a doubt is about, who answers or what was
answered. The evidence of the audit itself is lost.

## Behavior

- **Ask:** an auditor asks about one measure of a followed framework, from the measure or from the
  dossier. Up to 4,000 characters of plain text.
- **Answer:** an owner, an administrator or the person responsible for the measure answers.
- **Close:** any auditor of the organization marks the question as resolved. Asking again on a
  resolved question reopens it. Nobody in the organization can close or reopen one. An answer added
  after the auditor opened the question is not accepted unseen (409 `compliance.question_changed`).
- **Plan:** the questions of a framework the plan no longer has are kept, but neither listed nor
  answered, as the framework itself.
- **State:** it follows from the last turn and is stored nowhere: `waiting_organization` after a
  question, `waiting_auditor` after an answer, `resolved` once accepted.
- **Kept for good:** turns are only added. The database refuses to change or delete them, except
  when the organization itself is erased.
- **No judgement:** a question or its answer never changes an assessment or a result (ADR-005).

## Permissions

| Action | Owner, administrator | Person responsible for the measure | Other contributors | Auditor |
|---|---|---|---|---|
| Read every question | Yes | Yes | Yes | Yes |
| Ask, ask again, resolve | No | No | No | Yes |
| Answer | Yes | Yes | No | No |

This is the only write an auditor has (`rbac.md`). Auditors do not see who works in the
organization, so a turn shows them "Organization" and never a name.

## Where it shows

| Place | Who | What |
|---|---|---|
| Preguntas del auditor (`/app/audit-questions`) | Everyone | All of them: those that wait for the reader first, resolved ones folded |
| The measure | Everyone, once it has questions; the auditor always | Its questions, and the auditor's button |
| The dossier | Auditor | The button on each measure; never printed |
| Mi trabajo | Contributors | Those this person can answer now |
| The home | Everyone | One line with how many wait for the reader |

The menu entry is there for the auditor always, and for the organization from the first question.
One question opens in the side panel.

## Notices

`auditor_question`, optional, to owners and administrators, at most one a day for each organization.
It carries a link and never the text of the question. Auditors receive no email (`notifications.md`).

## Audit trail

`audit_question.asked`, `audit_question.answered` and `audit_question.accepted`, with the framework
and the measure, never the text.

## Left out

- Files attached to a turn: evidence belongs to the measure's controls.
- Email to the auditor when an answer arrives.
- Questions about something that is not a measure.
- Questions in the dossier's downloads.

## Tests

- **API:** `apps/api/tests/db/test_audit_questions.py`; the closed list of an auditor's writes in
  `test_route_sweep.py`; isolation in `test_rls.py`; the notice in `test_notifications.py`.
- **Web:** `apps/web/tests/unit/audit-questions.test.tsx`.
