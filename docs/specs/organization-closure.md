# Spec: organization data export and closure

- Issue: #156. Builds on `identity-auth.md`, `rbac.md` and ADR-012 (amendment 3 below).
- Status: built (2026-11-23: every acceptance criterion is implemented and covered by the tests its test plan names)

At the end of a contract, the customer either takes their data or has it deleted. As a processor,
Atesta must, "at the choice of the controller, delete or return all the personal data … after
the end of the provision of services". That is GDPR art. 28(3)(g), Official Journal L 119,
4.5.2016, as captured in `catalog/frameworks/gdpr_art32/SOURCES.md`.

## Acceptance criteria

**Export** (owner only)
- [ ] **Endpoint and content:** `GET /api/v1/orgs/{org}/export` returns a JSON file (`attachment`) with:
  - `format`, which is `grulla-organization-export/1`;
  - `exported_at`;
  - the organization;
  - one list per tenant table, holding that organization's rows, read under its RLS context;
  - the members' email and display name.
- [ ] **Left out:** columns that only reference secrets (connection credential references) and the hashes of invitation tokens.
- [ ] **Files (issue 705):** `GET /api/v1/orgs/{org}/export/files` returns a ZIP of every uploaded evidence file, under `files/<evidence id>/<name>`, and `files.json`, its last entry: each file's id, title, SHA-256, size and path, and the reason for each one left out.
  - A file passes the same checks as a single download: scanned clean, and its bytes match the recorded SHA-256. One that does not match is audited too. A file the store refuses is listed, audited and does not stop the others; when it refuses all of them the answer is 503.
  - The ZIP is built while it is sent, one file at a time, held on disk. If the store fails midway, the download breaks and the ZIP does not open, so nobody takes a partial copy for a whole one.
  - Each file after the first, and the final list, checks again that the person is still an owner. If not, the answer is 404 or 403, or the download breaks if it has begun.
  - The audit event `organization.files_exported` carries how many files were asked for and left out, and no names.
  - A suspended organization's owner keeps it, like the export.
- [ ] **Other roles:** 403 for every role but owner.
- [ ] **Audit:** `organization.exported`, with the row count per table and no content.

**Closure request** (owner only)
- [ ] **Request:** `POST /api/v1/orgs/{org}/closure` with `{"confirm_name": "<exact name>"}` records who asked and when. It answers with the erase date, 30 days later. A wrong name returns 422 `identity.closure_name_mismatch`.
- [ ] **Cancel:** `DELETE /api/v1/orgs/{org}/closure` cancels before the erase date.
- [ ] **Audit:** both are audited (`organization.closure_requested`, `organization.closure_cancelled`).
- [ ] **Visibility:** `/me` memberships carry `closure_erase_after`, so every member sees a banner with the date. Nothing else changes until erasure: the organization keeps working, so the export is still possible.
- [ ] **Emails (#719):** owners are told when a closure starts or is cancelled, and 7 days and 1 day before the erasure. After it,
  whoever were its owners get a certificate (customer-experience spec).

**Erasure** (operator, never the app)
- [ ] **Command:** `python -m apps.api.devtools.erase_org --org <id>` runs as `atesta_owner` through `ATESTA_MIGRATION_DATABASE_URL`.
- [ ] **Dry run by default:** it prints the rows it would delete per table. `--execute` deletes them.
- [ ] **Refusals:** it refuses an organization with no closure request, or one whose erase date has not passed.
- [ ] **Order:** it deletes every tenant table's rows for that organization, children first (FK order from the metadata), then the organization row.
- [ ] **Users:** it then deletes users left with no membership in any organization, with their sign-in account ([account-deletion](account-deletion.md)). Users who belong to other organizations stay.
- [ ] **Isolation:** another organization's rows are untouched.
- [ ] **Files (issue 690):** after the rows, it deletes every stored version under the organization's prefix, scan outputs included, and lifts their one-year lock (owner, 2026-12-25). Only the erasure task may do that (hosted-environment spec). While a version is left, the run counts as failed, which raises the alarm, and the next run tries again. One organization that fails never holds back the next.
- [ ] **Confirmed a day later:** the request is executed when a run at least 24 hours after the rows were erased still finds nothing. A scan or an upload under way can write a file after the rows are gone, and 24 hours is the longest scan the worker accepts. Without an evidence store the command erases nothing.
- [x] **Accounts before the certificate (#880):** the certificate waits while an account that the erasure marked is still to be deleted.
  The owners' addresses still go after 30 days, and one organization never holds back another.
- [ ] **Files in the receipt:** `row_counts` also holds `files_erased` and `files_left` (null when the store did not answer), and the portal shows them apart from the rows.
- [ ] **Receipt:** a row in `erasure_receipts` with organization id, requested at, erased at, the operator's note and row counts per table, and no names or content.
- [ ] **Receipt table:** the app role has no privilege on it (ADR-012 amendment 3).

**Web**
- [ ] **Settings page:** an "Ajustes de la organización" page for owners, reachable from the navigation, with two parts:
  - export, a download link;
  - closure, a danger zone that asks for the exact name, then shows the erase date and a cancel button.
- [ ] **Everyone:** members see the closure banner.
- [ ] **Languages:** strings in ES and EN.

## Out of scope

- Raw scan outputs in the export: their results are in the database, which the JSON holds.
- Keeping data that a law requires, or blocking it while liabilities may arise (LOPDGDD art. 33.3 and 33.4): a legal review decides if any applies before the first customer.
- Queue jobs: they hold ids only and expire on their own.
- Editing the backups: the last copy made before an erasure is gone within 8 weeks. The page that closes the organization and the
  certificate say so (#877), and a test compares them with the configuration (`infra/tests/test_ovh_servers.py`).
- Self-service erasure without an operator.

## Test plan

- **Postgres:**
  - the export holds only the organization's rows and leaves out secret references and token hashes;
  - non-owners get 403;
  - closure needs the exact name, can be cancelled, and is audited;
  - the erase command refuses early or unrequested erasure;
  - it deletes everything of one organization, keeps another organization and shared users, deletes orphaned users, and writes a receipt;
  - the app role cannot read receipts.
- **Web unit:**
  - the settings page is for owners only;
  - export link;
  - the closure form needs the exact name;
  - cancel;
  - the banner.
