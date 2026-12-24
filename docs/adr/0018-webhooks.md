# ADR-018: Webhooks carry ids only, to addresses the customer chooses

- Status: accepted (2026-12-24). The owner answered "Si" on 2026-12-24, in the project chat, when
  asked whether to accept the security rules already in use, webhooks among them.
- Issue: #580. Spec: `docs/specs/api-integrators.md`, part B.

## Context

Integrations need to know when something changes. Until now Atesta has called only a closed list
of hosts (Microsoft, Google, AWS). A webhook makes it call an address typed by a customer, from
inside the application network, and may take data outside the EU.

## Decision

- **Ids only.** A notice says what kind of thing changed, which one and when. The receiver reads the
  detail with an API key, so scopes, plan and usage log apply. A misdirected notice discloses no
  customer content, and no content leaves the EU (ADR-007).
- **Standard Webhooks** for headers and signature, so receivers use existing libraries.
- **The secret is derived, not stored:** HMAC-SHA256 of the address's id and version under
  `ATESTA_WEBHOOK_KEY`. A copy of the database signs nothing. Losing or changing the key means
  every customer rotates.
- **Fed by the audit log.** `platform.audit.record` calls registered listeners in the caller's
  transaction; the notifications module registers one. No module has to remember to publish. The
  public event names are a separate list, so audit codes stay free to change.
- **One job per notice,** at a priority below every other job.
- **The worker checks each address** on each attempt: every resolved address must be public, and it
  connects to the one it checked, so DNS cannot change the answer in between.
- **Not a write to customer systems (rule 1):** Atesta asks for no permission in them. The customer
  publishes an address of its own to be told.

## Not chosen

- **Full payloads:** fewer calls for the receiver, but compliance data would travel to any address
  typed in a form.
- **Encrypting stored secrets:** another secret store to protect and rotate, for no gain.
- **A webhook service (Svix, EventBridge API destinations):** another processor, or AWS resources
  per customer.

## Consequences

- The worker needs outbound HTTPS to any public host. The DNS firewall (#458) cannot move from
  `ALERT` to `BLOCK` while the worker sends webhooks from the same network. Before that switch,
  webhooks move to a sender of their own, or stay off. They are off by default.
- The queue runs one job at a time, so a slow receiver can hold it for up to 10 seconds, plus DNS,
  per attempt.
