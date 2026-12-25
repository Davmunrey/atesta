# Spec: hosted environment, ready to deploy

- Issue: #202. Builds on `infra-dev.md`, ADR-003, ADR-004, ADR-007 (and amendment 1), ADR-012.
- Status: written in `infra/` and never applied (2026-12-25; the criteria below were not checked again one by one).
  Nothing runs in AWS: the owner postponed AWS until after the 2026-12-18 go/no-go
  and asked for everything to be ready to deploy in a day (2026-11-23).

## Problem

Pilots and the first customers need Atesta hosted in AWS eu-south-2. Today only the Cognito pool,
GitHub OIDC and budgets exist as code, for dev. Writing, reviewing and validating the rest can
happen now, at no cost. Applying it is the owner's decision.

## Acceptance criteria

- [ ] **Modules in `infra/modules/`.** Each is validated by `tofu validate`, and pytest asserts its
  security settings:
  - **`kms`:** customer-managed keys for the database, the evidence bucket and logs.
  - **`network`:** a VPC across two availability zones. Containers and the database sit in private
    subnets, and nothing in them takes inbound traffic from the internet. Outbound access is
    either through VPC endpoints for AWS services or through a NAT gateway; the choice is
    recorded with its cost.
  - **`rds`:** PostgreSQL 18, the newest major Amazon RDS offers in eu-south-2 (#299; checked
    2026-11-23 in the [RDS for PostgreSQL release calendar](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html),
    newest minor 18.6, and the [Multi-AZ DB cluster Region table](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.RDS_Fea_Regions_DB-eng.Feature.MultiAZDBClusters.html),
    "Europe (Spain): All PostgreSQL 18 versions"; 19 is only in the Database Preview
    environment). Parameter group family `postgres18`. Encrypted with the database key, not
    publicly accessible, TLS required (`rds.force_ssl` 1). Statements are never logged
    (`log_statement` none, `log_min_duration_statement` -1). Connections are logged with
    `log_connections` = `receipt,authentication,authorization`: PostgreSQL 18 turned the boolean
    into a list, and RDS documents that list as the old `1`. CI and `compose.yaml` run the same
    major (`postgres:18.7`, pinned by digest), and a test keeps the RDS major, the parameter group
    family and the image major equal. Backups are kept 14 days in dev and 35 in prod; prod is
    Multi-AZ. The database roles follow `bootstrap.sql` (`atesta_owner` for migrations,
    `atesta_app` for runtime). A one-off `bootstrap` task (API image, `python -m atesta_api.platform.db_bootstrap`) runs
    `bootstrap.sql` as the RDS master user and gives each role LOGIN with the password in its
    own connection-URL secret. The master password reaches the task only as an ECS secret (the
    `password` key of the RDS-managed secret). The task prints role names only, never a password
    or URL, and running it again changes nothing but the passwords.
  - **`ecs`:**
    - The API and the worker run as Fargate services. One task definition per scan follows
      ADR-004, with a task role scoped to that tenant's prefix.
    - Secrets come from Secrets Manager, never from environment files.
    - Logs go to CloudWatch with a retention period; no secrets or customer content (rule 2).
    - The API runs with uvicorn's access log off, so the sign-in callback's query string (the
      OAuth code and state) never reaches CloudWatch (#257; `apps/api/tests/test_app_image.py`).
      The load balancer's access logs do record it: accepted, because the code is single-use,
      short-lived and bound to the PKCE verifier held only in the sealed `atesta_auth` cookie, and
      the log bucket is private, encrypted and retention-limited (`infra/modules/ecs/api.tf`).
  - **`web`:**
    - The static export lives in a private S3 bucket behind CloudFront with origin access control.
    - `/api/*` and `/auth/*` go to the API's load balancer.
    - A response headers policy carries the CSP built by `scripts/csp.ts`, HSTS, nosniff,
      `Referrer-Policy: same-origin`, and `no-referrer` on `/invite`, `/training` and `/report`
      (web-shell spec).
  - **`s3-evidence`:** private and encrypted with its key. Versioning is on and public access is
    blocked. Keys use the `<organization_id>/` prefix that the evidence model already checks.
    - Object Lock (owner, 2026-11-23, #263): every object version is retained 365 days in
      governance mode by default. A lifecycle expiration cannot delete a locked version (AWS,
      "Managing S3 Lifecycle policies with Object Lock"), so replaced versions live at least that
      long; the 90-day noncurrent rule applies after.
    - The bucket policy denies `s3:BypassGovernanceRetention` to every principal except the
      erasure task's role (owner, 2026-12-25, #690). The deploy role's `s3:*` on the environment's
      buckets therefore cannot remove a locked version. The erasure task deletes every version
      under the prefix of an organization whose erasure was approved and is due. IAM does not know
      which organization that is: the command limits it, not the policy.
    - Residual, accepted with governance mode: whoever can change the bucket policy or run a
      task as the erasure role (the owner, the apply role) can lift the lock. Compliance mode would close that and would also block
      GDPR erasure for the retention period.
    - Every read, download or export of a stored evidence file recomputes its sha256 and refuses
      a mismatch with a stable error code and an audit event, never serving the file. Ingest
      already checks each scan output against its manifest; the first other read path is
      evidence uploads (#222), which carries this rule as an acceptance criterion.
  - **`ses`:** a sending identity for notification email. Where it sits is decided by ADR-007
    amendment 1.
- [ ] **Environments:** `infra/envs/prod` mirrors `dev` with prod sizes. Each has its own state
  bucket and account.
- [ ] **Deploy workflow:**
  - It is triggered manually.
  - It builds the images and the static export, runs migrations as `atesta_owner`, deploys,
    and runs a smoke check.
  - It uses the OIDC roles only (no long-lived keys) and the existing `test_ci_workflow` hardening
    rules (pinned actions, least permissions).
- [ ] **Runbook `docs/runbooks/deploy.md`:** the owner's one-day path. It lists the account steps
  only the owner can take, the first apply, DNS and certificates, the first deploy, smoke tests
  and rollback.
- [ ] **Cost estimate:** a monthly estimate for dev and prod in the runbook, from the AWS Pricing
  Calculator for eu-south-2, checked against the budget alerts (150, 250 and 400 EUR).

## Verified on 2026-11-23

**Available in eu-south-2.** Source: the AWS public regional services table,
\`https://api.regional-table.region-services.aws.a2z.com/index.json\`, which lists the following
in eu-south-2:
- Amazon ECS, Amazon RDS for PostgreSQL (and Aurora PostgreSQL), KMS, S3 and CloudFront;
- Secrets Manager, CloudWatch and CloudWatch Logs, Elastic Load Balancing, SES and ECR;
- Cognito, WAF, ACM, VPC, NAT Gateway, PrivateLink and AWS Backup.

**AWS Fargate.** The ECS guide's Fargate Regions page lists Europe (Spain) eu-south-2 for Linux and
Windows containers:
\`https://docs.aws.amazon.com/AmazonECS/latest/developerguide/AWS_Fargate-Regions.html\`.

**ENS High scope.** Source: \`https://aws.amazon.com/compliance/services-in-scope/ENS-High/\`,
last updated 6 November 2025, read in the services table only.
- **Marked in scope:** Amazon ECS, ECR, RDS, KMS, S3, Secrets Manager, CloudWatch, CloudWatch Logs,
  Elastic Load Balancing, SES, Cognito, WAF, ACM and VPC.
- **CloudFront:** in scope with one exclusion, "content delivery through Amazon CloudFront Embedded
  Point of Presence". Atesta does not use that feature.

## Still open

- **Fargate and ENS High:** Fargate is not named separately in the ENS High table, though ECS is.
  The owner should confirm in the ENS High certificate (AWS Artifact, which needs an account)
  whether ECS on Fargate is covered. If it is not, the containers run on ECS with EC2 capacity
  instead.
- **CloudFront and ADR-007 amendment 1:** CloudFront serves from global edge locations. It carries
  the static web app and proxies API traffic. Whether that counts as processing customer data
  outside the EU needs a decision. A web-only distribution with the API served directly from
  eu-south-2 avoids the question.
- **Cost:** compare NAT Gateway with VPC endpoints for this traffic using the AWS Pricing
  Calculator in eu-south-2, at build time.

## Out of scope

- Creating accounts, buying domains, or applying anything (owner).
- WAF rules and per-token rate limits (later, at the edge).

## Test plan

- `tofu fmt -check` and `tofu validate` for every module and environment in CI.
- pytest over the HCL (as `infra/tests` does today):
  - encryption on;
  - no public database;
  - private subnets for tasks;
  - an S3 public access block;
  - log retention set;
  - secrets only from Secrets Manager;
  - headers policy present on CloudFront.
