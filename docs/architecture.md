# Architecture

How the parts of Grulla fit together. Each decision and its reasons are in an
[ADR](README.md#architecture-decisions); this page is the map between them.

**What is real today:** everything below runs on a developer's machine and in CI. Production is
written in `infra/` and has never been applied.

## The system and what surrounds it

```mermaid
flowchart LR
  member([Member]) --> web[Console and public site]
  auditor([External auditor]) --> web
  staff([Grulla team]) --> portal[Operator portal]
  tools([Customer's tools and AI agents]) -->|API key| api[API]
  web --> api
  portal --> opapi[Operator API]
  api --> db[(PostgreSQL)]
  opapi --> db
  worker[Worker] --> db
  worker --> scan[Scan container]
  scan -->|read-only| cloud[Microsoft 365, Google Workspace and 30 applications]
  scan --> files[(Evidence store)]
  worker --> files
  api --> files
  worker -->|email, webhooks, Slack and Teams| out[Outside services]
```

## What runs

| Part | Code | What it does | Trusts |
| --- | --- | --- | --- |
| Console and public site | `apps/web` | Next.js static export: no server of its own. Talks only to its own origin | Nothing; the API checks every request |
| API | `apps/api` | FastAPI modular monolith. Signs people in and keeps the session in sealed cookies | Tokens after signature, issuer and audience checks |
| Worker | `apps/worker` | Background jobs from a queue kept in PostgreSQL (ADR-003) | Job arguments, which are ids only |
| Scan container | `scanner` | One per scan (ADR-004): checks that access is read-only, then runs the pinned Prowler, or reads the application as its file in `catalog/connectors/` says | Its job and its credential |
| Operator API and portal | `apps/operator`, `apps/operator-web` | The Grulla team's tool: organization metadata, never content (ADR-017) | A separate staff sign-in and database role |
| MCP server | `apps/mcp` | Tools for AI agents, each one a call to the API (ADR-016) | The caller's own key. The hosted form is off |

Shared code: `packages/core` holds the domain rules as pure functions with no input or output, and
`packages/ui` the design tokens and components of both web apps.

## Inside the API

One deployable, split into modules that reach each other only through `api.py` (ADR-008).

| Module | Owns |
| --- | --- |
| `identity` | Organizations, people, roles, sessions, API keys, closure and erasure. The only one that sets the tenant context |
| `connections` | Connections, consent and verification: Microsoft 365, Google Workspace and the products in `catalog/connectors/` |
| `scanning` | Scans, their ingestion, findings and regressions |
| `compliance` | Frameworks, controls, assessments, reviews, the registers, the dossier and the report |
| `evidence` | Statements, files and their malware state |
| `notifications` | Email, webhooks, Slack and Teams |
| `billing` | Plans, limits and billing details |
| `ai` | Drafts for a person to edit: the call to the model, its monthly limit and the checks on its answer (ADR-010). Off: no provider is configured |

`platform` is a shared base (database, tenancy, audit, errors, languages) that imports no module.

`uv run lint-imports` enforces these boundaries in CI, and three more: jobs call modules only
through `api.py`; only `identity` imports the code that sets the tenant context; and the customer
API never imports the operator service.

**Contract:** the API's OpenAPI document is committed, the web client's types are generated from it,
and tests on both sides fail when either is stale.

## The compliance model

```mermaid
flowchart LR
  check[Scanner check] --> control[Common control]
  evidence[Evidence] --> control
  review[Human review] --> control
  control <-->|mapping, with source and reviewer| req[Requirement]
  req --> fw[Framework pack]
```

Evidence attaches to common controls, and frameworks map their requirements to those controls
(ADR-011). So one scan and one document serve every framework, and a new framework is a folder in
`catalog/frameworks/`, not code. Packs are loaded into the database by the migration role, with
`atesta_api.ops.catalog`; the application can only read them.

A status comes from a deterministic check or from a person (ADR-005). A control marked `manual`
never passes because of a scan.

## Three flows

**A person records an assessment.**
1. The browser sends its session cookie; a write must also come from the web's own origin.
2. `identity` checks the membership and role, and opens the transaction in that organization's context.
3. `compliance` writes a new row (history is never overwritten) and an audit event in the same
   transaction.
4. The answer goes out only after the commit.

**A scan.**
1. A daily job or a person queues it. The worker starts one container, which fetches that
   connection's credential itself.
2. The container checks that its permissions are read-only. Anything extra stops the scan.
3. Prowler runs, resource dumps are stripped, and the results are written once with a hashed manifest.
4. The worker verifies the manifest and the tenant, stores the results, and defers scoring.
5. A control that passed and now fails is recorded, and owners and admins are told.

**A notice.** The event and its job are written in one transaction, so neither exists without the
other. The worker sends it and records the outcome. A request to a webhook, Slack or Teams is made with
no transaction open, so a slow receiver holds no database lock.

## Tenant isolation

Every tenant table has `organization_id` and PostgreSQL row-level security (ADR-012). With no
context set, a query returns nothing. The database roles divide the risk:

| Role | Used by | Can |
| --- | --- | --- |
| `atesta_app` | API and worker | Read and write one organization at a time, under row-level security; read the catalog |
| `atesta_operator` | Operator API | Across organizations: read a closed list of metadata columns, set plans and billing details, suspend, and record closures and erasure requests. No privilege on content |
| `atesta_owner` | Migrations, catalog loads and the scheduled erasure task | Everything. The API, the worker and the operator service never hold it |

The API and the operator service refuse to start under the wrong role.

## Production, once applied

Production is two servers on OVHcloud, in France, Germany or Poland (ADR-022): one with the web, the
API, the operator portal and PostgreSQL, the other with the worker, the scans and the antivirus.
Sign-in, email and alarms stay in AWS. The design is in
[specs/eu-hosting.md](specs/eu-hosting.md) and the steps in
[runbooks/deploy-ovh.md](runbooks/deploy-ovh.md).

## In AWS, for a customer that needs data in Spain

```mermaid
flowchart TB
  user([Browser]) --> cf[CloudFront]
  cf --> site[(S3: static site)]
  cf -->|/api and /auth| alb[Load balancer]
  subgraph vpc[Private network, eu-south-2]
    alb --> api[API on Fargate]
    api --> rds[(RDS PostgreSQL 18)]
    worker[Worker on Fargate] --> rds
    worker --> task[Scan task, one per scan]
    task --> proxy[Egress proxy, fixed list of hosts]
    task --> s3[(S3 evidence, Object Lock)]
    api --> s3
    worker --> s3
  end
  proxy --> tenants[Microsoft Graph, Google APIs]
  s3 --> guard[GuardDuty malware scan]
  guard --> queue[SQS] --> worker
```

- **Sign-in:** Cognito with a mandatory second factor. The operator portal has its own pool, its own
  CloudFront distribution and its own service behind the same load balancer.
- **Keys and secrets:** KMS keys managed by Grulla; secrets in Secrets Manager.
- **Scheduled erasure:** a task runs every 6 hours as `atesta_owner` and erases the organizations whose
  approved date has passed. It deletes database rows, then the stored files.
- **Residency:** everything in eu-south-2, except what ADR-007 lists.
- **Environments:** `dev` and `prod` share one module, `infra/modules/platform`, and differ in size.
- **Deploying, rolling back and cost:** [runbooks/deploy.md](runbooks/deploy.md).

## Limits accepted on purpose

- **One queue in the database.** ADR-008 says what would move ingestion to its own service: more than
  200 scans a day, or ingestion slowing the API.
- **No server-side rendering.** The web is static files, so there is no Node server to run or patch.
- **DNS filtering cannot block yet** while the worker sends webhooks to addresses customers choose
  (ADR-018).
- **Security gaps** are listed, each with its reason, in [SECURITY.md](../SECURITY.md).

## Where to look next

| To change | Read |
| --- | --- |
| A table | [data-model.md](data-model.md), then ADR-012 |
| A screen | [DESIGN.md](../DESIGN.md) and [specs/ui-package.md](specs/ui-package.md) |
| A framework | [catalog/README.md](../catalog/README.md) and ADR-011 |
| A connector or a scan | [specs/scanner-connectors.md](specs/scanner-connectors.md) |
| The public API | [specs/api-integrators.md](specs/api-integrators.md) and [integrations/evidence-api.md](integrations/evidence-api.md) |
| A job | [apps/worker/README.md](../apps/worker/README.md) |
