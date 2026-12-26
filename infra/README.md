# infra

OpenTofu for production on OVHcloud (`ovh/`, ADR-022) and for AWS eu-south-2 (Spain), kept as an option (ADR-007).

```text
infra/
  modules/        platform (composes the rest), network, kms, rds, s3-evidence, ecr, ecs,
                  web, ses, cognito, staff-cognito (operator portal), scan-org (one
                  customer's scan roles), github-oidc, uptime (asks from outside
                  whether the service answers)
  entra/          the Microsoft app registration, as code
  envs/dev/
  envs/prod/
```

`ovh/` is production on OVHcloud, inside the EU (ADR-022; docs/specs/eu-hosting.md).
`ovh/files` is what runs on its two servers, `ovh/web` the web server, and `ovh/identity` what stays in
AWS: sign-in, email and alarms. Everything below is the AWS code, kept for a customer that needs data in Spain.

Accounts: management, prod, dev (log archive from month 6). Deploys from GitHub Actions via
OIDC, no long-lived keys. Budget alerts at 150, 250 and 400 EUR/month.

## Status (2026-12-26)

Nothing is applied. Modules `kms`, `network`, `s3-evidence`, `rds`, `ses`, `ecr`, `ecs` and `web` follow
docs/specs/hosted-environment.md. `modules/platform` composes them, and `envs/dev` and `envs/prod`
call it with their sizes only, so prod cannot drift from what dev exercises. Both environments
are validated (`tofu validate`) and their security settings are tested (`infra/tests`). Deploying is `.github/workflows/deploy.yml`; the steps, rollback and costs are in
[docs/runbooks/deploy.md](../docs/runbooks/deploy.md).

- `rds`: PostgreSQL 18, the newest major RDS offers in eu-south-2 (#299). The engine major, the
  parameter group family (`postgres18`) and the CI and compose image major move together;
  `infra/tests` fails when they differ. The application roles come from `apps/api/migrations/bootstrap.sql`, run once as the
  master user. Their connection URLs go into the two secrets the module creates; values are set by
  hand, never committed.
- `ecr` comes first: images are pushed, then `envs/dev` takes them pinned by digest (`images`);
  until `images` is set, no ECS resource is planned.
- `ecs`: the scan task definition carries no role; the worker passes a per-org role whose path is
  `atesta-scan/<env>/` and whose permissions boundary is `scan_boundary`. The Fargate runner, the
  S3 scan store and the egress allowlist are built (#444, #453, #454) and have never run in AWS.
- `ecs` also holds the scheduled erasure task, which deletes a closed organization's rows and files as
  `atesta_owner` (docs/runbooks/offboarding.md).
- `network`: a DNS firewall with an allowlist. It alerts and does not block while the worker sends webhooks
  (ADR-018).
- `web`: CloudFront needs its certificate in us-east-1 (a certificate only, no customer data);
  the load balancer's is in eu-south-2 and names `api_origin_domain`. Both come from the
  `edge` variable, null until the owner has a domain.
- `ses`: dev creates it only when `mail_domain` is set. The `mail_dns_records` output lists the
  DKIM, MAIL FROM and DMARC records to publish.

## First apply

`modules/cognito`, `modules/github-oidc` and `envs/dev` follow docs/specs/infra-dev.md. The owner
postponed AWS. CI runs `tofu fmt`, `tofu validate` and the HCL checks in
`tests/`. Local sign-in works meanwhile with `apps/api/devtools/fake_cognito.py`.

Once the dev account exists (owner, with IAM Identity Center credentials):

```bash
cd infra/envs/dev
tofu init -backend-config="bucket=<state bucket>"
tofu apply -var state_bucket=<state bucket> -var budget_email=<alerts address>
```
