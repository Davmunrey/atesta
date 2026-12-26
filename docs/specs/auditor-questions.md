# Auditor's questions

**Status:** built (issue #648); samples and conclusions, issues #816 and #825.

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

## Samples (issue #816)

An audit is done on a sample: the auditor asks for the same proof of several measures and writes, for
each one, whether what they saw is enough. Without it, those working papers live outside the product.

- **Request:** an auditor makes a sample of one framework: its name, why these measures, and one
  request that every measure gets. Up to 100 measures. Each one becomes a question of the kind above,
  answered by the same people in the same places.
- **Who picks:** the auditor names the measures, or says how many and they are drawn. The
  organization never picks and cannot change the draw. Named ones may include a measure the
  organization says does not apply: that may be the doubt.
- **The draw can be repeated:** it uses the rehearsal's draw (`atesta_core.rehearsal.draw`: one from
  each group first, then at random) on the measures that applied that day. The sample keeps that
  list, and its id is the seed.
- **Conclusion:** the auditor closes each measure as enough or not enough, always with a note of what
  they checked. A question outside a sample is closed without one (422
  `compliance.audit_conclusion_sample` either way). Asking again reopens the measure; the earlier
  conclusion stays in its history and no longer counts.
- **Kept for good:** a sample is only added, as its questions. A framework has 50 at most (409
  `compliance.audit_sample_limit`): the organization can remove none, and each is in every dossier.
- **No judgement of the product's:** a conclusion is the auditor's own. It changes no assessment, review
  or score (ADR-005).
- **Working paper:** the sample downloads in English or Spanish, in the usual formats
  (`document-downloads.md`): what was asked, how the measures were picked, every turn, each conclusion
  and a line to sign. It names nobody in the organization.
- **In the dossier (issue #825):** every sample and the state of its measures, without the notes or the
  conversation (`auditor-dossier.md`, `verifiable-dossier.md`).
- **Routes:** `GET` and `POST /audit-questions/samples`. The audit trail gets
  `audit_sample.requested` with the framework, how many and whether they were drawn, never the text.

## Permissions

| Action | Owner, administrator | Person responsible for the measure | Other contributors | Auditor |
|---|---|---|---|---|
| Read every question | Yes | Yes | Yes | Yes |
| Ask, ask again, resolve; request a sample and conclude on it | No | No | No | Yes |
| Answer | Yes | Yes | No | No |

This is the only write an auditor has (`rbac.md`). Auditors do not see who works in the
organization, so a turn shows them "Organization" and never a name.

## Where it shows

| Place | Who | What |
|---|---|---|
| Auditor's questions (`/app/audit-questions`) | Everyone | Each sample with its measures, then the other questions: those that wait for the reader first, resolved ones folded |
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
- A reminder for the measures of a sample that wait: the daily notice already counts them.

## Tests

- **API:** `apps/api/tests/db/test_audit_questions.py`; the closed list of an auditor's writes in
  `test_route_sweep.py`; isolation in `test_rls.py`; the notice in `test_notifications.py`.
- **Web:** `apps/web/tests/unit/audit-questions.test.tsx`.
