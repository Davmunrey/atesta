# Spec: records that know about each other

- Issues: #734 (part A), #735 (part B), #736 (part C). Builds on `work-plan.md`,
  `control-regressions.md`, `business-continuity.md`, `risk-analysis.md`, `supplier-register.md` and
  `recorded-routines.md`.
- Requirement ids: none new.
- Status: built (2026-12-25), not deployed. The owner asked for it on 2026-12-25 ("Adelante con
  todo").
- ADRs: ADR-005 (a person decides), ADR-011 (no framework in code), ADR-012 (tenant tables).

## Problem

Grulla holds the failures, the assets, the suppliers, the services and the incidents, but each one
alone. A failed check becomes work only if somebody types it. The same server is typed in every risk
analysis. "What stops if this supplier fails?" has no answer.

## Acceptance criteria

**A. A failure proposes its task (#734)**
- [x] Two things propose a task: a common control that the live connections fail today and that a
  followed framework asks for, or that got worse; and the last test of a service in use whose
  outcome was not "worked".
- [x] A proposal is read from the records each time and stored nowhere. Nothing is created until a
  person who contributes accepts it, with a title they can change, an owner and dates.
- [x] The task is a corrective action that keeps its origin (`control_key` or
  `continuity_test_id`). It counts with the others in the report and the management review.
- [x] Dismissing one asks for a reason and records an action closed as dropped.
- [x] One open task per origin; two people accepting at once create one. A control whose task was
  closed as done is proposed again when a scan finished later still fails it; one that was
  dropped, when it gets worse again. A test is proposed once.
- [x] A control's task says whether the control still fails or passes now. It never closes itself.

**B. One asset inventory (#735)**
- [x] `/app/assets` lists each asset with its type, owner, location, criticality and how many
  analyses use it. Each change is a new version. An asset no longer in use stays, with its date.
- [x] Two assets in use cannot share a name, compared without case, accents or extra spaces.
- [x] Types come from the risk method, so an asset reads the same in both places.
- [x] A draft analysis takes assets from the inventory. Each arrives with the values it was last
  given in another analysis of the same method, and with its dependencies among the assets
  present: those of that analysis and those linked in the inventory.
- [x] An asset added to an analysis, by hand or from a spreadsheet, joins the inventory unless one
  of that name is there. One button brings in those recorded before.
- [x] The inventory never changes an analysis, draft or accepted.
- [x] Recording a review of the inventory writes an evidence statement on `ctl.asset_inventory`,
  with the number of assets in use and how many have no owner.

**C. Links (#736)**
- [x] A service names suppliers and assets; an asset, suppliers and assets; an incident, suppliers,
  services, assets and risks. Assets cannot depend on each other in a circle.
- [x] A supplier and an asset show the services that would stop, directly or through assets, the
  soonest tolerated downtime first, with what they pass through and the state of their plan.
- [x] An incident lists the services that depend on what it names and that it does not name itself.
- [x] Links are append-only: the latest row of each pair says whether it stands. They can change on
  a closed incident, because the cause is often known later.

**Everywhere**
- [x] The auditor reads the inventory and the links, and changes nothing. The proposals are for
  whoever contributes, as tasks are.
- [x] Every write leaves an audit event with ids, never names.

## Out of scope

- A manual control that a person judged as failing: it proposes nothing yet.
- A due date for the inventory's review, and a spreadsheet of the inventory alone.
- Reconciling the inventory with what a connector sees.
- The inventory and the links in the dossier.
- Whether a service really stops: Grulla shows what depends on what, as people recorded it.

## Design notes

- `corrective_actions` gains `control_key` and `continuity_test_id`; at most one origin or parent.
  An action with an origin has no framework, so the task routes (`/tasks/{id}/...`) change it.
- `assets`, `asset_versions`, `asset_reviews` and `record_links` are append-only tenant tables.
- An asset taken from the inventory keeps its id in the analysis (`risk_asset_revisions.asset_id`).
  An analysis counts as using an asset by that id, or by the same name for the ones typed before.
- `record_links` names a record by kind and id, as `record_owners` does: the record lives in one of
  several tables, and its existence is checked, in the organization, when the link is written.
- Links are not part of what a continuity approval covers. The written dependencies still are.
- Reaching a service is a pure function (`atesta_core.links`).

## Test plan

- **Core:** direct and indirect reach, circles, the shortest path.
- **Postgres:** each criterion, roles, another organization, two accepts at once.
- **Web unit:** proposals, inventory, the picker, the links and what would stop, in both languages.
- **By hand:** the `verify` skill, at 1280 and 375 pixels, light and dark.
