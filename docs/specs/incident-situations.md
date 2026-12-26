# Spec: incident situations and their reporting deadlines

- Issue: #820.
- Extends `recorded-routines.md` (part B, incidents) and `european-frameworks.md`.
- Status: built

Some acts set reporting deadlines that start only in a case the act defines: an actively exploited vulnerability in a
product, a serious incident of a high-risk AI system. The two flags of an incident, significant and personal data, cannot
say which case applies, so those deadlines were quoted in the requirement and nobody counted them.

A framework pack now names its cases. A person records one on an incident, with the time it was known, and only then do its
deadlines appear.

**What Grulla never does:** decide that a case applies (ADR-005), or send anything to an authority or a reporting platform.

## Acceptance criteria

**Pack content (rule 9)**
- [x] A pack lists `incident_situations`: a key, a title in ES and EN, the official text that defines the case with its
  source and hash (rule 10), and optionally `after`, an earlier case of the same pack that this one completes.
- [x] A reporting clock may name a case of its pack in three places:
  - `needs`: the clock exists once the case is recorded, and runs from the time of that case;
  - `starts`: the clock runs from the time of this other case, and waits until it is recorded;
  - `unless`: the clock gives way when one of these cases is recorded. The two are one report: the earliest of their
    limits holds, and a report already marked as sent stays and answers for the stricter case too.
- [x] The loader refuses a clock that names an unknown case, a repeated or reserved key, and a case that follows an unknown one.
- [x] A pack with no cases keeps the fingerprint it had.

**Recording a case**
- [x] `GET /orgs/{org}/incidents/situations` lists the cases of the active packs, each with its official text and whether the
  organization follows the framework. API keys read the same list at `GET /api/v1/incidents/situations`.
- [x] On creating an incident, `situations` lists the cases known from the start; their time is when the organization became
  aware. Later, an update of kind `situation` carries the case and `known_at`.
- [x] Refused with 422: a case of a framework that is not followed, a case before the one it completes, a time in the future or
  before becoming aware of the incident. Refused with 409: a case already recorded.
- [x] The row is append-only in `incident_updates`, one per case and incident, held by a unique index.
- [x] Audit events: `incident.created` lists the cases, and `incident.situation` names the one added. Webhooks send it as
  `incident.updated`.

**Reading it**
- [x] The incident shows its cases, and each deadline with its state. A clock that waits says for which case.
- [x] Notices, "what falls due", the dossier and the rehearsal use these clocks like any other.
- [x] When the organization stops following the framework, its clocks are hidden and the framework is named, as for a
  significant incident (`home-goals.md`).
- [x] The closing statement lists the cases with their time, in the language of the documents.

**Deadlines, copied from the official texts**

| Act | Case | Deadline |
| --- | --- | --- |
| Cyber Resilience Act, Art. 14(2) | Actively exploited vulnerability | Early warning 24 h, notification 72 h |
| Art. 14(2)(c) | The same, once a corrective or mitigating measure is available | Final report 14 days after the measure |
| Art. 14(4) | Severe incident with an impact on the security of the product | Early warning 24 h, notification 72 h, final report one month after the notification |
| AI Act, Art. 73(2) | Serious incident of a high-risk AI system | Report within 15 days |
| Art. 73(4) | Death of a person | Report within 10 days of knowing of the serious incident |
| Art. 73(3) | Critical infrastructure (Art. 3(49)(b)) or widespread infringement | Report within 2 days |

## Decisions

- **Exact hours.** A deadline in days counts 24 hours per day from the recorded time. The end of the last calendar day may fall
  later, so what Grulla shows is never later than the act allows.
- **A death counts from the serious incident,** because Article 73(4) says so: recorded later, it shortens the deadline and
  never extends it. The two days count from knowing of the disruption or the infringement, as Article 73(3) says.
- **The strictest case wins:** 2 days replace 10, and 10 replace 15. One report is owed, not three. A stricter case known late
  never moves the limit further away. A report sent before the stricter case was known keeps its own limit; one sent after
  is judged by the stricter one.
- **Cases are recorded with the incident,** not as new flags: a flag per act would be a code path per framework.

## Out of scope

- Sending a notification, or filling in the form of the single reporting platform.
- The early report that Article 73(5) allows, and the intermediate report that a CSIRT may request under Article 14(6): neither has
  a fixed deadline.
- The limits of Article 73(9) and (10) for providers under other acts: a person decides whether the case applies.
- Hiding the deadlines before the date each act applies. The pack states the dates; an incident before them owes no report.

## Risks

- **A fix available before the organization knew of the exploitation.** The case cannot be earlier than the incident, so the
  person gives the time they knew, and the form says so.
- **Qualified review is pending** for both packs, as for the rest of their content.

## Test plan

- **Core:** a clock that needs a case, starts from another, waits, gives way, and stays once met.
- **Catalog:** each refusal of the loader, and the exact clocks and quotes of both packs.
- **Postgres:** recording on creation and later, every refusal, the audit event, a framework that is dropped, the closing statement in
  both languages and the isolation between organizations (route sweep).
- **Web unit:** the form, the panel, the waiting text and the entries.
- **Rendered app:** both, at 1280 and 375 pixels and in dark mode.
