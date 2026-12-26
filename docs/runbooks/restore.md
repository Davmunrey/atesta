# Runbook: restore the database

- **When:** data was lost or damaged and no migration can mend it. Also once a quarter as a drill, and
  before the first customer (ROADMAP, Gate A).
- **Who:** the owner, with the account's Identity Center credentials.
- **State:** never run on AWS, because nothing is deployed. What a test proves on every pull request is
  at the end.

A restore never touches the damaged database: AWS builds a **new instance** beside it. Nothing is lost
by starting one, and it can be compared before it is used.

**How much is lost.** RDS keeps transaction logs every five minutes, so up to about five minutes
before the failure. Backups go back 14 days in dev and 35 in prod.

## 1. Decide the moment

1. Write down the last moment the data was right, in UTC. *Activity* in the console and the operator
   portal's *Operations log* give exact times.
2. If the service still writes to the damaged database, stop it, or what customers do now will be
   lost too. The site then shows its error page, so publish the incident first (`service-status.md`).

   ```bash
   for s in api worker operator; do
     aws ecs update-service --cluster <deploy.cluster> --service <env>-$s --desired-count 0
   done
   ```

   Pause the erasure schedule as well (EventBridge Scheduler, `<env>-erasure`, *Disable*).

## 2. Restore beside it

Copy the group names from the damaged instance. Without them AWS uses its defaults, and the default
parameter group does not require TLS.

```bash
aws rds describe-db-instances --db-instance-identifier <env> --query 'DBInstances[0].[LatestRestorableTime,
  DBInstanceClass,DBSubnetGroup.DBSubnetGroupName,VpcSecurityGroups[].VpcSecurityGroupId,DBParameterGroups[].DBParameterGroupName]'
aws rds restore-db-instance-to-point-in-time \
  --source-db-instance-identifier <env> --target-db-instance-identifier <env>-restored \
  --restore-time <UTC time, for example 2027-01-15T09:40:00Z> \
  --db-instance-class <class> --db-subnet-group-name <subnet group> \
  --vpc-security-group-ids <security group> --db-parameter-group-name <env>-pg18 \
  --no-publicly-accessible --deletion-protection
aws rds wait db-instance-available --db-instance-identifier <env>-restored
```

Note how long it took: it is the drill's main result.

## 3. Check it before anyone uses it

Roles and their passwords come back with the instance. Put a second migration URL, with the new host, in a secret
of its own, and run the check with it. It only reads:

```bash
python -m atesta_api.ops.restore_check      # ATESTA_MIGRATION_DATABASE_URL = the restored instance
```

It prints one JSON line and exits 0 only when `problems` is empty:

| It says | Do |
|---|---|
| `problems: []` | Compare `rows` with what you expect and `last_audit_event` with the moment you chose |
| `schema at X, this code expects Y` | The moment is older than the last migration. Run the migration task against the restored instance, then check again |
| Anything about a policy, a grant, a role or RLS | **Stop.** Customers' data would not be kept apart. Do not switch |

## 4. Switch

Renaming keeps every secret and setting as it is, because the host's name comes from the instance's
name. Each rename restarts the instance and takes about ten minutes.

1. `<env>` becomes `<env>-damaged`: `aws rds modify-db-instance --db-instance-identifier <env>
   --new-db-instance-identifier <env>-damaged --apply-immediately`.
2. `<env>-restored` becomes `<env>`, in the same way.
3. Start the services again with their usual counts. **Not the erasure schedule yet.**
4. Look for closures cancelled after the chosen moment: the restore undid the cancellation, and the erasure
   runner would delete a customer who stayed. In both instances run `SELECT id, organization_id, cancelled_at FROM
   erasure_requests` and `SELECT id, closure_requested_at FROM organizations`. Cancel again, in the operator
   portal, each request that `<env>-damaged` shows as cancelled or whose organization has no closure there. If
   `<env>-damaged` cannot be read, ask the owners of every organization with an approved request first.
5. Enable the erasure schedule.
6. Sign in, open an organization and its last activity, and close the incident.

**OpenTofu** still follows the old instance. Before the next deploy, make the state follow the new
one (`tofu state rm`, then `tofu import`, on the database instance) and read the plan: it must not replace the
database. These two commands are a candidate until the first drill confirms them.

## 5. What the restore brings back

- **Erased organizations and accounts.** Whatever was erased after the chosen moment exists again.
  The erasure runner repeats the requests approved before it. For those approved after it, take the
  list from the log group `/atesta/<env>/erasure` and approve them again the same day.
- **Accounts people deleted.** The same log has `erasure.accounts` lines with the ids in `accounts`. For the lines after
  the chosen moment, run as `atesta_owner`:
  `UPDATE users SET deletion_requested_at = now() WHERE id = ANY('{<ids>}') AND deletion_requested_at IS NULL;`
  The next erasure run deletes them again. One that it counts as `kept` had left an organization after the moment:
  end that membership first, then repeat. A request made after the moment and not yet run is lost, and nobody
  can list those: say so when you tell customers.
- **Files** are not in the database. Evidence uploaded after the moment stays in the bucket with no
  record; ask each customer to upload it again.
- **Emails and webhooks** may go out twice, since the record that they were sent is gone.
- **Customers** must be told what period was lost. If personal data was lost for good, follow
  `security-incident.md`: it is a breach of availability.

Keep `<env>-damaged` until the cause is known, at most 30 days, then delete it: it costs as much as the
one in use and holds the same personal data.

## The drill

Do sections 2 and 3 in dev, delete the instance, and write down here the date, how long the
instance took, how old its last record was and what this page got wrong.

| Date | Environment | Time to restore | Data lost | What changed |
|---|---|---|---|---|
| Not run yet: no environment exists | | | | |

## What is proven without AWS

`apps/api/tests/db/test_restore.py` runs on every pull request. It dumps a database with two
organizations, restores it into an empty one and checks that every row, policy and grant arrived and
that one organization still cannot read the other. It also damages a database in four ways and
checks that the command notices each.

It does not prove AWS's own restore, how long it takes, the switch, or the files.

Sources, read on 2026-12-25: Amazon RDS User Guide, "Restoring a DB instance to a specified time" and "Renaming a DB
instance".
