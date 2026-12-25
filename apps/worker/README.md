# apps/worker

Background jobs on Procrastinate 3.12.0 (Postgres-backed queue, ADR-003): scan scheduling, OCSF
ingest, score snapshots, malware results, email, webhooks, and Slack and Teams messages.

- Jobs call module `api.py` functions only (import-linter contract, rule 8).
- Job arguments are ids only (`<name>_id: str`); the worker refuses to start otherwise, because
  the queue tables carry no RLS (ADR-012 amendment 2).
- A job that touches tenant data opens `context.org_session(organization_id)`: one transaction,
  org context entered with reason `job`.

Run locally against the migrated database, as `atesta_app`:

```bash
ATESTA_DATABASE_URL=postgresql+psycopg://atesta_app:...@localhost:5432/atesta \
ATESTA_DB_SSLMODE=disable uv run atesta-worker
```

Two lanes in one process (issue 779): `run_scan` in its own, `ATESTA_SCANS_AT_ONCE` at a time (1 to
20, 1 by default), and every other job one at a time in the other, so a waiting scan holds back
nothing. A lane that ends by itself, as when the database fails, starts again after 5 seconds while
the other goes on. On SIGTERM the process finishes the jobs it is running.

## Jobs

| Job | Queue | Retry | Effect |
|---|---|---|---|
| `retry_stalled_jobs` | maintenance | n/a (every 5 min) | Retries jobs whose worker stopped sending heartbeats |
| `forget_finished_jobs` | maintenance | n/a (every night) | Deletes jobs that succeeded over 7 days ago, and failed, cancelled or aborted ones over 90 days ago. Never one that waits or runs |
| `schedule_scan` | scans | 3, transient database errors only | The daily scan of an active connection; queues itself again for the next day |
| `run_scan` | scan-runs | 3, after 5, 10 and 15 minutes | One attempt of a scan in its own container |
| `ingest_scan` | scans | 3, transient database errors only | Checks and stores the results of a collected scan |
| `rescore_reviews` | scans | 3, transient database errors only | Corrects the latest snapshots after a human review |
| `snapshot_scores` | scans | 3, transient database errors only | One score snapshot per scoreable framework, at REPEATABLE READ; deferred by ingest in its own transaction |
| `poll_file_scans` | files | n/a (every minute) | Drains GuardDuty's malware scan results from `ATESTA_FILE_SCAN_QUEUE_URL` and records each in its organization's context; on malware, queues `notify_event` for owners and admins. Unset: does nothing (evidence-malware-scanning spec) |
| `scan_file` | files | On any fault, until the file is scanned | Where our own antivirus runs (eu-hosting spec): scans one uploaded file and records the result; the file stays closed meanwhile |
| `notify_event`, `notify_clock`, `notify_assigned` | notifications | 3, transient database errors only | Notices about an event, an incident deadline or a new assignment |
| `email_invitation` | notifications | 6, about an hour, while mail or the database is down | Emails one invitation |
| `email_closure` | notifications | 6, about an hour, while mail or the database is down | Tells the owners that a closure started or was cancelled |
| `email_support_team` | notifications | 6, about an hour, while mail or the database is down | Tells the Grulla team that a customer waits for an answer, without the text |
| `email_training` | notifications | 6, about an hour, while mail or the database is down | A training's first emails and its reminders, 50 in a job: each is sent and marked in its own transaction, so a retry writes only to those still missing (employee-training spec) |
| `notify_daily`, `retry_daily_mail` | notifications | 3, transient database errors only | At 08:00 in Madrid, what the service owes (a closure, the end of a trial), the due digest, new amendments to the law, on Monday the weekly summary and at the start of a month the monthly report; later the same day, whatever mail refused. The daily job also deletes key usage older than 90 days and the accounts last seen 24 months ago |
| `deliver_webhook` | webhooks | Each failed attempt queues the next | One webhook notice |
| `deliver_chat` | notifications | Each failed attempt queues the next | One Slack or Teams message |
| `send_service_notices` | notifications | n/a (every minute) | Sends the service notice outbox (ADR-012 amendment 12): each pending notice in its organization's context, once per person, then marks it sent. An unsent notice stays for the next run |

## One synthetic scan, end to end (dev only)

`atesta-dev-scan` loads the synthetic catalog (`apps/api/tests/fixtures/catalog/`) as
`atesta_owner`, replays the synthetic M365 OCSF fixture in a fixed dev org, ingests it against
`scanner/expected/` and scores it with drafts included. No Docker, network or credentials. It
fails unless every synthetic framework gets a snapshot; a rerun changes nothing.

```bash
ATESTA_ENV=dev ATESTA_DB_SSLMODE=disable \
ATESTA_MIGRATION_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/postgres \
ATESTA_DATABASE_URL=postgresql+psycopg://atesta_app:local-only@localhost:5432/postgres \
uv run atesta-dev-scan
```

Outputs go to `.atesta-dev/scans/` (git-ignored) unless `ATESTA_DEV_SCAN_DIR` is set.
