# Spec: hosting in the EU, outside AWS

- Issues: #828 (hosting), #831 (staging and the second copy), #885 (the public site). Decision: ADR-022. Replaces
  `hosted-environment.md` for production; that spec still describes the AWS code.
- Status: built, and rehearsed on Debian 13 test machines on 2026-12-25. Nothing is applied, and
  nothing has run at OVHcloud.

## What depends on AWS today, and what replaces it

Read in the code on 2026-12-25.

| Today | Where | Replacement | State |
|---|---|---|---|
| ECS on Fargate | `infra/modules/ecs` | Containers on two servers | `infra/ovh/files`: built and rehearsed |
| RDS | `infra/modules/rds` | PostgreSQL 18 on an encrypted volume, copies in another region | `infra/ovh/files/app`, pgBackRest: built, a restore rehearsed |
| S3 with Object Lock and KMS | `evidence/store.py`, `scanning/aws.py` | S3-compatible storage with Object Lock and encryption at rest | Buckets and users written; `platform/object_storage.py` takes the endpoint and its keys from `ATESTA_S3_*`, apart from the keys for AWS |
| GuardDuty, EventBridge and SQS | `evidence/malware.py`, `file_scans.py` | ClamAV on `jobs` (`atesta_worker/antivirus.py`, `infra/ovh/files/jobs/clamd.conf`) | Built, tested with the real clamd; ADR-006 amendment 2 |
| `RunTask` with a role per organization | `scanning/aws.py` | Scan launcher on `jobs` (`infra/scan-launcher`) | Built, tested with a stand-in `docker` |
| Secrets Manager | `scanner/atesta_scanner/aws.py`, `connections/models.py` | Files readable by the launcher only | Built for Microsoft 365 and Google: `file:<name>` references, migration 0076. The keys of other applications are sealed by the API for the launcher and kept in a bucket (#832; connector-definitions spec, "The credential"): `sealed:` references, migration 0083. Without `connectors.env` the console does not offer them |
| CloudFront and the load balancer | `infra/modules/web` | Caddy, with the same headers and paths (`infra/ovh/web`) | Built, tested with the real server |
| Egress proxy | `infra/egress` | The same Envoy image, with the hosts of Microsoft 365 and Google Workspace only (`consented.yaml`). A connector's scan has one of its own, with that application's hosts only (`connectors/<key>.yaml`) | Built |
| CloudWatch | `infra/modules/ecs` | `infra/ovh/files/both/watch.py` on each server, and alarms on silence (`infra/ovh/identity`) | Built; sending never tried |
| Cognito, SES | `identity/cognito.py`, `notifications/mail.py` | Stay, in an EU region (`infra/ovh/identity`) | Written; one key per process, for its calls and from its server only |

## Acceptance criteria

**Infrastructure (`infra/ovh`)**
- [x] Only regions in France, Germany and Poland; backups in another region than the servers.
- [x] SSH only from named ranges, /24 or smaller. `jobs` accepts nothing else.
- [x] The database volume is encrypted. Buckets are versioned, encrypted and locked.
- [x] One storage user per process. Only `erasure` may lift the evidence lock; `api` may not list.
- [x] The state and the plan are encrypted, and a run without the passphrase fails.
- [ ] Proved on a real project: each user's policy, tried call by call; the locked delete refused;
  security groups on the private network; conditional writes and checksums from our client. The
  provider's list of actions has none for one version of an object, so reading the scanned version
  (`api`) and deleting every version (`erasure`) are the first two calls to try.

**The files' copy**
- [x] Every version of an evidence file is copied to another region by the provider, with its lock. The
  provider never repeats a final delete there, so an erasure deletes from both places, and it does not
  start when the copy is not configured.
- [x] A request stays open while a run still finds a file in either place, so one that was on its way to
  the copy is erased by a later run.
- [x] Every 6 hours the versions older than a day are counted in both. One that is missing, or a check
  that does not answer, raises an alert. It never names a file.
- [ ] Proved on a real project: a file arrives, keeps its version's id, and is erased from both.

**Environments**
- [x] Development runs on one machine (`CONTRIBUTING.md`); staging and production are
  the same OpenTofu folders with `environment` set. Only staging may be without servers, and only
  production has alarms, a budget and buckets that refuse to be destroyed.
- [x] `infra/ovh/staging.py` makes staging, puts a version in service and deletes it. It refuses a state
  that is not staging's, and no secret appears in a command or on the screen.
- [ ] Proved on a real project: `up`, a version accepted, `down`, and nothing left that costs by the hour.

**Scans**
- [x] The launcher accepts an organization, a scan, an attempt and a mode, each checked, and nothing
  else. It builds the command itself, with the limits of the local runner (`scanning/local.py`).
- [x] The credential goes in on stdin. The worker cannot read it.
- [x] Outputs go to the evidence bucket, the manifest last. A link among them is refused.
- [x] Egress only through the proxy, proved with the real scan container on a network made by these files:
  no direct way out, nor to the database, the server or its metadata address; the proxy refuses a host
  that is not on its list and lets Microsoft Graph through.
- [x] A Google connection names its own organization's two files, and the database refuses any other.

**The keys of connected applications (#832)**
- [x] The API writes and deletes a key and cannot read it. The worker carries it sealed. Only the launcher
  opens it, for the organization, connection and application it was sealed for, with a private key that
  is made on `jobs` and never leaves it.
- [x] Replacing, disconnecting and erasing leave no copy: the bucket has no versions and no lock.
- [x] A connector's scan has a network and a proxy of its own, which knows that application's hosts and no
  other. Both go when the scan ends, also after a timeout or a restart of the launcher. The proxy uses
  15 MB, and starting and removing both takes about a second and a half.
- [x] Off until `connectors.env` is on both servers.
- [x] Run on 2026-12-25 with real containers: the scanner, given a made-up key, was refused by the vendor
  itself; from the same place, the hosts of other applications answered 403 and nothing else was in reach.
- [ ] Proved on a real project: the four storage users' policies on that bucket, tried call by call.

**Files that customers upload**
- [x] With `ATESTA_EVIDENCE_SCANNER=clamd`, an upload queues one job, ids only, in its own transaction.
- [x] The worker reads the newest version, checks it is the recorded file (size and SHA-256), sends it
  to clamd over a Unix socket and records the result with the version read. Everything after that is
  `evidence-malware-scanning.md`: the first result stands, and only a clean file opens.
- [x] Never clean: bytes that are not the recorded ones or are missing (`failed`), and what a password
  or a limit hid from the scan, or a zip part whose size is only in its ZIP64 field, which clamd skips
  without saying so (`unsupported`).
- [x] An outage, an unexpected answer or signatures more than 7 days old record nothing. The file stays
  pending and the job is tried again, a minute later each time, until it works.
- [x] Run end to end on 2026-12-25: the real console, API, worker and clamd 1.5.5 against an S3 stand-in
  with versions. Clean, malware, 24 MiB, password, clamd stopped and started again.
- [x] With Debian 13's clamd 1.4.6 and the public signatures of 2026-12-24: the EICAR file is caught, it
  uses 1.0 GB of memory, and 25 MiB of noise takes 1.3 s (on the test machine, not OVHcloud's).

**Database**
- [x] A copy is restored to a point in time on a new server, encrypted with our own key before it left
  the old one. The time is in the runbook; it says nothing about a full-size database.
- [ ] The restored database passes the restore check of the launch checklist, once it is in `main`.
- [x] A copy older than 26 hours, or changes that do not reach the copies, raise an alert.
- [x] Each role enters from its own place only, over TLS, checked with `verify-full`.

**Servers**
- [x] Containers have no write access to their own image, no capabilities and no Docker socket; images are
  pinned by digest. A version that does not answer goes back by itself.

**The public site (#885)**
- [x] It has a name of its own, `ATESTA_SITE_HOST`, with the console's files, headers and limits. `www.` goes to it.
- [x] No session begins there: the console, sign-in and every page that opens with a private link go to the console's name, with
  their path and query. A test compares that list with the pages of `apps/web`, so a new one is not forgotten.
- [x] A public page links to the console with a plain `<a>`: Next.js would fetch it ahead, and the policy refuses another host.
- [x] Of the API it reaches two public answers only, those its pages read: the state of the service and the keys that check a copy.
- [x] A version whose public site does not answer goes back by itself.
- [x] The site's HTTPS rule (HSTS) covers its own name only, since on a bare domain others may serve names under it.
- [x] The alerts for errors and slowness count what a service answered, not what Caddy refuses by itself.
- The console's name still shows the public pages too, because signing out ends there. Their canonical link is the site's.

**Watching**
- [x] An alert for: 5 or more server errors in 5 minutes; the 95th percentile above 1.5 s for 15
  minutes; less than 2 GB free for the database; a failed malware scan; `erasure.run` failed, or not
  finished in 24 hours; and the site not answering from outside the provider.
- [x] A server that is off speaks too: each one leaves a mark every 5 minutes, and an alarm in AWS speaks
  when three are missing. A check that cannot answer is itself a problem.
- [ ] Proved on a real account: a message and a mark arrive, and a key is refused from another address.

## The state

- **Where:** a private bucket of its own, versioned, created by hand before the first run, with its
  own user. Locking uses the bucket's conditional writes.
- **What it protects:** the storage users' secret keys are in the state. OpenTofu encrypts it with
  AES-GCM, with a key derived from a passphrase (PBKDF2).
- **Who keeps the passphrase:** the owner, in a password manager and in one copy outside it. It
  reaches a run as `TF_VAR_state_passphrase`, never in a file.
- **If it is lost:** the state cannot be read by anyone. The servers and the data go on working. The
  way back is a new state with `tofu import` of each resource, and new storage keys.
- **To change it:** a second key provider with the new passphrase and the old one as `fallback`, one
  apply, then the old one is removed.

Checked on 2026-12-25 with OpenTofu 1.13.9 and this same block on a local state: a marker value does
not appear in the file, and another passphrase is refused.

## Sizes, and when to grow

`app` starts with 2 virtual CPUs and 7 GB, `jobs` with 4 shared ones and 8 GB, from the load measured on 2026-12-25: the
API is limited by CPU, and clamd needs 1 GB. No load balancer: one web server and one database would
still be one point of failure behind it. A lost `app` means an interruption while section 9 of the
runbook runs.

Take the next size of a server (`flavor`) when its CPU stays above 70% for an hour on several days or
its memory is short. A second web server, a balancer and a replica of the database come together, when a
contract asks for more availability than one server gives.

## Out of scope

A second server of each kind, moving sign-in out of Cognito, and any purchase or apply.
