# Runbook: the Slack and Microsoft Teams apps

The owner's steps to register, try and publish Atesta's two apps (#629, #630, #670;
[notices](../specs/chat-notices.md), [what people can do](../specs/chat-desk.md), [ADR-020](../adr/0020-chat-apps.md)). They need accounts only the
owner has. The platforms' pages listed in the spec were read on 2026-12-24. **Candidate** marks what
nobody has tried yet with a real account: treat it as a question to answer, not as a fact.

Until the settings in step 3 exist, both apps are off and the console says so.

## Rules

- No key goes into a chat, an issue, a pull request, this repository or a screenshot.
- Never add a permission. The two lists are closed (ADR-020) and tests hold them. If a store asks for
  another one, stop and write a new decision.
- These registrations are separate from "Atesta Sign-in" and "Atesta Scanner". Do not reuse them.
- Register a pair for testing first, with "(dev)" in the name, and the real pair later.

## 0. Before starting

1. The line that ADR-020 needs in rule 1 of AGENTS.md is approved by the owner. ADR-020 and ADR-012
   amendment 14 are accepted (2026-12-24); ADR-012 amendment 16 is proposed.
2. An address with HTTPS that serves the web app and the API on the same host. Slack and Microsoft
   call it from the internet, so a laptop is not enough.
3. The packages, with the Teams application id from step 2:

```bash
uv run python integrations/build.py --base-url https://<host> --teams-app-id <application id> --check
```

It writes `dist/slack-manifest.json` and `dist/atesta-teams.zip`, with nothing secret in them, and
checks the Teams manifest against Microsoft's schema. For Slack alone, any lowercase GUID works.

## 1. Slack

1. At <https://api.slack.com/apps>, create an app **from a manifest**, in a workspace of Atesta's
   own. Paste `slack-manifest.json`. The scopes shown must be `chat:write`, `commands` and
   `incoming-webhook`, and nothing else. Slack checks the events address when the app is saved, so the
   API must already answer there.
2. Add the icon under Display Information: `apps/web/src/app/icon.svg`, exported as PNG at the size
   Slack asks for.
3. Under Basic Information are the client id, the client secret and the signing secret, for step 3.
4. To install it in customers' workspaces, activate public distribution under Manage Distribution.
   This needs no review by Slack.

## 2. Microsoft Teams

1. In Atesta's own Entra tenant, register an application that accepts accounts in any
   organizational directory (`AzureADMultipleOrgs`). Add **no API permission**; remove the default
   `User.Read` if the portal adds it.
2. Add a certificate, as for the Scanner app ([m365-test-tenant](m365-test-tenant.md)). Never a
   client secret (#363).
3. Create an **Azure Bot** resource of type *Single Tenant* with that application id. Its messaging
   endpoint is `https://<host>/api/v1/chat/teams/activities`. Turn on the Microsoft Teams channel.
   Microsoft no longer creates new multi-tenant bots; the application above is what lets it be
   installed in other tenants (**candidate**). The resource needs an Azure subscription: check its
   price with the owner before creating it.
4. Upload `atesta-teams.zip` in Teams: Apps, Manage your apps, Upload an app. The tenant must allow
   custom apps. A customer's administrator can upload the same file for their organization, before it
   is in the store.

## 3. Settings

| Variable | API | Worker | Value |
| --- | --- | --- | --- |
| `ATESTA_CHAT_KEY` | yes | yes | 32 random bytes in base64, the same in both |
| `ATESTA_WEB_BASE_URL` | yes | yes | `https://<host>`; it already exists |
| `ATESTA_SLACK_CLIENT_ID`, `ATESTA_SLACK_CLIENT_SECRET`, `ATESTA_SLACK_SIGNING_SECRET` | yes | no | From step 1 |
| `ATESTA_TEAMS_APP_ID`, `ATESTA_TEAMS_TENANT_ID` | yes | yes | From step 2 |
| `ATESTA_TEAMS_CERTIFICATE` | yes | yes | The certificate with its key: a PFX without password, in base64 |
| `ATESTA_TEAMS_INSTALL_URL` | yes | no | The app's page in the Teams store, once published |

- `ATESTA_CHAT_SIMULATOR` is for developer machines. Never set it in a deployed environment.
- Losing `ATESTA_CHAT_KEY` means that every organization connects its channels again.
- Renew the certificate before it expires: add the new one in Entra, change the setting, then remove
  the old one.
- Both processes need outbound HTTPS to the hosts that ADR-020 lists.

## 4. What to try first with real accounts

The code was checked against a simulator that follows the published documentation. These are the
places where the platforms may behave differently, the most doubtful first. All are **candidates**.

1. **Slack:** the form opens within 3 seconds of pressing a button or choosing "Registrar un
   incidente", also when the API has been idle. Slack drops it after that.
2. **Slack:** `/atesta` answers only to who typed it, and the Home tab fills when it is opened.
3. **Teams:** "Registrar un incidente" appears in a message's menu, opens the form with its text and
   answers after sending it.
4. **Teams:** a form in the personal chat can be sent, and a mistake is shown on the same card.
5. **Teams:** pressing "Conectar" shows the link to the person who pressed and to nobody else.
6. **Teams:** the bot posts and answers in a customer's tenant, not only in Atesta's.
7. **Teams:** added to a team, the app writes in the channel that was chosen; repeat with a private
   and a shared channel.
8. **Slack:** a private channel can be chosen and receives messages.
9. **Slack:** the direct message arrives for a person who linked their account.
10. **Both:** "Enterado" adds the name to the message in place, within the platform's time limit.
11. **Both:** remove the app. The next message pauses the channel, the page says why and owners and
   admins get an email.
12. **Both:** the message reads well on a phone and in dark mode.

To repeat it without accounts: `.claude/skills/verify/stack.sh up --chat`, then
`node .claude/skills/verify/chat.mts`.

## 5. Publishing in the stores

Neither store is needed to sell: the Slack button works with public distribution, and a customer can
upload the Teams package.

| | Slack Marketplace | Microsoft Teams store |
| --- | --- | --- |
| Account | The owner's, in the workspace that holds the app | Partner Center, verified for the company |
| Requires | At least 10 installations in active workspaces (since 2026-09-01), a public page about the app, a privacy policy, and support that answers within 2 business days | Pages for privacy and terms of use, support contact, a test account and instructions for the reviewers |
| Texts | In the manifest; the listing asks for screenshots | In the manifest, Spanish with English; the listing asks for screenshots |

Before sending either one:

- [ ] The privacy policy and the legal notice have no "[PENDIENTE]" left. Both manifests' listings
      point to them.
- [ ] The privacy policy says that the app stores workspace, channel and account identifiers.
- [ ] A test organization with example data, for the reviewers. Never a customer's.
- [ ] Every line of step 4 passes.
- [ ] The Teams app passes Microsoft's validation tool in the Developer Portal.

After the Teams app is published, set `ATESTA_TEAMS_INSTALL_URL`: the Integrations page then shows
the button that opens it.
