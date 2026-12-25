# Spec: Work with Atesta from Slack and Microsoft Teams

- Issue: #670
- Builds on: `chat-notices.md` (the apps, linking, sealed values), `notifications.md` (due items,
  weekly summary).
- Decision records: ADR-020 amendment 1, ADR-012 amendment 16.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one)

## Problem

The apps only send notices. Whoever reads one has to open Atesta to see the rest, to give a measure
to somebody, to move a date or to report an incident, whose legal deadlines are already running.

## What a linked person can do

| | Slack | Microsoft Teams | Who |
| --- | --- | --- | --- |
| See what is due and how each framework stands | `/grulla`, or the Home tab | Write anything in the app's personal chat | Owners and admins everything; members their own dates |
| Assign a measure, or change its date | A button in the panel and in the due digest, and a form | The same | Owners and admins |
| Report an incident | `/grulla incidente`, a button, or "Registrar un incidente" on a message | A button, or the same action on a message | Any member |
| Add evidence | A link that opens Atesta | The same | Any member |

Assessing, approving and signing stay in Atesta (ADR-005). A channel can also receive the weekly
summary.

## Acceptance criteria

### Who is asking

- [ ] The platform's signature is checked first. The account it names is looked up among the links
      people made; nothing else in the request decides who the person is.
- [ ] At that moment the person's membership, role, suspension of the organization and end of the
      trial are checked with the web app's own code. An ended trial can read and cannot write.
- [ ] An account that nobody linked, or whose person has left, gets a link to connect it and no data.
      Auditors have no access from chat.
- [ ] A person in several organizations sees one at a time and can switch. An organization's id in a
      button only chooses among that person's own, and never falls back to another: a form opened
      for one organization is refused if its link is gone. An organization the person can no longer
      enter does not stop them from using the others.
- [ ] Slack's Home tab keeps what was last written on it, so it is emptied when the link is removed,
      when the person links another account, and when somebody who lost access opens it. Atesta tries
      three times.

### Seeing

- [ ] What is due: overdue and the next 30 days, from `due_items`. Ten lines, and how many more. A
      finished measure is not due (#691), here or in the digest, and neither is one of a framework
      outside the plan: nobody could close it.
- [ ] Each started framework that the organization follows and its plan includes: how many of its
      measures are assessed and implemented. Outside the plan nothing is shown, offered or assigned.
- [ ] The answer is seen only by who asked. A mention in a Teams channel is answered without data.

### Assigning

- [ ] The form lists the measures not yet implemented and the people who can own one. An empty field
      keeps what there was. An answer that is not valid is said on its field and stores nothing,
      and so is a date for a measure that nobody owns.
- [ ] It writes the same row as the register, so the assigned person is told as always.
- [ ] A list too long for a Teams card is shortened, and the card says so. Slack shows it whole.

### Incidents

- [ ] A form started from a message holds that message's text as the title, in one plain line of 200
      characters. Nothing is stored until the person sends it, and then only what the form says.
- [ ] The moment of awareness cannot be in the future. The answer gives the first legal deadline.
- [ ] The form says not to write personal data in the title.
- [ ] The same form sent twice, because the platform did not see the first answer, is one incident;
      with other answers it is another.

### Weekly summary

- [ ] On Mondays at 08:00 Madrid, once for each channel that asked for it: the lines of the email.

### Records

- [ ] Each write leaves the audit event of the web app, with the person and `via: slack` or `teams`.
- [ ] Nothing that a person or a message says is logged (rule 2).

## Permissions

| Platform | Asks for | Does not ask for |
| --- | --- | --- |
| Slack | `chat:write`, `incoming-webhook` and `commands` (the slash command and the message action) | Any `history`, `files` or `users` scope. The Home tab needs none |
| Teams | Nothing in Microsoft Graph and no resource-specific consent. It is no longer notification-only | `ChannelMessage.Read.Group`, `File.ReadSelected.User` |

What reaches Atesta is what a person sends on purpose: the command, a message to the app, a mention,
a form, or the one message they choose. The owner declined reading files on 2026-12-24.

## Out of scope

- Answering an auditor's questions: when the auditor room is in `main`.
- Attaching a file from the chat.
- Free questions to the assistant.

## Design notes

- `notifications/chat_desk.py` decides and answers in neutral terms; `chat_forms.py` writes the
  answer for each platform; `chat_slack_desk.py` and `chat_teams_desk.py` read each platform's
  requests. The work is done by `compliance/chat_desk.py`, behind an interface, because
  notifications does not import compliance.
- **Reading the links before the organization is known** needs a policy of its own: ADR-012
  amendment 16.
- Slack gives 3 seconds to open a form, so the form is opened inside the request.

## Limits

If Slack takes none of the three tries, or the channel's token no longer works, what was on a Home tab
stays there. Atesta logs that it could not empty it.

Checked end to end against a simulator that follows the published documentation, not against real
accounts. What to try first is in `docs/runbooks/chat-apps.md`, step 4.

Read on 2026-12-24. Slack (docs.slack.dev): `reference/scopes/commands`, `reference/scopes/files.read`,
`reference/methods/views.open`, `reference/methods/views.publish`, `reference/events/app_home_opened`,
`interactivity/implementing-slash-commands`, `interactivity/implementing-shortcuts`, `surfaces/modals`.
Microsoft (learn.microsoft.com, Teams platform): `messaging-extensions/how-to/action-commands/create-task-module`,
`bots/how-to/conversations/channel-messages-for-bots-and-agents`, `bots/how-to/bots-filesv4`.
