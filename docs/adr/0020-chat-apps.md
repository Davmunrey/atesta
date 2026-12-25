# ADR-020: The Slack and Teams apps write their own messages and read nothing

- Status: accepted (2026-12-24). Asked in the project chat "¿Aceptas las reglas de seguridad con las
  que ya trabajo?", with "los avisos propios en Teams y Slack" among the four listed, the owner
  answered "Si". Then a table of the apps' permissions, "publicar sus propios mensajes" and
  "registrar «Enterado»" among them, was answered "Adelante".
- Issues: #629, #630. Spec: `docs/specs/chat-notices.md`.

## Context

Rule 1 says Atesta never requests, stores or uses write permissions on customer systems. A bot that
posts a message holds one, whatever the platform calls it. The rule exists so that a customer can
connect the systems we assess without risk that Atesta changes them.

## Decision

- **A narrow exception to rule 1:** in a chat platform, Atesta may hold the permission to post
  **its own messages**, and nothing else. It never reads, edits or deletes what others wrote, never
  lists people, channels or files, and never manages the workspace. In Slack that is `chat:write`
  and `incoming-webhook`; in Teams, a bot with no Graph permission and no resource-specific consent.
  Tests pin both lists. Any other permission needs a new decision.
- **Separate from the scanner.** Its own app registrations and keys. The read-only connection to
  Microsoft 365 gains nothing and neither can use the other's credentials.
- **A press records that a person read a message.** It never writes an assessment, a review or a
  completed task (ADR-005). Whoever wants to change something opens Atesta.
- **The customer chooses that titles and dates leave Atesta.** An admin connects each channel and
  sees where the messages go before confirming. Slack and Microsoft process them under the
  customer's own contract with them, not as processors of Atesta. Messages may be stored outside
  the EU: ADR-007 covers where Atesta keeps data, and this is the customer sending a copy to its own
  tool, like the emails. An incident's title is never written in a channel.
- **Sealed values, no lookup table.** The links and buttons carry their organization inside an
  AES-GCM value made by Atesta. No table maps a workspace to its organizations, so no query runs
  without a tenant context. A request enters the organization with the reason `chat_action` only
  after the platform's signature and the sealed value are both verified.
- **Slack's credentials are stored sealed** under `ATESTA_CHAT_KEY`, bound to their row. They cannot
  be derived, as webhook secrets are (ADR-018), because Slack makes them.

## Not chosen

- **Sending through webhooks (ADR-018) and leaving the rest to Zapier or Power Automate:** the
  customer would have to build it, and webhooks carry ids only, so the message would say nothing.
- **Slack's `users:read.email` or Graph's directory** to match people by email: it reads the whole
  directory to save each person one click.
- **Confirming assessments from chat:** a decision an auditor will read deserves its context and
  its evidence in view.
- **The Slack and Teams SDKs:** three calls and two signatures, against two more dependency trees in
  a service that receives public requests.

## Consequences

- Rule 1 of AGENTS.md names this exception, in the words the owner accepted (amendment 1). The
  feature stays off until its keys are set in an environment.
- The API and the worker need outbound HTTPS to `slack.com`, `hooks.slack.com`,
  `login.microsoftonline.com`, `login.botframework.com` and `smba.trafficmanager.net`. The DNS
  firewall's list (#458) must include them before it blocks.
- Losing `ATESTA_CHAT_KEY` means each organization installs again.

## Amendment 1 (accepted 2026-12-24, chat-desk spec, issue 670)

Status: accepted. The owner asked "Da más capacidad a Slack o Teams". He was shown a table with, among
others, "Recibir lo que alguien le envía" (the `/atesta` command, writing or mentioning the app, and
an incident from a chosen message), "Actuar como la persona vinculada" (assign, change dates and
report incidents), and "Leer archivos del chat", recommended against. He answered "Adelante".

- **The apps also receive what a person sends to them on purpose:** a command, a message to the app,
  a mention, a form, or one message that the person chooses. In Slack that adds the scope
  `commands`; in Teams the app stops being notification-only. They still read no conversation, file or
  directory: every scope for that stays out, and tests pin both lists.
- **A linked person can assign a measure, change its date and report an incident from chat.** Assessing,
  approving and signing stay in Atesta (ADR-005).
- **The risk:** whoever controls somebody's Slack or Teams account can do those three things in their
  name. The page that links an account says so, the audit log names the platform, and removing the
  link, the channel or the person ends it at once.
- **Rule 1 of AGENTS.md** names the exception. Asked "¿Añado esta excepción a la regla de solo lectura
  de Atesta?", the owner chose "Añadir la excepción" on 2026-12-24: «En una plataforma de chat, Atesta
  puede publicar sus propios mensajes y recibir lo que una persona le envía, y nada más».
