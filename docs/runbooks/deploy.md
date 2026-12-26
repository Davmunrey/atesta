# Runbook: deploy Grulla to AWS

The owner's one-day path from no AWS account to a running environment (hosted-environment spec,
issue #220). Do dev first, end to end; prod repeats the same steps in its own account.
Everything here is code in `infra/` and `.github/workflows/deploy.yml`; nothing has been applied.

## 0. Decide before you start

| Decision | Why it blocks | Where |
|---|---|---|
| CloudFront in front of the API, or not | Edge locations are global; the app is single-origin, so it routes `/api` and `/auth` through the same distribution. Accept it in ADR-007 amendment 1, or choose another option | PR #254, "For the owner" |
| ECS on Fargate under ENS High | The ENS High scope lists ECS but not Fargate by name. Check the certificate in AWS Artifact (needs an account) | hosted-environment spec, "Still open" |
| One way out to the internet in prod, or two | It sets a quarter of the cost and what a zone failure stops. The code has one | 5b |
| The domain | Certificates, CloudFront aliases, the Cognito callback and SES all need it | below |

## 1. Accounts (owner only)

1. Create an AWS Organization with a management account, then two member accounts: `atesta-dev`
   and `atesta-prod`. Sign in through IAM Identity Center, never with root keys.
2. In each member account, **enable the eu-south-2 (Spain) region**. It is an opt-in region.
   eu-west-3 (Paris, prod only, for Cognito email) and us-east-1 (CloudFront certificate) are on
   by default.
3. In each account, create the OpenTofu state bucket in eu-south-2. Name it something like
   `atesta-<env>-tofu-state-<account id>`, with versioning on, public access blocked and SSE on.

## 2. First apply from your laptop (base layer)

With Identity Center credentials for the account, and OpenTofu 1.13.12 (`infra/.opentofu-version`):

```bash
cd infra/envs/dev
tofu init -backend-config="bucket=<state bucket>"
tofu apply -var state_bucket=<state bucket> -var budget_email=<alerts address>
```

**This creates:**
- the keys, the network and the evidence bucket;
- the database and its secrets;
- the registries, Cognito (the customer pool and the operator portal's staff pool), the GitHub
  roles and the budget alerts.

It creates no ECS service, no NAT gateway, no interface endpoint and no CloudFront yet: `images` and
`edge` are still unset. Note the
outputs `deploy.repositories` and `github_oidc` (the plan and apply role ARNs).

In prod, also pass these. The Cognito email identity is created in eu-west-3, and
`platform.cognito_dns` lists its DNS records.

```bash
-var app_url=https://app.<domain>
-var admin_url=https://admin.<domain>
-var cognito_mail_domain=<domain>
-var cognito_from="Grulla <no-reply@<domain>>"
```

## 3. Domain, certificates and DNS

1. Request two ACM certificates, with DNS validation:
   - **CloudFront:** in **us-east-1**, for `app.<domain>`, and one for `admin.<domain>` (the
     operator portal, ADR-017). They are certificates only; no customer data goes there.
   - **API load balancer:** in **eu-south-2**, for `api-origin.<domain>`, the hostname CloudFront
     uses to reach it.
2. Publish the validation CNAMEs, plus the SES records from the outputs: DKIM, MAIL FROM and
   DMARC (`mail_dns_records`, `cognito_dns`).
   **Notification email** (notifications spec, PR 4) is turned on in two steps, because a notice
   that SES refuses is not sent again later:
   - Set `mail_domain` (step 5) and apply. This creates the SES identity in eu-south-2; nothing is
     sent yet. Publish the `mail_dns_records`.
   - Request production access for SES in eu-south-2 (SES console, "Account dashboard"). Until AWS
     grants it, the account is in the sandbox and delivers only to verified addresses.
   - Wait until the first value is `true` and the second is `SUCCESS`:

     ```bash
     aws sesv2 get-email-identity --email-identity <mail domain> \
       --query '[VerifiedForSendingStatus, MailFromAttributes.MailFromDomainStatus]'
     ```

   - Write `atesta/<env>/notifications-key` (step 4): from the next apply the API and worker read
     it, and a secret without a value stops their tasks.
   - Add `"mail_enabled": true` to `TFVARS_JSON` and deploy. The worker now sends as
     `notifications@<mail domain>`. Cause one notice, such as a due item for tomorrow, and check that it
     arrives and that its unsubscribe link works.
3. Create the `security@<domain>` mailbox, or an alias that reaches the owner, and send it a
   test message. Every deploy publishes that address in `/.well-known/security.txt`
   (`docs/specs/security-txt.md`); a vulnerability report sent to a mailbox that does not exist
   is lost.
4. After the first deploy (step 6), point the hostnames:
   - `app.<domain>`: CNAME or alias to the CloudFront domain (output `platform.web.domain`);
   - `api-origin.<domain>`: alias to the load balancer (output `platform.api_load_balancer`);
   - `admin.<domain>`: CNAME or alias to the portal's CloudFront domain (output
     `platform.admin_web.domain`).

## 4. Secrets (never in git, never in shell history)

Generate three passwords and write the connection URLs: the app, the migrations and the operator
service (ADR-017). Work in a tmpfs or with `umask 077`, and delete the files afterwards:

```bash
host=$(tofu output -json platform | jq -r .database_endpoint)
for role in app migration operator; do
  case $role in app) user=atesta_app;; migration) user=atesta_owner;; operator) user=atesta_operator;; esac
  pass=$(aws secretsmanager get-random-password --exclude-punctuation --password-length 40 --query RandomPassword --output text)
  printf 'postgresql+psycopg://%s:%s@%s:5432/atesta' "$user" "$pass" "$host" > "/dev/shm/$role-url"
  aws secretsmanager put-secret-value --secret-id "atesta/atesta-dev/db/$role-url" --secret-string "file:///dev/shm/$role-url"
  rm "/dev/shm/$role-url"
done
head -c 32 /dev/urandom | base64 > /dev/shm/session-key
aws secretsmanager put-secret-value --secret-id atesta/atesta-dev/api/session-key --secret-string file:///dev/shm/session-key
head -c 32 /dev/urandom | base64 > /dev/shm/session-key  # a different key for the operator portal
aws secretsmanager put-secret-value --secret-id atesta/atesta-dev/operator/session-key --secret-string file:///dev/shm/session-key
head -c 32 /dev/urandom | base64 > /dev/shm/session-key  # a third key: seals unsubscribe links
aws secretsmanager put-secret-value --secret-id atesta/atesta-dev/notifications-key --secret-string file:///dev/shm/session-key
rm /dev/shm/session-key
```

On macOS, use a directory created with `mktemp -d` instead of `/dev/shm`, and remove it
afterwards.

**Operator portal origin header** (ADR-017, "Reaching the target group"). The portal's
distribution sends it, and the load balancer forwards to the operator service only requests that
carry it. Letters and digits only. Set it before `edge`, because OpenTofu reads it when `edge`
is set:

```bash
aws secretsmanager get-random-password --exclude-punctuation --password-length 64 \
  --query RandomPassword --output text > /dev/shm/origin-header
aws secretsmanager put-secret-value --secret-id atesta/atesta-dev/operator/origin-header --secret-string file:///dev/shm/origin-header
rm /dev/shm/origin-header
```

To rotate it, put a new value and run the deploy: the distribution and the listener rule change
in the same apply, so the portal may answer 404 for a minute.

**M365 scanner credential** (scanner-connectors spec, AWS runner; issue 453). The "Grulla
Scanner" app's client id and its certificate go in `atesta/<env>/m365/scanner` as JSON, with the
same keys as a local credential file. `M365_CERTIFICATE_CONTENT` is the passwordless PFX in
base64 on one line. Write the files in the tmpfs, never on the command line:

```bash
openssl base64 -A -in /dev/shm/scanner.pfx > /dev/shm/scanner.b64
jq -n --arg id "<scanner app client id>" --rawfile cert /dev/shm/scanner.b64 \
  '{AZURE_CLIENT_ID: $id, M365_CERTIFICATE_CONTENT: $cert}' > /dev/shm/m365-scanner
aws secretsmanager put-secret-value --secret-id atesta/atesta-dev/m365/scanner --secret-string file:///dev/shm/m365-scanner
rm /dev/shm/m365-scanner /dev/shm/scanner.b64 /dev/shm/scanner.pfx
```
**Alerts.** The first apply subscribes the budget address to `<env>-alerts`. AWS emails a
confirmation link to that address; click it once, or the scan failure-rate alarm reaches nobody.

## 5. GitHub environments

1. In the repository settings, create the environments `dev` and `prod`:
   - required reviewers: you;
   - deployment branches: `main` only.
2. In each environment, set:
   - **Variables:**
     - `AWS_APPLY_ROLE_ARN`: the `atesta-<env>-apply` role.
     - `TOFU_STATE_BUCKET`.
     - `TFVARS_JSON`: the non-secret settings, for example:

       ```json
       {
         "edge": {
           "aliases": ["app.<domain>"],
           "admin_aliases": ["admin.<domain>"],
           "web_certificate_arn": "<us-east-1 certificate ARN>",
           "admin_certificate_arn": "<us-east-1 certificate ARN for admin.<domain>>",
           "api_origin_domain": "api-origin.<domain>",
           "api_certificate_arn": "<eu-south-2 certificate ARN>",
           "content_security_policy": "filled in by the workflow",
           "admin_content_security_policy": "filled in by the workflow"
         },
         "app_environment": {
           "ATESTA_ENV": "dev",
           "ATESTA_WEB_ORIGIN": "https://app.<domain>",
           "ATESTA_WEB_BASE_URL": "https://app.<domain>",
           "ATESTA_COGNITO_REGION": "eu-south-2",
           "ATESTA_COGNITO_USER_POOL_ID": "<output>",
           "ATESTA_COGNITO_APP_CLIENT_ID": "<output>",
           "ATESTA_COGNITO_DOMAIN": "<output>"
         },
         "mail_domain": "<domain>"
       }
       ```

       Prod also adds `app_url`, `admin_url`, `cognito_mail_domain` and `cognito_from`. Both add
       `"staff_passkeys": true` only after the passkey step below.
   - **Secret:** `BUDGET_EMAIL`.
3. Update the Cognito callback and logout URLs to `https://app.<domain>` in dev too, by setting
   them in `envs/dev/main.tf`, in a PR.
4. Require the `images` check in the live main-branch ruleset. The repository copy,
   `.github/rulesets/main-branch.json`, already lists it.

## 5b. One way out or two: review it before the first prod deploy

Prod is written with one way out to the internet (#791): one NAT gateway, interface endpoints in
one zone and one egress proxy. Decide again before the first prod deploy, and again before a
contract promises availability.

| `nat_per_az` in `infra/envs/prod/main.tf` | Cost a month (section 9) | If one zone fails |
|---|---|---|
| `false` (now) | about 236 USD | If it is the zone with the way out: nobody new signs in, scans and email stop, and no container can start, until it is changed and deployed |
| `true` | about 318 USD | The other zone keeps its own way out |

What does not change: the database and its standby in two zones, the backups, the encryption and
the egress filter. To change it, set the value, through a pull request and the deploy workflow.
Changing it during a zone failure has not been rehearsed: AWS may refuse what is created in the
failed zone.

## 6. First deploy

**The public site needs its legal identity and its landing data.** A deploy to prod runs `pnpm check-legal` and
`pnpm check-landing` in `apps/web` and stops before it changes anything while either fails. A deploy to dev
runs neither, so it can carry drafts: run them by hand if you open dev to the public.

1. **Actions → deploy → Run workflow → dev**, from `main`. The workflow:
   - builds and pushes the images, and builds the web app with its CSP;
   - creates the cluster, the migration task, the network's ways out and the task egress;
   - runs the migrations and stops if their exit code is not 0;
   - applies everything else;
   - uploads the site;
   - checks that the response has a CSP and HSTS, that `/api/v1/me` answers 401 and that
     `/.well-known/security.txt` is served as UTF-8 text.

   On this first run, the migrations fail because the roles do not exist yet. That is expected:
   go to step 2.
2. **Bootstrap the database once**, with the bootstrap task. It runs `bootstrap.sql` as the RDS
   master and sets each role's password from its URL secret. The values come from the `deploy`
   output.

   ```bash
   aws ecs run-task --cluster <deploy.cluster> --launch-type FARGATE \
     --task-definition <deploy.bootstrap_family> \
     --network-configuration "awsvpcConfiguration={subnets=[<deploy.private_subnets>],securityGroups=[<deploy.app_security_group>],assignPublicIp=DISABLED}"
   ```

   Its log (`/atesta/atesta-dev/migrate`, stream prefix `bootstrap`) ends with
   `bootstrap done; LOGIN set for atesta_app, atesta_operator, atesta_owner`.
3. Run the deploy workflow again. This time the migrations and the smoke check pass. The smoke
   check also proves the portal's routing: `/api/v1/staff` answers 401 on `admin.<domain>` (the
   operator service) and 404 on `app.<domain>` (the customer API).
4. Point DNS (step 3.4), sign up at `https://app.<domain>` with MFA, and walk the pilot guide's
   first steps.

## 6b. Operator portal checks (first apply)

The operator portal's infrastructure (operator-portal spec, build step 6) is part of the same
apply. Before relying on it:

1. **The staff pool requires MFA and never SMS.** The operator service checks this at startup and
   refuses to start otherwise. If its tasks keep failing (ECS service events, log group
   `/atesta/<env>/operator`), compare with:

   ```bash
   aws cognito-idp get-user-pool-mfa-config --user-pool-id <staff_cognito.user_pool_id>
   ```

   Expect `"MfaConfiguration": "ON"`, `"SoftwareTokenMfaConfiguration": {"Enabled": true}`, no
   `SmsMfaConfiguration`, and `"WebAuthnConfiguration"` with `"UserVerification": "required"`.
   Note the `RelyingPartyId` it shows: this has not been seen yet on a real pool.
2. **The service is healthy:** the target group `<env>-operator` has one healthy target, and
   `https://admin.<domain>/` shows *Sign in*.
3. **The first admin:** `operator-staff.md`, section 1.
4. **Passkeys (once, after the first admin signs in).** The pinned provider cannot set
   `FactorConfiguration`, and with MFA required Cognito offers passkeys only when it is
   `MULTI_FACTOR_WITH_USER_VERIFICATION` (spec, "Infrastructure as built"). Set it with the
   complete MFA settings, because the call replaces them:

   ```bash
   aws cognito-idp set-user-pool-mfa-config --user-pool-id <staff pool id> \
     --mfa-configuration ON --software-token-mfa-configuration Enabled=true \
     --web-authn-configuration UserVerification=required,FactorConfiguration=MULTI_FACTOR_WITH_USER_VERIFICATION
   ```

   Read it back with `get-user-pool-mfa-config`, then add `"staff_passkeys": true` to
   `TFVARS_JSON` and deploy. If a later change to the staff pool's MFA arguments is applied, the
   provider resets the field, and passkeys stop being offered while password plus authenticator
   app still work. Repeat this step after any such change.
5. **The erasure runner:** EventBridge Scheduler shows the schedule `<env>-erasure`. Within
   6 hours the log group `/atesta/<env>/erasure` has a line
   `{"event": "erasure.run", "status": "finished"}`, and the alarm `<env>-erasure-runner` is OK.
6. **Alarms reach someone:** the alerts subscription is confirmed (step 4, "Alerts"). The alarms
   `<env>-operator`, `<env>-erasure-runner`, `<env>-api`, `<env>-api-slow`,
   `<env>-page-faults`, `<env>-database-storage` and `<env>-file-scans-dead` are in OK state. In prod, confirm the second subscription email, from
   `atesta-prod-uptime`, and check that the health check is healthy in the Route 53 console.
7. **Malware scanning:** the GuardDuty Malware Protection plan for the evidence bucket is
   `ACTIVE`:

   ```bash
   aws guardduty list-malware-protection-plans
   aws guardduty get-malware-protection-plan --malware-protection-plan-id <id> --query Status
   ```

## 7. Every later deploy

Merge to `main`, then run the deploy workflow for the environment. The reviewers you set in
step 5 approve each run.

**Once, before the first deploy that carries migration 0033 (operator portal, #445):** run the
bootstrap task of step 6.2 again. It adds the `atesta_operator` role (no LOGIN yet), which
`atesta_owner` cannot create; the other roles keep their passwords. Without it, migration 0033
stops with "role atesta_operator does not exist" and the running version stays. From #499 the
task also gives `atesta_operator` its login, so write `atesta/<env>/db/operator-url` first
(step 4); a secret without a value stops the task before it starts.

**Order for the first deploy with the operator portal:**
1. Write `atesta/<env>/db/operator-url`, `atesta/<env>/operator/session-key` and
   `atesta/<env>/operator/origin-header` (step 4).
2. Add the admin fields to `edge` in `TFVARS_JSON`, and `admin_url` in prod (step 5).
3. Run the bootstrap task (step 6.2). Its log ends with
   `LOGIN set for atesta_app, atesta_operator, atesta_owner`.
4. Run the deploy workflow, then the checks in 6b.

**Load the framework catalog after every deploy that changes `catalog/`, and after the first one**
(#799). It is the migration task with another command, so only the migration role runs it. The values
come from the `deploy` output:

```bash
aws ecs run-task --cluster <deploy.cluster> --launch-type FARGATE \
  --task-definition <deploy.migrate_family> \
  --network-configuration "awsvpcConfiguration={subnets=[<deploy.private_subnets>],securityGroups=[<deploy.app_security_group>],assignPublicIp=DISABLED}" \
  --overrides '{"containerOverrides":[{"name":"migrate","command":["python","-m","atesta_api.ops.catalog","--load"]}]}'
```

Its log has one line per framework: added, changed, retired or unchanged. It never releases a
framework, and it exits 2 and changes nothing if a released one would change. A `draft` is loaded but
no customer sees it.

**Migrations run before the services change:**
- If a migration fails, the old version keeps running.
- If new tasks fail their health checks, ECS's circuit breaker rolls the service back to the
  previous task definition.

**The database engine is PostgreSQL 18** (`infra/modules/rds`, #299). RDS applies 18.x minor
versions itself in the Sunday maintenance window. A major upgrade is a planned change of the RDS
module, CI and `compose.yaml` together. On a running instance it also needs a new `postgresN`
parameter group, `allow_major_version_upgrade`, and a manual snapshot taken first.

## 7b. DNS firewall: read the alerts, then block

The VPC answers DNS for a short list of names and reports every other name (scanner-connectors
spec, "DNS firewall"). Both environments start with `dns_firewall_action = "ALERT"`: nothing is
refused, and each name outside the list is logged.

**Read the hits.** In CloudWatch Logs Insights, log group `/<env>/dns`, last 7 days:

```
fields query_name, srcaddr
| filter firewall_rule_action = "ALERT"
| stats count(*) as queries, count_distinct(srcaddr) as sources by query_name
| sort queries desc
```

For each name:
- **A service of ours needs it:** add it to `dns_allowlist` in `infra/modules/network/dns.tf`, with
  its source in the spec's table.
- **Nobody can say what it is for:** treat it as an incident until explained. `srcaddr` is the
  task's private address; find the task in the ECS console, or in the flow logs for that time.

**Switch to BLOCK** when both hold:
1. the live golden test of the scanners (#300) has run in that environment;
2. the query above has returned nothing for one week, with scans, sign-ins and email running.

Then set `dns_firewall_action = "BLOCK"` in `infra/envs/<env>/main.tf`, dev first, through a pull
request and the deploy workflow. To go back, set `ALERT` and deploy again.

## 7c. Put dev to sleep, and wake it

Dev is billed by the hour, used or not. While nobody uses it, add `"awake": false` to the dev
environment's `TFVARS_JSON` and run the deploy workflow. That stops every container and removes the
NAT gateway and the interface endpoints. The database, its backups, the evidence, the keys and the
load balancer stay. Asleep, the workflow skips the migrations and the smoke check; the deploy that
wakes dev runs both. The erasure schedule stops too, so never leave dev asleep with an approved
erasure waiting. Do not leave it asleep over 14 days with files just uploaded: their malware scan
results wait in a queue that long, and a file whose result is lost can never be opened. To wake it,
remove `awake` and deploy again.

That deploy waits for the containers and starts the alarms again from OK, so what is still wrong
sends its email. Expect one from `atesta-dev-erasure-runner`: it had not run for a day. It ends when
the erasure task runs, within 6 hours; if it does not, follow section 8b.

The NAT gateway gets a new public address each time. If a provider was told dev's address, tell it
again. Prod has no such setting, and the workflow refuses it there.

## 8. Rollback

| What broke | Do |
|---|---|
| New tasks unhealthy | Nothing: the circuit breaker rolls back. Check the service events in the ECS console |
| A bad release that is healthy | Revert the commit on `main`, then run the deploy |
| A bad migration | Migrations go forward only. Write a new migration that undoes it, review it, then deploy. For data loss, follow [restore](restore.md): RDS keeps 14 days in dev and 35 in prod |
| The web app only | Revert and deploy. The site bucket keeps replaced files for 90 days, so an older object can also be restored by hand |

**The registry keeps the last 10 images of each kind, counted by push.** The workflow pushes before it
migrates, so a deploy that fails also uses one. After several failed deploys in a row, find the cause
before trying again: once the image in use is deleted, its tasks cannot start again.

## 8b. When an alarm arrives

Each one is an email to the alerts address with the alarm's name.

| Alarm | What it means | First steps |
|---|---|---|
| `<env>-api` | Customers cannot use Grulla, or it fails for some of them | ECS service events of `<env>-api`, then its log group. After a deploy, section 8. Publish it (`service-status.md`) |
| `<env>-database-storage` | Under 2 GB free. A full disk stops the database | RDS console: is storage autoscaling at its maximum? Raise `max_allocated_storage_gb` in a pull request; find what grew before raising it twice |
| `<env>-file-scans-dead` | A malware scan result failed ten times, so its file cannot be opened | Read the message in `<env>-file-scans-dead` and the worker's log for that time. Fix the cause, then redrive the queue from the SQS console |
| `<env>-operator` | The team's portal fails. Customers do not notice | ECS service events of `<env>-operator` |
| `<env>-erasure-runner` | An erasure failed or did not run in a day | `offboarding.md` |
| `<env>-scan-failure-rate` | Over 5% of scans failed in a day | The worker's log: `scan.finished` lines with `failed` |
| `<env>-page-faults` | A page of the console broke in a customer's browser | The API's log: `page.fault` lines say which page and which kind of error, never who. Open that page with synthetic data |
| `<env>-api-slow` | 95% of answers took over 1.5 s for 15 minutes (NFR-07) | Dashboard `<env>-service` in CloudWatch: is it the database's CPU, its connections, or more requests? |
| `atesta-prod-uptime` | The service does not answer from outside. It writes again when it does | Open the site yourself. If `atesta-prod-api` also arrived, start there; if not, look at DNS, the certificate and CloudFront. Publish it (`service-status.md`) |

**The check from outside** runs in prod only, from Route 53 checkers in several regions, every 30
seconds, against `/api/v1/status`. Its emails come from a second topic, in us-east-1: confirm that
subscription too. It still depends on AWS: a failure of AWS itself may silence it.

## 9. Cost estimate (monthly, USD, on-demand)

**Prices:** AWS Price List bulk files for eu-south-2 (CloudFront: global file), publication
`20261111234623`, read on 2026-11-23. The Fargate, NAT, endpoint, IPv4, load balancer, RDS
instance, logs, KMS, secret and registry prices were read again on 2026-12-25 and had not changed. The hours assume 730 a month. Usage is a small pilot: a
handful of organizations, one scan a day each. Taxes are not included.

| Item | Unit price | Dev | Prod |
|---|---|---|---|
| Fargate API, 0.25 vCPU and 0.5 GB per task | $0.046552 per vCPU-hour, $0.005112 per GB-hour | 1 task: 10.36 | 2 tasks: 20.72 |
| Fargate worker, 0.25 vCPU and 1 GB (issue 781) | same | 12.23 | 12.23 |
| Fargate scans, 2 vCPU and 4 GB ($0.1136 per hour) | same | 75 h: 8.52 | 150 h: 17.03 |
| Fargate egress proxy, 0.25 vCPU and 0.5 GB per task (issue 454) | same | 1 task: 10.36 | 1 task: 10.36 |
| Fargate operator service, 0.25 vCPU and 0.5 GB (ADR-017) | same | 1 task: 10.36 | 1 task: 10.36 |
| Fargate erasure runner, 0.25 vCPU and 0.5 GB, about 1 minute every 6 hours | same | 0.03 | 0.03 |
| Interface endpoints: ecr.api, ecr.dkr, logs, secretsmanager (issue 454) | $0.011 per endpoint-zone hour, plus $0.01 per GB (VPC file, read 2026-11-24) | 1 zone: 32.12 | 1 zone: 32.12 |
| Cloud Map name for the proxy | $0.10 per registered task (Cloud Map file, publication `20261106193843`); $0.50 per hosted zone (Route 53 file, publication `20261118191548`) | 0.60 | 0.60 |
| DNS firewall and its 9 listed domains (issue 458) | $0.60 per million queries inspected, $0.0005 per domain (Route 53 file, publication 2026-11-18); its query log is in the CloudWatch Logs row | up to 1 M: 0.60 | up to 1 M: 0.60 |
| RDS PostgreSQL db.t4g.micro | $0.018 per hour Single-AZ, $0.035 Multi-AZ | 13.14 | 25.55 |
| RDS gp3 storage, 20 GB | $0.127 per GB-month, $0.254 Multi-AZ | 2.54 | 5.08 |
| RDS backups beyond the database size | $0.095 per GB-month | 0 | about 10 GB: 0.95 |
| NAT gateway | $0.048 per hour plus $0.048 per GB | 1 gateway, 20 GB: 36.00 | 1 gateway, 50 GB: 37.44 |
| Public IPv4 addresses (NAT, load balancer) | $0.005 per hour each | 3: 10.95 | 3: 10.95 |
| Application Load Balancer | $0.0252 per hour plus $0.008 per LCU-hour | about 0.5 LCU: 21.32 | about 1 LCU: 24.24 |
| KMS keys | $1 per key-month (more after rotations) | 5: 5.00 | 5: 5.00 |
| Secrets Manager | $0.40 per secret-month | 8: 3.20 | 13 (with connectors): 5.20 |
| Alerts: scan failure rate, erasure runner, operator (4 custom metrics, 3 alarms on 6 metrics) | $0.30 per metric-month, $0.10 per alarm metric-month (CloudWatch file, publication `20261124145303`) | 1.80 | 1.80 |
| Alarms: customer API, database storage, dead letters (#773), slow answers (#784); 4 alarms on 5 AWS metrics | $0.10 per alarm metric-month (same file) | 0.50 | 0.50 |
| Alarm: a page that broke (#772); 1 custom metric, 1 alarm | same | 0.40 | 0.40 |
| Check from outside (#784): one Route 53 health check with HTTPS, one alarm, a few emails; the dashboard | HTTPS is an optional feature: $1 a month on an AWS endpoint, $2 on another; the check itself is free up to 50 on AWS endpoints, else $0.75 (Route 53 pricing page, read 2026-12-25). Whether AWS counts a CloudFront host as its endpoint is a candidate, so this is the higher figure. The dashboard is a candidate for CloudWatch's free tier | 0 | up to 2.85 |
| CloudWatch Logs, custom and vended (flow logs, DNS queries, Postgres) | $0.57 per GB ingested, $0.03 per GB-month stored; flow logs $0.285 per GB ingested (infrequent access class, #781) | about 5 GB, half of it flow logs: 2.60 | about 20 GB, half of it flow logs: 9.15 |
| Container Insights metrics | $0.07 per metric-month | about 3.50 | about 4.00 |
| S3, ECR, SES | $0.023 and $0.10 per GB-month; SES per message | about 2.00 | about 3.00 |
| CloudFront | always-free tier: 1 TB and 10 M requests a month | 0 | 0 |
| Malware scanning of the evidence bucket (below) | free tier: 1,000 objects and 1 GB a month | 0 | 0 |
| **Total** | | **about 187** | **about 236** |

**Against the budget alerts.**
- **Dev** alerts at 150, 250 and 400. Its estimate (about 187) passes the first one while it is awake all month.
- **Prod** alerts at 250, 350 and 450 (owner decision, #286). Its estimate (about 236) is under the first one.
  With two ways out (5b, about 318) or db.t4g.small Multi-AZ (about 262) it passes the first.
- **The operator portal** (#499 to #502) adds about 13 a month to each: its service, three
  secrets, the runner and the alarms. Its distribution shares CloudFront's free tier.
- **What raised them:** the scan egress filter (issue 454) adds about 43 a month to each,
  mostly interface endpoints. Moving the thresholds is the owner's decision.

**What moves the total most:**
- **The NAT gateway** is about a sixth to a fifth of it. It stays: Cognito, Microsoft Graph and
  Google APIs need the internet, and the API and the egress proxy reach them through NAT. One or two is
  the choice of 5b.
- **Interface endpoints** (issue 454) are what lets a scan task run with no route to the
  internet: Fargate pulls the image and ships logs through the task's own interface. Four
  endpoints are the minimum; KMS and STS need none, because S3, Secrets Manager and the
  credentials endpoint call them.
- **The database class.** micro is the code's default; measure before production.
- **Flow log volume.** It is billed at $0.285 per GB, in the infrequent access class. Keep ALL
  traffic whatever it grows to.
- **Hours nobody uses.** Before the services exist there is no NAT gateway and no interface
  endpoint, so the base layer alone is about 25 in dev. Asleep (7c), dev is about 55 a month.

**Malware scanning** (evidence-malware-scanning spec). Prices from the eu-south-2 Price List
files for GuardDuty (publication 2026-10-30), S3 (2026-11-21), SQS (2026-11-11) and EventBridge
(2026-11-18), read on 2026-11-24:
- **GuardDuty Malware Protection for S3:** each account and Region gets 1,000 objects and 1 GB
  scanned free a month. Beyond that, $0.000242 per object and $0.1005 per GB. Example: 10,000
  objects and 10 GB in a month cost 9,000 × 0.000242 + 9 × 0.1005 = $3.08.
- **What is scanned:** every new object version in the bucket. Uploaded evidence is at most
  25 MB a file; scan outputs are scanned too, a few files per scan (spec D2).
- **Tags:** GuardDuty's result tag is billed at $0.0065 per 10,000 tags a month, and every
  locked object keeps its tag.
- **S3 calls:** the scan role's GET and tagging requests are billed at $0.004 per 10,000 GET
  and $0.0053 per 1,000 PUT.
- **SQS and the KMS key:** one poll a minute is about 43,000 requests a month, inside the free
  million. The queues key is the fifth KMS key above.
- **EventBridge:** S3 events ingested for the managed rule are billed under EventBridge pricing
  (GuardDuty, "Pricing and usage cost for Malware Protection for S3"). The price list shows
  $1.00 per million custom events. Which usage type applies to these events is not confirmed,
  so read it as a candidate. At pilot volume it rounds to 0.
- **Open work, not built:** an alarm on the malware plan's status events. Until it exists, check the
  plan's status in the GuardDuty console after each deploy.

**Not included:**
- Cognito Essentials, for both pools (free up to its monthly active user allowance; check the
  Cognito pricing page);
- EventBridge Scheduler: about 120 invocations a month (candidate: not in the price files read
  above; check the Scheduler pricing page);
- data transfer to the internet beyond CloudFront's free tier;
- AWS Support plans;
- Route 53, if the domain's DNS is hosted there.

## 10. Scans for a new customer (owner only)

Each customer's scan roles come from OpenTofu, applied by you (owner, 2026-11-24). No Grulla
process can create IAM roles.

1. Find the organization's id (a lowercase UUID) and its connectors: `m365`, `google_workspace`
   and `application`. The last one is every product the customer connects with a key.
2. Add it to `scan_organizations` in the environment's untracked tfvars:

   ```hcl
   scan_organizations = {
     "00000000-0000-4000-8000-000000000000" = ["m365", "google_workspace", "application"]
   }
   ```

3. Plan and apply. The plan must add only roles named
   `atesta-scan/<env>/{scan-m365,verify-gws,scan-gws,scan-connector}-<org id>` and their inline policies.
4. For Google Workspace, `scanner/runbooks/google_sa.sh` writes the two credential files
   (`docs/runbooks/google-workspace.md`). Store each one as a secret under the secrets key, from
   the file, and delete the files:

   ```bash
   aws secretsmanager create-secret --name "atesta/atesta-dev/google/<org id>" \
     --kms-key-id alias/atesta-dev-secrets --secret-string "file://<store>/google-<org id>.json"
   aws secretsmanager create-secret --name "atesta/atesta-dev/google-verifier/<org id>" \
     --kms-key-id alias/atesta-dev-secrets --secret-string "file://<store>/google-verifier-<org id>.json"
   ```

   Then run `atesta-register-google` with `--credential-ref aws-sm:<first ARN>` and
   `--verifier-credential-ref aws-sm:<second ARN>`. The database accepts only this
   organization's own secret names.
5. Removing a customer is the reverse: delete the entry and apply. The roles go, and the stored
   scans stay under the evidence lock.
