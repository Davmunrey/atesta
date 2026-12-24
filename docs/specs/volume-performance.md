# Spec: reads that stay fast with years of data

- Issue: #598. Builds on `readiness-cockpit.md`, `recorded-routines.md`, `auditor-dossier.md`,
  `management-report.md` and `consultancy-portfolio.md`.
- Status: built

## Problem

A consultancy with 250 client organizations waited 36 seconds for its portfolio. An organization
with five years of history waited 3.3 seconds for its dossier and 1.4 for its monthly report. The
data was not the cause: the portfolio ran 16,253 queries, most of them the same catalog read again.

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

## Out of scope

- The full export, which sends all of an organization's data as one file.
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

## Test plan

- **Postgres:** the query count of each read is equal before and after adding frameworks, access
  reviews and incidents; the portfolio reads the catalog as many times for three organizations as
  for one; the access review list agrees with each review read on its own.
- The existing tests of each endpoint cover the answers.
- **By hand:** the timings with the volume data, stated in the pull request.
