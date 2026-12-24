# Spec: Atesta in Slack and Microsoft Teams

- Issues: #629 (Slack and what both share), #630 (Microsoft Teams)
- Builds on: `notifications.md` (types, recipients, due items, clocks), `api-integrators.md`
  (listening to the audit log, retries and pausing), `claims-honesty.md`, `i18n-complete.md`.
- Decision record: ADR-020.
- Status: built. Its issues are closed and the code is in `main` (2026-12-25; the criteria below were
  not checked again one by one). Off until its keys are set.
- Extended by `chat-desk.md` (#670): what a person can ask and do from chat, and one more permission.

## Problem

What falls due reaches people by email or when they open Atesta. Teams that work in Slack or Teams
see it late, and nobody can tell whether a reporting deadline was read by somebody.

## What it is

One installable app per platform. It **only writes its own messages**. It cannot list or read
conversations, files or the member directory, and it does not ask to.

| | Slack | Microsoft Teams |
| --- | --- | --- |
| Permissions | `chat:write` and `incoming-webhook` | None in Microsoft Graph, no resource-specific consent |
| Who installs | An owner or admin, from Integrations | Whoever may add apps in that team; an owner or admin of Atesta then connects the channel |
| Where it writes | The one channel picked in Slack's own screen | The channel it was added to |
| A person's own notices | Direct message from the app | The app's personal chat |
| What it receives | Presses of its own button | Presses of its own buttons, and being added. It is declared notification-only, so nobody can write to it |

## Acceptance criteria

### Connecting

- [ ] **Channel, Slack.** "Añadir a Slack" sends an owner or admin to Slack with a sealed `state`
      that names the organization and the person and lasts 15 minutes. Slack returns to
      `/app/chat`, which posts the code. A `state` of another person or organization is refused.
- [ ] **Channel, Teams.** Added to a team, the bot posts a card, once, saying what it does, with a
      "Conectar" button. Pressing it answers only that person with a link to `/app/chat#link=…`.
      The link is sealed, lasts one hour and holds the conversation. An owner or admin confirms and
      picks the organization.
- [ ] **Person.** Pressing "Enterado" without being linked answers only that person with a link of
      the same kind. In Teams, the personal chat's welcome has the button too. The page names the
      platform, the workspace and the account, and asks before linking.
- [ ] A person can be linked only in a workspace where their organization has a connected channel.
      So an admin decides which workspaces receive anything.
- [ ] Owners and admins manage channels. Each person manages their own link. Auditors have none.
- [ ] At most 5 connected channels per organization. Connecting the same channel again renews it.

### What is sent

| Type | When | In a channel | To a linked person |
| --- | --- | --- | --- |
| `due_digest` | With the email digest: 08:00 Madrid, 30, 7 and 1 day before a date | Every item | Owners and admins every item; members their own |
| `incident_clock` | At the email's milestones; what starts together is one message | Framework, deadline and due time. **Never the incident's title** | Owners and admins, with the title |
| `assignment` | Two minutes after measures are assigned, all in one message | Not offered | The measures somebody else assigned to them |

- [ ] The items come from `due_items` and `incident_clocks`. There is no second list of what is due.
- [ ] The admin chooses the types of each channel; each person chooses their own. Email choices are
      separate and do not change.
- [ ] A message holds titles, dates and links, as an email does. It lists 10 items and says how
      many more there are. Customer text cannot create a mention, a link or formatting.
- [ ] Texts are in the organization's language.

### Pressing "Enterado"

- [ ] It stores who, when and which message, once per person, writes the audit event
      `notification.acknowledged`, and adds the person's name to the message.
- [ ] **It changes nothing else.** It is not an assessment, a review or a completed task, and
      reminders continue. The message says so in the page where it is explained.
- [ ] It counts only for a linked person who is still a member of the organization and not an
      auditor. The organization and the message come from a sealed value in the button. The
      workspace and channel must match the ones stored.
- [ ] Owners and admins see, for each channel, its last 20 messages, their state and who
      acknowledged them.

### Receiving requests

- [ ] **Slack:** the `v0` signature over the raw body, and a timestamp within 5 minutes.
- [ ] **Teams:** a bearer token signed (RS256) with a key from Bot Connector's published
      document, its issuer, this app as audience, validity with 5 minutes of tolerance, a
      `serviceurl` claim equal to the activity's, and the key's endorsement for `msteams`.
- [ ] Atesta answers only to addresses on a closed list of Slack and Microsoft hosts, even when a
      signed request names another.
- [ ] A body over 256 KB is refused. Both routes answer without a session and reveal nothing about
      an organization to somebody who is not linked.

### Delivery

- [ ] One job per message, ids only. The text is composed at each attempt from current data, so a
      deadline met meanwhile, or an item that no longer falls due, is not announced late.
- [ ] Failures are retried after 1, 5 and 30 minutes, 2 and 4 hours, or later if the platform asks.
- [ ] Removed, archived or forbidden: the destination is paused at once. If it is a channel,
      owners and admins get an email, and the page says what to do.
- [ ] A suspended organization sends nothing.
- [ ] The role is checked again on sending: somebody who is no longer an owner or admin gets no
      incident deadline that was waiting.
- [ ] A deadline that never arrived is told again when the destination works.
- [ ] An archived channel does not stop the direct messages of its workspace.
- [ ] Messages run behind scans and emails, as webhooks do.
- [ ] When the trial ends, people can still turn their notices off or remove them.
- [ ] An account linked by somebody who left the organization can be linked again.
- [ ] A worker that dies mid-send, or an answer lost on the way, can repeat a message. For a legal
      deadline a repeated message is better than none.

### Keys

- [ ] `ATESTA_CHAT_KEY` seals the links and the credentials that Slack gives. Without it, or
      without a platform's settings, that platform is off and its panel says nothing is available.
- [ ] Slack's bot token and webhook address are stored sealed (AES-GCM), bound to their
      organization and row, and erased when the channel is removed. They are never logged or
      returned.
- [ ] The Teams bot authenticates with a certificate, never a client secret (#363).

### Installable packages

- [ ] `integrations/slack/manifest.json` and a Teams package built by
      `integrations/build.py`, both checked by tests. `--check` compares the Teams manifest with
      Microsoft's published schema; it needs network access, so CI does not run it.
- [ ] `docs/runbooks/chat-apps.md`: registering, trying it, and publishing in each store.

## Out of scope

- Reading conversations, or answering questions in chat.
- Assessing or closing anything from chat. Assigning and reporting are in `chat-desk.md`.
- Slack Enterprise Grid installs for a whole organization, GovSlack and Teams for US government.
- Google Chat.
- Corrective actions in `assignment` (they do appear in the digest).

## Design notes

- **Module `notifications`**: `chat.py` (destinations, queue, attempts), `chat_text.py` (what a
  message says, both formats), `chat_seal.py`, `chat_links.py` (what a
  sealed link holds), `chat_config.py` (settings), `chat_http.py` (the closed list of hosts),
  `chat_slack.py`, `chat_teams.py`, `chat_routes.py` (the app's routes) and `chat_inbound.py` (the
  platforms' routes). The worker joins them to
  compliance, as it does for email.
- **Tables** (tenant, standard policy): `chat_destinations`, `chat_deliveries` (ids, times and
  states; no text), `chat_acknowledgements` (append-only).
- **Context reason `chat_action`** (ADR-012 amendment 14): a platform's signed request with a
  value Atesta sealed.
- **Assignments:** a listener of the audit log defers one `notify_assigned` job per organization,
  two minutes later, under a queueing lock. Assigning 73 measures at once is one message. A job
  that finds something new leaves another behind it, for what was assigned while it waited.

## Limits

- Checked against a simulator that follows the published documentation, not against Slack or
  Microsoft. The runbook lists what to try first with real accounts.
- Atesta cannot remove its app from a workspace: another organization may use the same one. Removing
  a channel erases Atesta's credential, and the page says how to uninstall the app.
- Messages already sent stay in Slack or Teams under the customer's own retention.

## Sources (read 2026-12-24)

- Slack: [installing with OAuth](https://docs.slack.dev/authentication/installing-with-oauth/),
  [incoming webhooks](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/),
  [chat.postMessage](https://docs.slack.dev/reference/methods/chat.postMessage/),
  [verifying requests](https://docs.slack.dev/authentication/verifying-requests-from-slack/),
  [handling interaction](https://docs.slack.dev/interactivity/handling-user-interaction.md),
  [Marketplace requirements](https://docs.slack.dev/slack-marketplace/slack-marketplace-app-guidelines-and-requirements/),
  [10 active workspaces](https://docs.slack.dev/changelog/2026/09/01/slack-marketplace-install-requirement/).
- Microsoft: [Connector authentication](https://learn.microsoft.com/en-us/azure/bot-service/rest-api/bot-framework-rest-connector-authentication?view=azure-bot-service-4.0),
  [proactive messages](https://learn.microsoft.com/en-ie/MicrosoftTeams/platform/bots/how-to/conversations/send-proactive-messages),
  [tenancy](https://learn.microsoft.com/en-us/microsoftteams/platform/agents-in-teams/agent-tenancy),
  [universal actions](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model),
  [installation events](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/conversations/subscribe-to-conversation-events),
  [buttons in a notification-only bot](https://learn.microsoft.com/en-us/answers/questions/6034807/can-a-notification-only-bot-handle-adaptive-card-u)
  (a community answer, not Microsoft's: to be confirmed with a real tenant),
  [rate limits](https://learn.microsoft.com/en-ie/MicrosoftTeams/platform/bots/how-to/rate-limit),
  [store validation](https://learn.microsoft.com/en-us/microsoftteams/platform/concepts/deploy-and-publish/appsource/prepare/teams-store-validation-guidelines).

## Test plan

- **Postgres:** connecting, renewing, limits and roles; who receives what; no incident title in a
  channel; one message for many assignments; retries, pausing and recomposition; "Enterado" once,
  only when linked and still a member; tenancy; nothing else changes.
- **Unit:** signatures and tokens, valid and forged; the address list; escaping; sealed values
  opened under another name.
- **Web:** panels, the confirmation page, ES and EN, 1280 and 375 pixels, light and dark.
- **End to end:** install, receive, press and see the name, on both platforms, with the simulator.
