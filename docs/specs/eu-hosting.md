# Spec: hosting in the EU, outside AWS

- Issue: to open when this gets its turn. Decision: ADR-022. Replaces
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
| Secrets Manager | `scanner/atesta_scanner/aws.py`, `connections/models.py` | Files readable by the launcher only | Built: `file:<name>` references, migration 0072 |
| CloudFront and the load balancer | `infra/modules/web` | Caddy, with the same headers and paths (`infra/ovh/web`) | Built, tested with the real server |
| Egress proxy | `infra/egress` | The same Envoy image | Unchanged |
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

**Scans**
- [x] The launcher accepts an organization, a scan, an attempt and a mode, each checked, and nothing
  else. It builds the command itself, with the limits of the local runner (`scanning/local.py`).
- [x] The credential goes in on stdin. The worker cannot read it.
- [x] Outputs go to the evidence bucket, the manifest last. A link among them is refused.
- [x] Egress only through the proxy, proved with the real scan container on a network made by these files:
  no direct way out, nor to the database, the server or its metadata address; the proxy refuses a host
  that is not on its list and lets Microsoft Graph through.
- [x] A Google connection names its own organization's two files, and the database refuses any other.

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

## Out of scope

A second server of each kind, moving sign-in out of Cognito, and any purchase or apply.
