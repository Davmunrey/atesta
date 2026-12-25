# ADR-012: Tenant isolation with Postgres row-level security

- Status: accepted (2026-11-12); revised and accepted 2026-11-13 (adversarial spec review, before
  any code). Banned-object list extended 2026-11-13 (implementation review, PR 30): rewrite rules
  and referential actions, which also run as the owner.

## Context
CLAUDE.md rule 3 requires `organization_id` on every table. Two kinds of data have no single
tenant: user identities (one person can belong to several orgs) and the framework catalog
(content shared by all tenants, ADR-011). Isolation must not depend on every query carrying a
correct `WHERE` clause. Postgres runs FK and unique checks without row security, and TRUNCATE
ignores RLS.

## Decision
- Table classes, closed list. Adding a table or policy outside them requires updating this ADR:
  - Tenant tables: `organization_id NOT NULL`, RLS, only the standard `tenant_isolation` policy on
    the transaction-local setting `app.organization_id`. Named exceptions, one extra `FOR SELECT`
    policy each: `memberships` (`own_memberships_read`), `invitations` (`invitation_token_read`).
  - Tenant root: `organizations`, keyed by `id`; `tenant_isolation` on `id` plus `FOR SELECT`
    `own_orgs_read`.
  - Global identity: `users`; `FOR SELECT` self or co-member, `FOR INSERT` and `FOR UPDATE` self
    only, no DELETE.
  - Catalog tables: no RLS, SELECT only for `atesta_app`.
  - `alembic_version`: no privilege for `atesta_app`.
- Read branches are `FOR SELECT` policies only. Every write passes `tenant_isolation` (or the
  self policy on `users`).
- Runtime role `atesta_app`: NOBYPASSRLS, owns nothing, member of no role, grants only from
  SELECT, INSERT, UPDATE, DELETE (never TRUNCATE, REFERENCES, TRIGGER). Migrations run as
  `atesta_owner`. Tables are not FORCEd, so owner-owned views must use `security_invoker`, and
  materialized views, SECURITY DEFINER functions, rewrite rules (other than a view's `_RETURN`)
  and FK actions other than NO ACTION or RESTRICT are banned: each runs as the owner.
- Tenant context is set only by `identity.api.enter_org_context()`, for four reasons: a
  membership check, a valid invitation acceptance, creation of an org with a server-generated
  id, and `job` for worker jobs (scanning spec). Only the identity module may import
  `platform.tenancy` (import-linter). Job payloads carry ids only.
- FKs between tenant tables are composite with `organization_id`; unique and exclusion
  constraints lead with it. Cross-module FKs only to `organizations.id`.
- A schema linter, in CI and in the deploy job, fails on any unclassified table, any policy or
  grant that differs from the reviewed snapshot, single-column tenant FKs, and banned objects.
  Third-party tables (for example Procrastinate) must be classified here before merge.

## Consequences
A forgotten filter returns nothing instead of leaking. Every request runs in one transaction,
committed before the response. Catalog loads and offboarding need the owner role or a role the
offboarding spec defines. The policy predicate costs a little per query; the setting helpers
inline, so indexes leading with `organization_id` keep it cheap. Policy changes need a new
migration and a snapshot update in the same PR.

## Amendment 2 (accepted 2026-11-13, scanner-connectors spec)
New table class "queue tables" for Procrastinate 3.10.0 (`procrastinate_jobs`,
`procrastinate_events`, `procrastinate_periodic_defers`, `procrastinate_workers`): no
`organization_id`, no RLS; job arguments are ids only, enforced by a test. `atesta_app` gets
SELECT, INSERT, UPDATE, DELETE and EXECUTE on Procrastinate's functions; its ENUM types are
allowed as third-party objects. Procrastinate defines no SECURITY DEFINER function. Its schema SQL
is applied by an Alembic migration as `atesta_owner`. Any `atesta_app` session can read every
job's ids; accepted because arguments hold ids only.

Implementation notes (scanner PR 1): the migration checks the sha256 of the wheel's `schema.sql`
before applying it, and revokes EXECUTE on Procrastinate's functions from PUBLIC. Procrastinate's
own foreign keys between queue tables use ON DELETE CASCADE and SET NULL; the schema linter allows
referential actions only when both tables are queue tables, which carry no RLS and from which
`atesta_app` may already delete. The worker refuses to start if any Atesta task has a parameter
other than `<name>_id: str`.

## Amendment 3 (accepted by the owner 2026-11-23, organization-closure spec)

- **New class, "operator tables":** `erasure_receipts`. It has no `organization_id` foreign key,
  because it outlives the organization it records, and no RLS.
- **Permissions:** `atesta_app` has no privilege on it. Only `atesta_owner` writes it, through
  the operator command `apps/api/devtools/erase_org.py`.
- **What erasure does:** it deletes an organization's rows from every tenant table, in the order
  of the database's own foreign keys, then the organization, then users left without any
  membership.
- **Allowed only after a closure request:** an owner must have requested closure through the API,
  and 30 days must have passed.
- **The receipt** holds row counts per table and the operator's note; no names or content.

## Amendment 4 (accepted by the owner 2026-11-23, recorded-routines spec)

- **New named read policy:** `training_campaigns` gets `training_token_read`, `FOR SELECT` on
  `token_sha256 = app_setting_text('app.training_token_sha256')`. It works like
  `invitation_token_read`: someone with a secret training link reads that one campaign, and
  nothing else, before the organization is known.
- **New setting:** `app.training_token_sha256`, set only by
  `identity.api.enter_training_link_context()`. The token itself travels in the URL fragment and
  the request body, never in a query string (400), and is never stored.
- **Fifth reason to enter an organization's context:** `training_link`, after a campaign was
  read through a valid link that is open and not past its closing date. Writes then pass
  `tenant_isolation` as usual. The only write is one acknowledgement row (a name and an email),
  with at most 1000 per campaign.
- **Why not a user context:** the people who confirm training are often not Atesta users, and
  making them sign up would stop the routine from being used.

## Amendment 5 (accepted by the owner 2026-11-23, evidence-ingestion-api spec)

- **New named read policy:** `api_tokens` gets `api_token_read`, `FOR SELECT` on
  `token_sha256 = app_setting_text('app.api_token_sha256')`, set only by
  `identity.api.enter_api_token_context()`. Like `invitation_token_read`, it lets a caller who
  holds a token read that one row before the organization is known.
- **Sixth reason to enter an organization's context:** `api_token`, after the token was found,
  not revoked and not expired. Writes then pass `tenant_isolation` as usual: the token's last use
  and the evidence it records.
- **Scope:** a token is write-only (`evidence:write`); no endpoint reads data with it.
- **Why not a user session:** tools in a customer's CI have no person signed in, and a person's
  session must not be copied into a pipeline.

## Amendment 6 (accepted by the owner 2026-11-23, ADR-016, api-keys-v2 and mcp-server specs)

- **Keys may read.** Amendment 5 made a key write-only. With ADR-016, a key carries explicit
  scopes, and its read scopes (`compliance:read`, `incidents:read`) open read routes.
  - **Entering the context:** the key is resolved as before, through `api_token_read`, and
    the request then enters the key's organization with the reason `api_token`.
  - **What a read sees:** it passes `tenant_isolation` like any other request. It can see only
    the key's own organization, because no token route takes an organization in its path.
- **New tenant tables, standard policy only:**
  - `api_token_usage`: append-only, SELECT and INSERT;
  - `assessment_proposals`: SELECT, INSERT, and UPDATE only to record a person's decision.
- **No new named policy, setting or context reason.**

## Amendment 7 (accepted by the owner 2026-11-23, notifications spec)

- **Seventh reason to enter an organization's context:** `unsubscribe_link`. It is used only by
  `POST /api/v1/unsubscribe`, after the API has opened a sealed unsubscribe token and checked its
  age (60 days at most).
  - **What it may do:** set one optional notification preference to disabled, for the person
    and organization the token names, and write the audit event `notification.unsubscribed`.
  - **Why no session:** RFC 8058 one-click unsubscribe is a POST from the mail provider, with
    nobody signed in.
- **New tenant tables, standard policy only:**
  - `notification_preferences`: SELECT, INSERT and UPDATE;
  - `notification_deliveries`: SELECT and INSERT, and UPDATE only of the delivery status.
- **No named read policy and no new setting.** The token is sealed, not stored, so nothing is
  read before the organization is known.

## Amendment 8 (accepted 2026-11-24, ADR-017, operator-portal spec)

Status: accepted. The owner decided the substance and accepted the amendment on 2026-11-24,
relayed by the coordinator (ADR-017, "Owner decisions"; #405).

- **Second runtime role, `atesta_operator`:** used only by the operator service (ADR-017).
  - **Attributes:** LOGIN, NOSUPERUSER, NOBYPASSRLS, owns nothing, member of no role.
  - **Grants:** only through `rls_v1.grant()` (or its successor), like `atesta_app`, and never
    TRUNCATE, REFERENCES or TRIGGER.
  - **Defined in** `bootstrap.sql`, with no password.
- **It crosses tenants by design and never sets a tenant context.** No new context reason and no
  new setting. Isolation from content holds because the role has no privilege on content tables,
  not because of `app.organization_id`.
- **Closed column list.** Column-level grants only, no table-level SELECT. A table or column
  added here needs this amendment updated and both snapshots changed in the same reviewed pull
  request.

  | Table | SELECT columns | Writes |
  | --- | --- | --- |
  | `organizations` | `id`, `name`, `locale`, `created_at`, `trial_ends_at`, `closure_requested_at`, `closure_origin`, `suspended_at`, `suspension_reason` | UPDATE of `suspended_at`, `suspension_reason`, `closure_requested_at` (`closure_origin` is generated) |
  | `subscriptions` | `organization_id`, `plan`, `addons`, `note`, `updated_at` | INSERT of the same columns, UPDATE of all but `organization_id` |
  | `billing_profiles` (new) | every column | INSERT and UPDATE of every column but `organization_id` on UPDATE |
  | `memberships` | `organization_id`, `role` | none |
  | `invitations` | `organization_id`, `expires_at`, `accepted_at`, `revoked_at` | none |
  | `connections` | `organization_id`, `provider`, `status` | none |
  | `scans` | `organization_id`, `status`, `queued_at`, `finished_at` | none |
  | `api_tokens` | `organization_id`, `expires_at`, `revoked_at` | none |
  | `api_token_usage` | `organization_id`, `at` | none |
  | `audit_events` | `organization_id`, `action`, `occurred_at` | INSERT of `id`, `organization_id`, `action`, `target_type`, `target_id`, `metadata`, `request_id` |
  | `erasure_receipts` (operator) | `id`, `organization_id`, `closure_requested_at`, `erased_at`, `row_counts` | none |

  Every other tenant table, and `users`, gives `atesta_operator` no privilege. That covers
  assessments, evidence, statements, findings, check results, policies, training, incidents,
  access reviews, proposals and notification tables.
- **New named policies, all scoped `TO atesta_operator`:**
  - `operator_metadata_read`: `FOR SELECT USING (true)`, on each table in the list above that
    has RLS.
  - `operator_insert` (`FOR INSERT WITH CHECK (true)`) and `operator_update`
    (`FOR UPDATE USING (true) WITH CHECK (true)`) on `subscriptions` and `billing_profiles`;
    `operator_update` only on `organizations`. (Accepted text said one `operator_write` policy;
    a table holds one policy per name, so it is two. Amended with #445.)
  - `operator_audit_write` on `audit_events`: `FOR INSERT WITH CHECK (action LIKE 'operator.%'
    AND actor_user_id IS NULL)`. `actor_user_id` is also absent from the column grant.
  - `operator_audit_only` on `audit_events`: the same check, `AS RESTRICTIVE`. The standard
    `tenant_isolation` policy applies to every role and Postgres evaluates its
    `app_setting_uuid()` call for the operator's INSERT check, so the role needs EXECUTE on the
    two setting functions. The restrictive policy keeps the rule if the role ever sets
    `app.organization_id` itself (#445).
  - These are the only writes that do not pass `tenant_isolation`. For `atesta_app`, nothing
    changes: the policies do not apply to it.
- **New tenant table `billing_profiles`:** standard `tenant_isolation`, SELECT only for
  `atesta_app` (owners read it in the console), plus the operator policies above. Erasure
  deletes it like every tenant table.
- **New columns on the tenant root `organizations`:**
  - `suspended_at`, and `suspension_reason`, a text code held by a CHECK from a closed list; both
    NULL or both set;
  - `closure_origin` (`owner` or `operator`), NULL exactly when `closure_requested_at` is NULL.
    It is a stored generated column: `owner` when `closure_requested_by` is set, `operator`
    otherwise (#445);
  - `trial_ends_at`, 14 days after creation (operator-portal spec, owner answer 1), read by the
    operator role and written by no runtime role (#445).
  - `atesta_app` gains no write grant on them. Its table-level UPDATE on `organizations` becomes
    column-level UPDATE of `name`, `locale`, `updated_at`, `closure_requested_at` and
    `closure_requested_by` (#445).
- **New operator tables** (the class from amendment 3): no RLS, no `organization_id` foreign
  key, no privilege for `atesta_app`.
  - `operator_staff`: SELECT, INSERT, and UPDATE of role and `disabled_at`.
  - `operator_audit_events`: append-only, SELECT and INSERT.
  - `erasure_requests`: SELECT, INSERT, and UPDATE of the approval and cancellation columns.
  - Only `atesta_owner`, through the erasure runner, sets `executed_at` and the receipt link.
- **Linter and guard:**
  - **Grants snapshot:** the schema linter keeps a second grants snapshot for `atesta_operator`,
    read from `relacl` and `attacl` like the first.
  - **Content test:** a test enumerates every tenant table outside the list and asserts that
    the role has no table or column privilege on it.
  - **Startup guard:** the operator service runs the same guard as the API against its own role,
    and refuses to start under `atesta_app`. The API refuses to start under `atesta_operator`.
- **Why column grants and not SECURITY DEFINER functions or views:** the ban on SECURITY
  DEFINER functions above stands. ADR-017, "Database", gives the reasons.

## Amendment 9 (accepted 2026-11-24, #484; api-keys-v2 spec, issue 353)

Status: accepted. The owner chose the substance on 2026-11-24, in the session that built it:
"Job del worker, limitado por la BD". The owner accepted it on 2026-11-24 ("Aceptar todas (Recomendado)", #484).

- **A third write class for tenant tables: retention tables.** Until now a tenant table was
  either writable or append-only. A retention table is insert-only while a row is young, and
  `atesta_app` may delete the row once it reaches the table's age limit. It can never update it.
  - The closed list is `RETENTION_DAYS` in `platform/tables.py`. Today it holds one table:
    `api_token_usage`, 90 days. It leaves the append-only list.
  - Adding a table to the list needs this amendment updated in the same reviewed pull request.
    Audit events, evidence and every other append-only table stay append-only.
- **Grant:** `atesta_app` gains DELETE on `api_token_usage`, through `rls_v1.grant()`. No UPDATE.
- **New named policy `retention`:** `AS RESTRICTIVE FOR DELETE USING (at < now() - interval
  '90 days')`, for every role.
  - A restrictive policy is ANDed with the permissive `tenant_isolation`. A DELETE by the
    runtime role therefore reaches only rows of the current organization that are 90 days old.
  - The limit is in the database, not in the job: a wrong date or a missing WHERE in the code
    deletes nothing younger.
  - `rls_v1.py` is unchanged. The standard tenant policy is the same; this is one more named
    policy on one table, written in migration 0030.
- **Who deletes:** each organization's daily job, in that organization's context with the reason
  `job`. No new context reason, no new setting and no cross-tenant path.
- **Guard and linter:**
  - **Startup guard:** the runtime role is refused if it holds UPDATE (table or column) on a
    retention table, or if the table has no restrictive DELETE policy named `retention` for
    every role.
  - **Schema snapshot:** the policy and the grant are in `schema_snapshot.json`, so a change to
    the age limit is a reviewed diff.
- **Unchanged:** erasing an organization still deletes these rows as `atesta_owner` (amendment 3),
  and `atesta_operator` still reads only `organization_id` and `at` (amendment 8).
- **Why not a job that runs as `atesta_owner`:** the worker would then hold a role that bypasses
  RLS on every table. A narrow grant plus a restrictive policy keeps the worker on the runtime
  role and gives it one new ability: deleting its organization's old usage rows.

## Amendment 10 (accepted 2026-11-24, #484; consultancy-portfolio spec, issue 228)

Status: accepted. The owner chose the substance on 2026-11-24, in the session that built it. The
recommendation put to the owner was "Resumen de portfolio recorriendo las organizaciones una a
una, sin consulta global", and the answer "sí a todo, empieza por #228". The owner
accepted it on 2026-11-24 ("Aceptar todas (Recomendado)", #484).

- **One request may read several organizations, one transaction each.** "Every request runs in
  one transaction" (Consequences) gains one exception: the portfolio summary. After the request's
  own transaction has authenticated the caller, the API opens one further transaction per
  organization the caller belongs to, one at a time.
- **Each of those transactions is an ordinary member read:**
  - it enters the caller's user context, finds the caller's own membership of that organization
    and applies the same rules as `require_member` (unknown organization, expired access);
  - it then enters that organization's context with the reason `membership`;
  - it is read-only (`SET TRANSACTION READ ONLY`) and always rolled back.
- **What does not change:**
  - no query sees tenant rows of two organizations: `enter_org_context` still refuses a second
    organization in one transaction, and that refusal is what keeps the walk honest;
  - no policy, grant, setting or context reason is added, so the schema snapshot is unchanged;
  - only `identity.api` opens these transactions (`member_reads`), as it alone sets a context.
- **Bounded.** The walk stops at 250 organizations per request and reports how many it left out,
  so one person with many organizations cannot make a request of unbounded cost.
- **Why not one cross-tenant query:** it would need either a policy that lets a member read
  tenant rows outside the current context, on every table the summary touches, or a SECURITY
  DEFINER function, which this ADR bans. Both widen what a forgotten filter can leak. The walk
  costs more queries and keeps "a forgotten filter returns nothing".

## Amendment 11 (accepted 2026-11-24, #484; ADR-016 amendment 1, mcp-oauth spec, issue 354)

Status: accepted with ADR-016 amendment 1; the owner's "sí a todo" of 2026-11-24 covers its
three choices. The owner accepted it on 2026-11-24 ("Aceptar todas (Recomendado)", #484).

- **No new table, policy, setting or context reason.** An OAuth grant for an AI agent is a row
  of the tenant table `api_tokens`, which gains two columns: `kind` (`key` or `oauth`) and
  `oauth_client_id` (set exactly when the kind is `oauth`).
- **`api_token_read` is used as it is.** For a key, `token_sha256` is the hash of the secret. For
  a grant it is the hash of the issuer, the client id and the person's `sub`, taken from a token
  the API has already verified. Either way the caller proves the value before one row is read,
  and the organization is then entered with the reason `api_token`.
- **Grants and policies snapshot:** unchanged. `atesta_app` already holds SELECT, INSERT and
  UPDATE on `api_tokens`.

## Amendment 12 (accepted 2026-11-24, operator-portal spec, issue 474)

Status: accepted. The owner chose the substance on 2026-11-24, relayed by the coordinator, from
the options put to them: "Bandeja de salida (Recomendado)". The coordinator instructed that this
amendment be written as accepted.

- **The problem:** four service notices (organization suspended or reactivated, export
  requested, closure started by Atesta) are owed by actions of the operator service. Deferring a
  job writes the queue tables, on which `atesta_operator` has no privilege (amendment 8), and
  granting it the defer path would let it read every job's ids.
- **New class, "outbox tables":** `service_notices`. Columns: `id`, `organization_id`, `kind`
  (a closed list of the four notices), `created_at`, `sent_at`. No other column, and no customer
  content.
  - **No RLS and no organization foreign key,** like the queue tables (amendment 2): the rows
    hold ids and a kind only, and a row outlives the organization it names; the worker drops a
    notice whose organization no longer exists.
  - **`atesta_operator`:** INSERT of `id`, `organization_id` and `kind` only, through
    `operator_v1.grant()`. No SELECT, UPDATE or DELETE: it cannot read what it queued, change it
    or remove it.
  - **`atesta_app`:** SELECT, and UPDATE of `sent_at` only. The worker reads the pending rows
    with no tenant context, as it reads the queue tables, then sends each notice in its
    organization's context with the reason `job` and marks the row sent in that transaction.
- **When a row is written:** in the transaction of the action that owes it, so a refused or
  rolled-back action queues nothing.
- **How it is sent:** through the notifications module, as the new delivery kind
  `service_notice`, claimed once per person. It is not a preference: nobody can turn it off, and
  it reaches a suspended organization.
- **No new policy, setting or context reason.** `notification_deliveries.kind` gains the value
  `service_notice`. The grants are in both snapshots, and a test asserts the operator role's
  insert-only access.
- **Why not grant the defer path:** Procrastinate's tables hold every job's arguments across
  all organizations; the outbox holds only what the operator itself queued, and the operator
  cannot read even that.

## Amendment 13 (accepted 2026-12-24, ADR-018, api-integrators spec, issues 579 and 580)

Status: accepted. The owner answered "Si" on 2026-12-24, in the project chat, when asked whether to
accept the security rules already in use, among them what each API key may read and the webhooks.

- **Keys may read more.** Amendment 6 named two read scopes. Five join them: `evidence:read`,
  `routines:read`, `reports:read`, `scans:read` and `activity:read`. How a key enters its
  organization, and what it can see there, does not change.
- **New tenant tables, standard policy only:**
  - `webhook_endpoints`: SELECT, INSERT and UPDATE. It holds no secret;
  - `webhook_deliveries`: SELECT, INSERT and UPDATE. Ids, times and states, no customer content.
- **No new named policy, setting or context reason.** The worker delivers in the organization's
  context, with the reason `job`, and its job arguments are ids.

## Amendment 14 (accepted 2026-12-24, ADR-020, chat-notices spec, issues 629 and 630)

Status: accepted. The owner was shown a table of the chat apps' permissions, one of them recording
"Enterado" from the chat ("dejar constancia sin entrar en Atesta"), with a recommendation to accept
it, and answered "Adelante" (project chat, 2026-12-24).

- **New context reason `chat_action`.** A press of a button in Slack or Teams has no session. The
  request enters an organization only after two checks: the platform's signature over the request,
  and an AES-GCM value made by Atesta that names the organization and the message. It then writes one
  acknowledgement and its audit event.
- **New tenant tables, standard policy only:**
  - `chat_destinations`: SELECT, INSERT and UPDATE. Slack's credentials are stored sealed under a key
    that is not in the database, and are erased when the channel is removed;
  - `chat_deliveries`: SELECT, INSERT and UPDATE. Ids, times and states, no text;
  - `chat_acknowledgements`: append-only, SELECT and INSERT.
- **No table from workspace to organization.** It would have to be read without a tenant context.
  What arrives from a platform carries its organization sealed, or is not acted on.
- **No new named policy or setting.** The worker sends in the organization's context, with the
  reason `job`, and its job arguments are ids.

## Amendment 15 (accepted by the owner 2026-12-24, supplier-assessment spec, issue 601)

Status: accepted. The coordinator asked the owner whether to accept four security rules, one of
them the questionnaire answered through a link, and the owner answered "Si" on 2026-12-24. The
coordinator relayed that answer to the session that built it.

- **New named read policy:** `supplier_assessments` gets `assessment_token_read`, `FOR SELECT` on
  `token_sha256 = app_setting_text('app.assessment_token_sha256')`. It works like
  `training_token_read` (amendment 4): someone with a secret link reads that one row, and only to
  learn its organization.
- **New setting:** `app.assessment_token_sha256`, set only by
  `identity.api.enter_assessment_link_context()`. The token travels in the URL fragment and in
  request bodies, and the database keeps only its SHA-256.
- **New reason to enter an organization's context:** `assessment_link`, after an assessment was
  read through that policy. Under it the API reads the questionnaire and the organization's name,
  and inserts one response and its audit event.
- **The response is append-only** for `atesta_app`, so what a supplier declared cannot be changed.
- **Why not a user context:** a supplier's staff are not Atesta users, and an account would give
  them more than one page.

## Amendment 16 (accepted by the owner 2026-12-25, ADR-020 amendment 1, chat-desk spec, issue 670)

Status: accepted. On 2026-12-25 the owner was asked "¿Aceptas que Atesta identifique la cuenta de
Slack o Teams que le escribe?" and chose "Aceptar", described there as: "La base de datos permite
leer solo el enlace de esa cuenta, en modo lectura, para saber de qué empresa es."

- **New named policy `chat_account_read`** on `chat_destinations`, FOR SELECT only, with the setting
  `app.chat_account`. A signed request from Slack or Teams names an account and no organization. The
  policy shows the rows where a person linked exactly that account, and that are not removed. It
  shows no channel, no other account and no other table.
- The setting is written only after the platform's signature is verified, in a read-only transaction
  of its own that ends there. The request then enters one organization's context with the reason
  `chat_action`, and membership, role and standing are checked as for any request.
- **This replaces "no table from workspace to organization" of amendment 14** for people's own links
  only: a command carries no sealed value, so there is no other way to know who is asking.

## Amendment 17 (accepted by the owner 2026-12-25, customer-experience spec, issues 716, 718, 719 and 721)

Status: accepted, in two answers on cards of 2026-12-25.

- "¿Aceptas las reglas de datos que necesita la experiencia del cliente?", "Aceptar las dos": "Tu equipo lee solo los mensajes que
  un cliente le envía, y Atesta guarda el correo de los propietarios hasta mandarles el certificado de borrado." It covers the
  conversations with the team (#718) and the table `erasure_certificates` (#719).
- "¿Aceptas también las reglas de invitación, pausa, prueba y estado?", "Aceptar el resto": "Quien tenga el enlace ve empresa,
  quién invita, rol y correo parcial antes de entrar; un propietario pausa o suma 7 días; el estado es público." It covers
  the rest.

**Invited people (#716)**

- **New named read policy:** `invitations` gets `invited_person`, `FOR SELECT`, only outside an
  organization's context, on open invitations whose email equals the caller's own in `users`, when
  that email is verified. Both sides fold ASCII case only. The person sees what was sent to them and
  accepts it without the link; accepting passes the same checks as the link.
- **A link's holder reads what it offers before signing in:** organization, who invites, role, end
  of access and the invited address masked to its first letter and domain. Until now a link told
  nothing to anyone but the invited account. The token is 256 random bits, travels in the fragment
  and in request bodies, and was sent to that person. It uses `enter_invitation_context` and the
  existing reason `invitation`. Accepting still needs the invited, verified email.
- **Email to someone without an account:** the worker emails the invitation in the organization's
  context. The email holds no token. An organization emails at most 20 invitations in 24 hours, and
  a name that a mail program would turn into a link is left out.

**Conversations with the team (#718)**

- **New tenant tables:** `support_threads` and `support_messages`, append-only for `atesta_app`, with the standard policy.
- **`atesta_operator` reads them** through column grants (amendment 8's closed list grows by two tables) and the named policy
  `operator_support_read`. `opened_by` and `written_by` are not granted.
- **Who can write what:** `operator_support_answer` lets the operator's role insert an answer, the restrictive
  `operator_only_answers` nothing else, and the restrictive `customer_never_answers` keeps `atesta_app` from writing one.
- **Outbox:** `service_notices` gains the kind `support_answered`, whose id is the answer's own, so the row still holds ids and
  a kind only.

**An organization leaves (#719)**

- **`organizations.paused_at`:** `atesta_app` may update it, like the closure columns. An owner's pause makes the organization
  read-only in the same enforcement point as the ended trial; jobs and public links stop as they do for a suspension.
- **New global table `erasure_certificates`:** one row per erasure request, with the organization's name, its language and the
  addresses of whoever were its owners. No role but `atesta_owner` has any privilege on it, so neither service reads it. The
  erasure command writes it in the transaction that deletes the organization, drops each address once its certificate is sent, and
  deletes what is left 30 days after the erasure.
- **The erasure command sends email:** its task role may call `ses:SendEmail` as the notices address, and nothing else is added.
- **Outbox:** `service_notices` gains the kind `closure_cancelled_by_operator`.

**The end of the trial (#720)**

- **`organizations.trial_extended_at`:** `atesta_app` may update it and `atesta_operator` reads it. The end is computed from it
  and `trial_ends_at`, which still no role but the migration role writes. The API writes it once, with the
  time of the request; the column itself would accept another date.

**The state of the service (#721)**

- **New global tables `service_incidents` and `service_incident_updates`:** which part of Atesta has a problem and what the team
  wrote about it. They hold nothing about a customer, so they have no `organization_id` and no RLS.
- **Append-only:** `atesta_app` may only read them, `atesta_operator` may read and add, through column grants, and the moment of
  each row is the database's. The startup guard refuses a customer service that could write them.
- **`GET /api/v1/status` needs no session** and returns the same to everybody.

## Amendment 18 (accepted by the owner 2026-12-25, evidence-requests and trust-page specs, issues 654 and 737)

Status: accepted. On 2026-12-25 the owner was asked on a card "¿Aceptas que alguien sin cuenta entre por estos dos
enlaces?" and chose "Aceptar los dos": "Un tercero responde una petición de evidencia (texto y un enlace, sin archivos), y
cada cliente puede publicar lo que elija." The card's reason said: "Cada enlace abre solo lo suyo. Nada es público hasta que
un administrador lo publica, y puede retirarlo."

**Evidence asked for through a link (#654)**

- **New named read policy:** `evidence_requests` gets `evidence_request_token_read`, `FOR SELECT` on
  `token_sha256 = app_setting_text('app.evidence_request_token_sha256')`. It works like
  `assessment_token_read` (amendment 15): someone with a secret link reads that one row, and only to
  learn its organization.
- **New reason to enter an organization's context:** `evidence_request_link`. Under it the API reads
  the request and the organization's name, and inserts one answer and its audit event.
- **The answer is append-only** for `atesta_app`, and is not evidence until a member accepts it.

**A page the organization publishes (#737)**

- **New named read policy:** `trust_pages` gets `trust_page_read`, `FOR SELECT` on
  `published AND address = app_setting_text('app.trust_address')`. Whoever has the address reads that
  one row, and only while it is published.
- **New reason to enter an organization's context:** `trust_page`, after a published page was read
  through that policy. Under it the API only reads: the organization's name and standing, and whether
  the records still support what an admin picked. It answers with what was picked, never with the rest.
- **The address is stored as it is.** It is made to be shared, and an admin copies it again. It has
  128 random bits, so that nobody finds out who uses Grulla by trying addresses.
- **What becomes public is the admin's choice,** item by item. No default publishes anything.

## Amendment 19 (accepted 2026-12-25, account-deletion spec, issue 778)

Status: accepted. On 2026-12-25 the owner was asked "¿Aceptas que Atesta borre la cuenta de quien lo pida?" and
chose "Aceptar la regla", described there as: "La cuenta se borra en unas 6 horas y sin vuelta atrás; si una
organización aún la cita, queda sin nombre ni correo."

- **`users.deletion_requested_at`:** a person with no organization asks for their account to be deleted. `atesta_app` may
  already update a person's own row, so no grant changes. From then on the API refuses every request of that account.
- **The erasure command deletes accounts:** as `atesta_owner`, it deletes the account in the customers' Cognito pool and then the
  row. While an organization's record still references the row, it stays without email, name or subject. The erasure of an
  organization sets the same column for the people it leaves with none, where it used to delete the row only.
- **One new right:** the erasure task's role may call `cognito-idp:AdminDeleteUser` on the customers' pool. No service that
  answers requests can.

## Amendment 20 (accepted by the owner 2026-12-25, employee-training spec): links that name their row

Status: accepted. On 2026-12-25 the owner was asked on a card "¿Aceptas que los empleados entren por enlace propio, sin cuenta?" and
chose "Aceptar". The limits on emails and on what the shared link proves came later, from the review, and only narrow it.

Employees read and answer trainings, and report what they see, without an account (`employee-training.md`).

- **Sealed links:** a token sealed with AES-GCM under `ATESTA_NOTIFICATIONS_KEY`, bound to its purpose, holds the organization's
  id and a row's id. Opening it needs no read before the context, so it adds no named read policy. Nothing about it is stored.
  A link kept as a hash (amendments 4 and 15) cannot be written again, and each reminder and each training page has to.
- **What it enters:** the organization's context, for the existing reason `training_link` or for a new one, `report_link`. The row
  it names must then exist and still be open: a recipient still on the list, or the organization's one open report link. The
  earlier links, found by their SHA-256 (amendment 4), keep working.
- **Email to people without an account:** the worker emails those an administrator put on the list, in the organization's context.
  An organization without a contracted plan lists at most 25. Emails have a daily limit, and stop when the organization is stopped, its trial has ended or it asked to
  close. A name that a mail program would turn into a link is left out.
- **New tenant tables:** `training_people`, `training_recipients`, `training_attempts`, `employee_report_links`,
  `employee_reports` and `employee_report_decisions`, with the standard policy. Attempts, reports and decisions are append-only for
  `atesta_app`.
- **Consequence:** whoever holds that key can make links to any organization's training or report page. It opens nothing else:
  those pages show the training or the organization's name, and take answers and reports.
- **`training_acknowledgements.own_link`:** only a person's own link completes a training for them. What comes through the shared
  link is recorded apart, because whoever has it types the name.

## Amendment 21 (accepted by the owner 2026-12-26, account-reading spec, issues 835 and 836)

Status: accepted. On 2026-12-25 the owner decided on a card what may be kept, quoted below. On 2026-12-26 the owner was asked
"¿Aceptas la regla escrita sobre los datos de las cuentas?" and chose "Aceptarla", described there as: "Se guardan nombre,
correo, estado, fecha de alta y rol; se borran a los 24 meses. Nunca cuándo entra cada persona."

- "¿Qué datos de cada cuenta puede guardar Grulla?", "Nombre, correo, estado y rol": the name, the email, whether the account is
  active, the date it was opened and its role (in a directory, the administrator roles; in an application, the one it gives), erased
  24 months after the person leaves. When a person signs in is not kept, and is never asked for.
- **New tenant tables, standard policy:** `account_readings` is append-only for `atesta_app`. `system_accounts` and
  `account_changes` are the first of a new class, **aged out**: `atesta_app` may read, add and change them, and may delete a row
  only 24 months after its account was last seen.
- **Named policy `retention`** on both, restrictive and for DELETE only, as on `api_token_usage`: the job deletes, and the
  database sets the limit. The startup guard refuses a service whose tables lack it. A trigger on each table refuses to move
  back the day an account was last seen, or a change to another account, so nobody makes a row old in order to delete it.
- **`scans.accounts_key`:** the private key that opens the list of one attempt. A check constraint allows it only while the scan is
  open, so the encrypted list in the write-once store cannot be opened afterwards. It is never logged.
- **No new context reason and no cross-tenant read.** The daily job works in one organization's context, with the reason `job`.
