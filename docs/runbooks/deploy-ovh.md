# Runbook: production on OVHcloud

Nothing here has been run at OVHcloud. Sections 5 to 9 were rehearsed on
2026-12-25 on Debian 13 test machines, with a stand-in for the object storage; sections 1 to 4 were
validated and planned with invented providers. Nobody creates, buys or applies anything here without
the owner's instruction for that case.

No secret goes into a chat, an issue, a pull request or this repository.

## 1. Owner: accounts

1. Create the OVHcloud account in the company's name, with two-factor sign-in, and sign the data
   processing agreement.
2. Create a Public Cloud project. Note its project id.
3. Ask OVHcloud support in writing whether Object Storage and Block Storage in the chosen regions are
   inside the scope of ENS certificate B0282. Keep the answer: auditors will ask.
4. Check that the server type and the encrypted volume type exist in the chosen region.
5. Create an API token for OpenTofu, limited to this project, and an OpenStack user.

## 2. The state passphrase

Generate it and store it before the first run, in a password manager and in one copy outside it.
Without it nobody can read the state (`docs/specs/eu-hosting.md`, "The state").

```bash
head -c 40 /dev/urandom | base64
```

## 3. First apply

Create the state bucket by hand, private and versioned, with its own user. Then:

```bash
cd infra/ovh
export OVH_CONSUMER_KEY=   # OpenTofu's token, in three parts
export OVH_APPLICATION_SECRET=
export OVH_APPLICATION_KEY=
export OS_TENANT_ID= OS_USERNAME= OS_PASSWORD= OS_USER_DOMAIN_NAME=Default
export AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY=                        # the state bucket's user
export TF_VAR_state_passphrase=
tofu init -backend-config="bucket=<state bucket>" -backend-config="region=gra" \
  -backend-config='endpoints={s3="https://s3.gra.io.cloud.ovh.net"}'
tofu plan -out=first.plan
tofu apply first.plan
```

Read the plan before applying: it must only add. Servers, volumes and buckets refuse to be
destroyed.

## 4. Sign-in, email and alarms (AWS)

They stay in the AWS account (ADR-022). It has its own state, in a bucket of that account:

```bash
cd infra/ovh/identity
export TF_VAR_state_passphrase=
tofu init -backend-config="bucket=<state bucket in AWS>"
tofu plan -out=identity.plan    # app_host, admin_host, mail_domain, addresses... in an untracked .tfvars
tofu apply identity.plan
```

- `server_addresses` is the `addresses` output of `infra/ovh`: each key works from those addresses only.
- Publish the `dns_records` output, and point both hosts at `app`. Caddy gets the certificates once the
  names resolve. Publish no `AAAA` record and put no proxy in front: the limits count IPv4 addresses
  as Caddy sees them. Either one needs the limits changed first.
- Two emails arrive asking to confirm the alarms' address. Until both are confirmed nobody is told.
- Ask AWS to take SES out of its sandbox in both regions, eu-west-3 and eu-south-2.

## 5. Images

Six images, in a private registry inside the EU or in GitHub's. From a clean checkout of `main`:

```bash
pnpm --dir apps/web build && pnpm --dir apps/operator-web build
docker build -f apps/Dockerfile.web -t <registry>/web:<commit> .
for target in api worker operator; do docker build -f apps/Dockerfile --target $target -t <registry>/$target:<commit> .; done
docker build -f scanner/Dockerfile -t <registry>/scan:<commit> .
docker build -f infra/egress/Dockerfile -t <registry>/egress:<commit> .
```

Push them, and write one file per server with the digests that `docker push` prints:

| Server | File |
|---|---|
| `app` | `ATESTA_WEB_HOST`, `ATESTA_ADMIN_HOST`, `ATESTA_WEB_IMAGE`, `ATESTA_API_IMAGE`, `ATESTA_OPERATOR_IMAGE` |
| `jobs` | `ATESTA_WORKER_IMAGE`, `ATESTA_EGRESS_IMAGE`, `ATESTA_SCAN_IMAGE` |

`deploy.sh` refuses an image without its digest. Each server signs in to the registry once, as root,
with a key that can only read.

## 6. Prepare a server

Copy `infra/ovh/files` to the server, with `infra/scan-launcher/launcher.py` and
`apps/api/migrations/bootstrap.sql` next to `setup.sh`. Then, as root:

```bash
lsblk                                      # find the empty volume
DATABASE_DEVICE=/dev/sdb ./setup.sh app    # on app
./setup.sh jobs                            # on jobs
```

It can be run again at any time. It says what is still missing: the copies until their file exists, and
the watch until its own does. Copy `/etc/atesta/database-app.env` and `/etc/atesta/db-ca.pem` from `app`
to `jobs`, over SSH, without leaving them anywhere in between.

### The files with settings and secrets

All in `/etc/atesta`, owned by root, mode 600. `setup.sh` writes the ones marked with its name.

| File | Server | What it holds |
|---|---|---|
| `shared.env` | both | `ATESTA_ENV=prod`; the `ATESTA_COGNITO_*` settings of section 4; `ATESTA_WEB_ORIGIN` and `ATESTA_WEB_BASE_URL`; `ATESTA_EVIDENCE_STORE=s3`, `ATESTA_EVIDENCE_SCANNER=clamd`; `ATESTA_EVIDENCE_BUCKET` and `ATESTA_SCAN_BUCKET`, the same bucket; `ATESTA_S3_ENDPOINT` and `ATESTA_S3_REGION`; `ATESTA_MAIL_FROM`, `ATESTA_SES_CONFIGURATION_SET`, `AWS_DEFAULT_REGION=eu-south-2`; `ATESTA_NOTIFICATIONS_KEY` |
| `api.env` | `app` | `ATESTA_SESSION_KEY`; the `api` storage key as `ATESTA_S3_ACCESS_KEY_ID` and `ATESTA_S3_SECRET_ACCESS_KEY`; the Microsoft sign-in app |
| `erasure.env` | `app` | The `erasure` storage key; the `erasure` AWS key as `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` |
| `operator.env` | `app` | `ATESTA_ENV=prod`; `ATESTA_OPERATOR_SESSION_KEY`; `ATESTA_OPERATOR_WEB_ORIGIN`; the `ATESTA_STAFF_COGNITO_*` settings; the customers' `ATESTA_COGNITO_USER_POOL_ID` and `ATESTA_COGNITO_APP_CLIENT_ID`, so that it refuses to start on their pool; `AWS_DEFAULT_REGION` and the `operator` AWS key |
| `worker.env` | `jobs` | The `worker` storage key; the `worker` AWS key |
| `watch.env` | both | `ATESTA_ALERT_TOPIC`, `AWS_DEFAULT_REGION` and the `watch` AWS key |
| `database-*.env`, `db-ca.pem` | `app` | Written by `setup.sh` |
| `images.env`, `launcher.env` | | Written by `deploy.sh` |
| `scan-credentials/m365-scanner.json` | `jobs` | The Microsoft 365 scanner's certificate, as in `docs/runbooks/deploy.md` |

A key of our own is `head -c 32 /dev/urandom | base64`. The keys come from `tofu output -json s3_keys`
in `infra/ovh` and `tofu output -json keys` in `infra/ovh/identity`.

### The copies of the database

`/etc/pgbackrest/conf.d/secret.conf`, owner `postgres`, mode 600:

```ini
[global]
repo1-s3-endpoint=s3.<region>.io.cloud.ovh.net
repo1-s3-bucket=<backups bucket>
repo1-s3-region=<region>
repo1-s3-key=<the backup storage key>
repo1-s3-key-secret=
repo1-cipher-pass=<head -c 40 /dev/urandom | base64>
```

**`repo1-cipher-pass` is the second secret nobody can recover.** Without it every copy is unreadable.
The owner keeps it beside the state passphrase, in both places, before the first copy. Then run
`setup.sh app` again and make the first copy: `systemctl start atesta-backup-full`.

## 7. Put a version in service

`app` first, because it migrates the database and loads the framework catalog:

```bash
sudo /opt/atesta/deploy.sh /root/images.env
```

It downloads, migrates, loads the catalog, starts, and asks four questions through the web. If the
new version does not answer, the one before comes back and the command fails; the database keeps the
new schema and the new catalog, so both must also work with the version before. To go back by hand: `deploy.sh --back`. On `jobs` a scan under way is waited for, up to two hours.

The load prints one line per framework: added, changed, retired or unchanged. It never releases one,
and it stops the deployment, with nothing changed in the catalog, if the new version would alter a
framework that is already released. To see what a load would do without writing it:

```bash
cd /opt/atesta && sudo docker compose --env-file /root/images.env run --rm catalog \
  python -m atesta_api.ops.catalog
```

**A framework in `draft` is loaded but no customer sees it.** Only a released one is listed and
scored, and the owner releases it after a qualified person signs its mappings (control-model-schema
spec).

Before the first customer, sign in, upload a file, see it checked, and download it.

## 8. A Google customer

The connector's keys are files that only the launcher reads. On the owner's machine, with the project
of `docs/runbooks/google-workspace.md`:

```bash
export ATESTA_REGISTER_GOOGLE="ssh <app> sudo docker compose -f /opt/atesta/compose.yaml --env-file /etc/atesta/images.env run --rm -T api atesta-register-google"
scanner/runbooks/google_sa.sh create --refs file --project <project> --org <org id> --connection <connection id> --store <folder>
for f in google google-verifier; do
  ssh <jobs> sudo install -m 600 /dev/stdin /etc/atesta/scan-credentials/$f-<org id>.json < <folder>/$f-<org id>.json
done
```

Copy the files again after `rotate`. After `disable`, delete them on `jobs`. The rest is that runbook.

## 9. Bring the database back

For a lost server, or for data damaged by mistake. **Measured on 2026-12-25: 10 seconds with an almost
empty database on a test machine.** Measure it again on OVHcloud, with real size, before promising a
time to anyone. At most 5 minutes of work are lost.

1. Stop the worker on `jobs`: `docker compose -f /opt/atesta/compose.yaml --env-file /etc/atesta/images.env stop worker`.
2. The old server must be off, or it writes to the same copies.
3. On a new server: `RESTORE=1 DATABASE_DEVICE=/dev/sdb ./setup.sh app`, then the files of section 6,
   with the same `secret.conf`.
4. `app/restore.sh latest`, or a moment with its time zone: `app/restore.sh "2026-12-25 16:55:00+00"`.
5. `deploy.sh`, then the restore check of `docs/runbooks/restore.md` once that runbook is in `main`.
6. Copy `database-app.env` and `db-ca.pem` to `jobs` again: the new server has its own. Start the worker.

Rehearse it every quarter on a server that is deleted afterwards, against a copy of the backups.

## 10. When an alarm arrives

`sudo /opt/atesta/watch.py app --print` (or `jobs`) says it all again. Logs are in the server's journal
for up to a year: `journalctl CONTAINER_NAME=atesta-api-1 --since -1h`.

| Message | First step |
|---|---|
| `… has said nothing for 15 minutes` | Is the server on in OVHcloud's panel? If it is, `journalctl -u atesta-watch@app` |
| `The console does not answer from outside` | Name, certificate, then `docker ps` on `app`. OVHcloud's status page |
| `server errors in 5 minutes`, `takes more than 1.5 s` | The API's log. If a version was just put in service, go back (section 7) |
| `the last copy … hours old`, `not reaching the copies` | `journalctl -u 'atesta-backup*'`; then `runuser -u postgres -- pgbackrest --stanza=atesta check`. The disk fills while this lasts |
| `the database disk has … left` | The copies first (above). Then enlarge the volume: `database_gb`, apply, `resize2fs` |
| `files have waited more than an hour`, `signatures are more than 3 days old` | On `jobs`: `systemctl status atesta-clamd clamav-freshclam`. Files stay closed meanwhile, never open unscanned |
| `an erasure of an organization failed` | `journalctl -u atesta-erasure`. Customers were promised a date |
| `scans failed in 24 hours` | The worker's log gives each scan's code (`scanner/atesta_scanner/exits.py`) |

## 11. Every month

Debian's security updates install by themselves. A person, once a month and one server at a time:
`apt full-upgrade`, reboot if it asks, new images from the current `main`, and a look at
`pgbackrest --stanza=atesta info`.
