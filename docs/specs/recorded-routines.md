# Spec: recorded routines

- Issues: #165 (part A), #166 (part B), #815 (removals), #858 (removals read from the system). Builds on `control-evidence-statements.md`, `rbac.md` and `readiness-cockpit.md`.
- Status: built (2026-11-23: every acceptance criterion is implemented and covered by the tests its test plan names)
- Training: `employee-training.md` extends the "Training acknowledgements" part and, where they differ, replaces it.
- Policies: `written-policies.md` (#584) extends and, where they differ, replaces the "Policies" part below.

Organizational measures are evidenced by what people do: reviewing access, approving policies,
completing training, handling incidents. Done inside Atesta, each routine leaves its own record,
with who, what and when. Completing one writes an ordinary evidence statement on its common
control, so it shows wherever evidence is read.

**What Atesta never does:**
- decide whether a measure is met (ADR-005);
- change a customer system (rule 1). Revoking an account happens in the customer's own system;
  Atesta records the decision, and what a person says became of it.

## Part A (#165)

**Access reviews**
- [ ] **Create (admins):** a title, the system reviewed and an optional due date, with the
  accounts. Each account is a name or address, at most 320 characters, plus an optional detail
  such as a role or group, at most 200. A review holds 1 to 2000 accounts. The web form accepts
  pasted lines or a CSV file read in the browser; no file is uploaded.
- [ ] **Decide (contributors and admins):** keep or revoke each account, with an optional note.
  Decisions are append-only, and the latest one for each account wins.
- [ ] **Close (admins):** possible only once every account has a decision. Closing stamps the
  time and the person, and writes an evidence statement on `ctl.access_review`, for example:
  "Revisión de accesos «Q4» (Microsoft 365): 15 cuentas revisadas, 12 mantener, 3 retirar.
  Cerrada el 23 nov 2026 por ana@…". The statement is written in the language of the person who
  closes the review.
- [ ] **Locked once closed:** a closed review takes no more decisions (409).
- [x] **What became of the accounts to remove (contributors and admins, #815):** once the review is
  closed, each one takes a record: removed, with the day and how it was checked, or kept after all, with
  the day and the reason; and an optional HTTPS link. One record may cover several accounts, and nobody
  is chosen beforehand. Records are append-only and the latest counts.
  - **It asks until every one has a record:** a review closed in the last 12 months with an account
    without one is a task in the queue, the plan and the register's summary (`access_removal`, with no
    date, because nobody set one). An older review still takes records and no longer asks.
  - **What the system says (#858):** when the review started from a reading (`account-reading.md`), each
    later whole reading is compared with the accounts to remove. Nothing is stored for it: the answer
    comes from the accounts and their changes, and is erased with them.

    | Reading, later than the decision | Shown | Effect |
    |---|---|---|
    | The account is not listed | "Not in the accounts read on" that day | Settled, with or without a record |
    | Listed, and nothing says that it is disabled | "Still listed" | A record of a removal dated on an earlier day is contradicted, and asked about again |
    | It was gone, and it or another account by the same name is listed now | "Listed again", with the day it was gone | As if it had never gone: it may be the same access, or a vendor that failed once |
    | Listed and disabled, or without any of the roles it had | What it is | None: a person records what it means |
    | Cannot be told: no whole reading since, an account never seen, or two by one name | Nothing | None. It is never read as removed |

    A record that the account stays after all settles it, whatever the reading says. A review whose
    accounts were typed or pasted is not compared.
  - **Evidence:** the record that leaves none pending or contradicted writes a statement on `ctl.access_review` with the counts, and a later correction that changes them writes it again.
  - **The dossier** says how many removals are recorded, how many accounts stayed and how many have no
    record, how many a reading no longer finds and how many are still listed after a removal was
    recorded; the audit rehearsal asks about those without a record and about those still listed.
  - **Limits:** an account is matched by the name that the review gave it: its email or, without one, its
    name or id. If its email changes it is no longer matched, and if another account that already
    existed takes that email and leaves, it reads as gone. If an older account with the same name comes
    back beside the one reviewed, neither can be told apart and nothing is said of it. 24 months after an account was last seen,
    what the readings said of it is erased, and a removal that nobody recorded shows no record again. A system that lists only active accounts
    (Zoom) makes a disabled one look gone. When a reading settles the last account, no statement is
    written, because a statement names the person who recorded it: the review and the dossier say it, and a
    person can add a record to an account that is gone, which writes it.

**Policies**
- [ ] **Register (admins):** a title, an HTTPS link to where the document lives, and a review
  period from 1 to 36 months.
- [ ] **Approve (admins):** a version, the approver's name and date, and an optional SHA-256 of
  the file. Approvals are append-only. Each one writes an evidence statement on
  `ctl.security_governance`.
- [ ] **Read:** the list shows the latest version, its approval and the next review date (last
  approval plus the period).

**Evidence that falls due**
- [ ] **Endpoint:** `GET /orgs/{org}/routines/due` returns:
  - policies whose next review is within 30 days, or overdue;
  - policies never approved;
  - open access reviews past their due date.
- [ ] **"Ahora":** each of these is an item, with a link.

## Part B (#166)

**Training acknowledgements**
- [ ] **Create (admins):** a title, an HTTPS link to the material and a closing date. The secret
  link is shown once and carries the token in the URL fragment; the API keeps only its SHA-256,
  as with invitations.
- [ ] **Confirm (anyone with the link, no account):** the public page shows the title and the
  material, then asks for a full name and an email. One acknowledgement per email.
  - **Refused:** a closed campaign or one past its closing date (410), an unknown link (404),
    more than 1000 acknowledgements (409). A repeated email returns 200 and changes nothing.
  - **The token never travels in a query string** (400), as with invitations.
  - **Database access:** the public endpoint reads the campaign through a named read policy,
    `training_token_read`, keyed on the token's SHA-256. It then enters the organization's
    context for a fifth reason, `training_link`, and writes under `tenant_isolation`. This is
    ADR-012 amendment 4, proposed.
- [ ] **Read (members):** campaigns with their counts; a campaign with its acknowledgements.
- [ ] **Close (admins):** writes an evidence statement on `ctl.people_awareness` with the count.
  A closed campaign takes no more acknowledgements.
- [ ] **Due:** an open campaign past its closing date appears in "Ahora", as a reminder to close it.

**Incidents**
- [ ] **Record (contributors and admins):** a title, when the organization became aware of the
  incident, and two flags: significant, and affects personal data. Incidents are append-only;
  their history is their updates.
- [ ] **Reporting clocks:** they come from framework packs as content (rule 9), in
  `reporting_clocks`. An organization sees those of the frameworks it follows (#738, `home-goals.md`). Each clock has:
  - a key, unique in its pack, and a title in ES and EN;
  - a duration in hours or in months;
  - what it starts from: becoming aware, the incident's classification as significant
    (`starts: classified`, #224), or another clock of the same pack being met;
  - optionally an outer limit in hours from becoming aware (`outer_limit_hours`, only with
    `starts: classified`): the clock is due at the earlier of the two times, and the outer limit
    lapses when the classification comes after it, so the clock then runs from classification
    alone;
  - the flag it needs (significant, or personal data; `starts: classified` needs significant), or a case
    that the pack defines (`incident-situations.md`);
  - the requirement it serves, which must exist in the pack.

  Durations are copied from the official text:
  - NIS2 Art. 23(4)(a) and (b): 24 h and 72 h from becoming aware of the significant incident;
    (d): one month after the notification under (b);
  - GDPR Art. 33(1): 72 h after becoming aware of the breach.
  - DORA, Delegated Regulation (EU) 2025/301, Art. 5(1): initial notification within 4 h from
    classification as major and no later than 24 h from becoming aware; Art. 5(2): when the
    classification comes after those 24 h, 4 h from classification. Intermediate report 72 h
    after the initial notification, final report one month after that.
- [ ] **Updates (append-only, contributors and admins):** a note, a clock met (once per clock),
  or closing. A closed incident takes no more updates (409).
- [x] **Deadlines first (#748):** in the panel of an incident, its deadlines come before the warning that the classification
  time is missing and before the form that records it.
- [ ] **Classification time (#224):** when the organization classified the incident as
  significant (major). It is given when the incident is recorded as significant
  (`classified_at`, optional), or later by an update of kind `classified` with its time, which
  also makes the incident significant from then on (late classification). One classification
  per incident: a second is 409 `compliance.incident_classified`. The time may not be before
  becoming aware or in the future (422). An incident recorded as significant without a
  classification time keeps today's behaviour: a `starts: classified` clock runs on its outer
  limit only, and the form says the time is missing. The audit events are `incident.created`
  (metadata adds `classified`) and `incident.classified`.
- [ ] **Clock states**, computed from pack content and updates: met (with the time), running
  (with the due time), overdue, or waiting for the clock it starts from. A clock is computed
  only from packs that are active in the catalog.
- [ ] **Closing** writes an evidence statement on `ctl.incident_response`: when the
  organization became aware, when the incident closed, and each clock met and on time or late.
- [ ] **"Ahora":** each running or overdue clock of an open incident is an item, with its due
- [ ] **Criteria next to the flags (#181):** packs may name, in `incident_criteria`, the requirement
  that defines each flag (for example NIS2 Art. 23(3) for significant, GDPR Art. 33(1) for personal
  data). The form shows that requirement's official text, per active framework, in the reader's
  language when an official text exists. Atesta shows the text; the organization decides (ADR-005).
  time.

## Out of scope

- Sending email. Links are copied and shared by the organization.
- File uploads: evidence storage needs AWS.
- Revoking access in the customer's system.

## Test plan

- **Postgres:**
  - every endpoint, with its role rules and RLS isolation;
  - append-only behaviour, and the latest decision winning;
  - close preconditions, and the evidence statement and its control link;
  - due items.
  - Part B adds the public link (unknown, closed, cap, duplicate, never another organization) and clocks computed from pack content.
  - Classification (#224): the DORA initial clock is due 4 h after classification, capped at 24 h
    from awareness, and 4 h after a classification later than 24 h; without a classification
    time it is due 24 h from awareness; a second classification 409; a time before awareness or
    in the future 422.
- **Core unit:** `starts: classified` with and without the outer limit, before and after it,
  and with no classification time.
- **Web unit:** forms, CSV parsing, decision flow, due items in "Ahora", ES and EN.
- **e2e:** one routine end to end, with axe at 375 and 1280 pixels.
