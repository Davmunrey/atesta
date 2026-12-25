# Spec: reads that stay fast with years of data

- Issue: #598; the second part, #764 and the issues of the performance audit of December 2026
  (#804, #805, #794, #795, #796). Builds on `readiness-cockpit.md`, `recorded-routines.md`, `auditor-dossier.md`,
  `management-report.md` and `consultancy-portfolio.md`.
- Status: built

## Problem

A consultancy with 250 client organizations waited 36 seconds for its portfolio. An organization
with five years of history waited 3.3 seconds for its dossier and 1.4 for its monthly report. The
data was not the cause: the portfolio ran 16,253 queries, most of them the same catalog read again.

The audit measured the whole platform again, with 250 clients, five years of daily scans, many
people at once and a phone's network. What it found is not the time of one read but what a request
holds while it runs, and how much it sends.

## Acceptance criteria

- [ ] **Queries do not follow the data.** The number of queries of `readiness`, `routines/due`,
  `incidents`, `access-reviews`, `report` and `dossier` is the same with one framework, access
  review or incident as with many.
- [ ] **The portfolio reads the catalog once per request**, not once per organization. It is
  global data (ADR-012), so sharing it between the per-organization transactions shares no tenant
  row.
- [ ] **Each organization keeps its own read-only transaction and tenant context**
  (ADR-012 amendment 10). No query sees two organizations.
- [ ] **The answers do not change.**
- [ ] **Under one second** for each of these reads except the portfolio, for an organization with
  five years of history, on the local stack.

### Second part: what a request holds and sends

- [ ] **One database connection per request, at most.** The portfolio and a person's invitations read
  each organization in a transaction of its own, and give back the connection they already had.
- [ ] **No connection waits for a person's file.** While an upload arrives the request holds none. Who
  asks is checked before reading the file and again after it, so a person removed meanwhile is refused.
- [ ] **The export does not depend on memory.** It is sent as it is read, 1,000 rows of a table at a
  time, each batch in a transaction and tenant context of its own, which checks again that the
  person is an owner who may export. Whoever stops being one gets no further row, and the cut file is
  not valid JSON. The audit event still counts the
  rows of every table.
- [ ] **Answers to a GET over 1 KB are compressed.** The answer to a write never is, since it may show a
  key or a link once. Neither is the MCP server. Pictures, ZIP archives and office files, which are
  compressed already, are not.
- [ ] **An idle connection lasts longer than the proxy in front keeps it**, so no request is sent on
  one that is ending. A test compares the two values.
- [ ] **`/health` needs no worker thread**, so a busy service is not replaced for being busy.
- [ ] **A framework's page draws a measure when it is opened.** Once drawn it stays, with what the
  person wrote. A link to a measure, and the button that goes to the next one, find it drawn.
- [ ] **A visible control is looked up once for all of them**, and the list of frameworks is read
  without their texts.

## Out of scope

- A snapshot of one instant in the export: a row written while it is being sent may or may not be in it.
- The size of the services in `infra/` (#781).
- The browser's "find in page" inside measures that nobody has opened: the page's own search covers
  codes, titles, controls and checks.
- Caching answers between requests: a figure on screen always comes from the rows of that moment.

## Design notes

- `readiness.py` reads the latest assessments, assignments, reviews and scopes of every framework
  in one query each, and only the columns that the counts need.
- `catalog_shape.py` holds what the counts need from the catalog: the requirement codes of each
  framework and whether it has selection axes. The portfolio passes it to each organization, with
  the reporting clocks.
- Migration `latest_covering_indexes`: the "latest" indexes of assessments and assignments carry
  the counted columns, so the counts read the index and not one table page per row.
- The access review list counts its decisions in the database.
- `open_incidents` reads only the incidents that are not closed, and `supplier_dues` only the
  columns that carry a date.
- The settings of a tenant context are set in one statement. Which settings, and when, does not
  change.

- `without_connection` (identity) commits what the membership check did, lets the route read the body,
  and runs the same check again in a new transaction.
- The API compresses, not CloudFront: CloudFront compresses only what its cache policy may cache, and
  the API's answers may not be cached.
- The export goes through each table by its primary key, so every batch starts where the last one ended.

## Test plan

- **A pool of one connection** (`test_connection_pool.py`): the portfolio, the invitations, every
  upload and the export work with it, and none is held while a file arrives or between two batches.

- **Postgres:** the query count of each read is equal before and after adding frameworks, access
  reviews and incidents; the portfolio reads the catalog as many times for three organizations as
  for one; the access review list agrees with each review read on its own.
- The existing tests of each endpoint cover the answers.
- **By hand:** the timings with the volume data, stated in the pull request.
