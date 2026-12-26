# Spec: say when a control that passed stops passing

- Issue: #615. Builds on `scanner-connectors.md`, `notifications.md` and `recorded-routines.md`.
- Status: built (2026-12-24). The owner asked for the next phase on 2026-12-24 ("Next steps para el
  producto?") and approved it ("Adelante absolutamente todo").
- ADRs: ADR-005 (Atesta never decides whether a measure is met), ADR-011, ADR-012.

## Problem

Atesta checks Microsoft 365 and Google Workspace every day, but says nothing when a control that
passed stops passing. The person finds out by comparing scores, or when the auditor asks. Email
covers a connection or a scan that breaks, never a result that gets worse.

## Acceptance criteria

**What counts**
- [x] A common control got worse when the last conclusive result of its checks was a pass and this
  scan makes it a fail. A check that a partial scan did not evaluate keeps its last conclusive
  result, so pass, not evaluated, fail still counts. An empty list held nothing wrong: it ends what the check had raised, and a failure
  after it counts (#810). A check that the scan excludes or no longer
  lists says nothing.
- [x] Nothing is raised by the first scan of a connection, by the first result of a check that is
  new to the scanner, by a control that was already failing or never had a result, or by a control
  that a person decides.
- [x] Results of a disconnected or revoked connection count for nothing.
- [x] It is recorded once, in the ingest's transaction, with the scan and the time. Scans of one
  organization are compared one after another, so two connections cannot raise it twice.

**When it ends**
- [x] The record closes at the first scan where the control passes (`passed`), where its checks are
  left for a person to judge or nothing checks it any more (`manual`), or after its connection
  ended (`disconnected`). It stays open while any live connection fails the control, and when a
  scan could not evaluate it. A control that gets worse again opens a new record, and so does one
  that still fails when a revoked connection gets its access back.

**Who hears of it**
- [x] Owners and admins get one email per scan with how many controls got worse and a link to the
  organization's home, in its language. The email names no control: it would tell whoever reads
  that mailbox where the organization is weak. It is a new optional type, `control_worsened`.
- [x] `GET /orgs/{org}/routines/due` lists each open one (`control_worsened`), with the control's
  title in both languages, the day it was seen, and a framework and measure it supports: first
  one the organization has scoped or assessed, and there a measure that applies to it. "Ahora",
  API keys, the MCP server, the monthly report and the client portfolio read that same list.
- [x] In "Ahora" it comes right after the legal clocks and overdue items, and links to the measure.

**Everywhere**
- [x] `control_regressions` has RLS on `organization_id`; the application may insert a row and close
  it, never delete it.
- [x] Audit event `scan.controls_worsened` with the provider, the connection and the count.
- [x] No table, column or code path names a framework or a provider (rules 9 and 1).
- [x] The copy says that a check no longer passes, never that a measure is or is not met.

## Out of scope

- Naming the user or setting behind the change: the finding is in the scan's evidence.
- Teams and Slack: they come with the webhooks (#580).
- Opening a corrective action automatically: a person decides (ADR-005).

## Limits

Checked with recorded scan output. No real tenant has been scanned yet (#300).

## Test plan

- **Postgres:** pass to fail raises once; first scan, already failing, never evaluated and manual
  raise nothing; pass, not evaluated, fail raises; each of the three endings; a disconnected
  connection; isolation; the email, its preference and its language; the due list and its link.
- **Web unit:** the task's text, place and link in both languages, and the preference.
