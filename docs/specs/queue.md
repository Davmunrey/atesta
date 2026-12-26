# Spec: one queue, two shelves and a rehearsal read on the document (2026-12-25)

- Issues: #733, #744 (part 3) and #844 (part 2). Builds on `console-navigation.md`, `console-unification.md`, `work-plan.md` and `audit-rehearsal.md`.
- Requirement ids: none
- Status: parts 1 and 3 built (in `main`, 2026-12-25; their criteria were not checked again one by one); part 2 built (#844, 2026-12-26).
  The owner asked for "3 rediseños a la plataforma" on 2026-12-25, compared three working mock-ups and
  chose "Cola + simulacro del Expediente": the home becomes one list of tasks, and the rehearsal is read on the
  document, with the objections in the margin.

## Problem

The menu has more than 20 entries, ordered by kind of record. A person who comes in for half an hour does not think in
records: they want what is next. The home lists the tasks, but the list is lost as soon as they open one of them. After
each task they go back to the home, look for the place they were at, and choose again.

## The three parts

Parts 1 and 3 share a pull request, one commit each. The console works after each part.

1. **The queue** (#733). Three places instead of one long menu: Queue, Records, Audit.
2. **Records** (#844). One page for the registers, with the state of each, and a shorter menu beside it.
3. **The rehearsal on the document.** The auditor's questions sit in the margin of the dossier, next to the sentence they
   object to, and are answered there: "I can show it" or "I cannot show it".

## Part 1: the queue

**The menu has three tabs.** They replace the sections of `console-navigation.md` as the first level; the sections stay
as headings inside them.

| Tab | Holds |
|---|---|
| Queue | What waits for this person, in order, and at its foot Home, My work and Plan |
| Records | "All records", Frameworks, the registers in use or asked for, and the organization's own entries (part 2) |
| Audit | The section Audit |

An auditor only reads and has no queue: their menu stays as it was, without tabs.

**The queue is what the home already lists**, from the same functions, so the two can never disagree. An owner or an
admin has the organization's tasks and their own; a member, their own work, the auditor's questions and the legal
deadlines nobody has. It adds their own work that is due after this week or has no date. It has three groups:

- **Now:** legal deadlines and what is overdue.
- **This week:** what is due in seven days, and an auditor's question.
- **Later:** the rest, folded when there is something in the other two.

Nothing is stored: a task leaves the queue when its record says it is done. For an owner or an admin the queue ends with
the next step of the framework under way.

**The next task is always one press away.** A page opened from the queue has a bar at its foot with the task that comes
after. When the task is no longer in the queue, the bar says so. It never says that a requirement is met (ADR-005).
The bar goes when the page shows another record: a step back, or a link to one.

**One main button.** On the home it is the first task's. On a page opened from the queue it is the page's own, and
"Next task" takes its place once the task is done. A legal deadline says by when in its badge, not again in its title.

**On a phone** the three places are a bar at the bottom. Queue opens the home, which has the whole list; Records opens
its page (part 2); Audit opens the menu on that tab.

## Acceptance criteria

- [ ] An owner, an admin and a member see Queue, Records and Audit. Every page keeps a menu entry, by role as before.
- [ ] The tab follows the page: Queue on Home, My work, Plan and any page opened from the queue; otherwise the tab that
  holds the page. A tab that the person chooses stays until they change section, and does not close their task. On a
  phone, closing the menu without going anywhere brings back the tab of the page.
- [ ] The queue has the order Now, This week, Later; the home's next task is the first of the person's own in the queue.
- [ ] A page opened from the queue shows the next task at its foot, also when it moves inside its section (a supplier to
  its questionnaire). A page opened from Records or a link does not.
- [ ] A panel over the page that ends a task (the plan's) offers the next one too.
- [ ] Going from one record to another of the same kind never carries over what was typed in the first.
- [ ] Saving something asks for the queue again, and a task that is done leaves it without a reload.
- [ ] The page does not wait for the queue to be shown (issue 723), and the queue appears once, complete (issue 700).
- [ ] An auditor sees no queue, and their browser does not ask for it.
- [ ] The home has the whole list when the menu does not show it: on a phone, with the menu collapsed, or on another tab.
- [ ] The tabs work with the keyboard and say which one is on. At 375 pixels the bottom bar covers nothing.

## Out of scope

- Putting a task off ("Later"). It needs a stored date per person and task; giving it a due date already does it.
- Any change of API or data.
- The operator portal: it uses the same shell, without tabs.

## Design notes

- `AppShell` takes optional `tabs`; without them nothing changes.
- The queue lives in `apps/web/src/components/queue.tsx`. `useQueue` orders what `useAttention` and the plan return.
- What the shell asks for carries `FOR_FRAME`, so that the page does not wait for it.
- The task a person came from is kept in memory, not in the address: a reload or a shared link shows the page alone.

## Test plan

- Unit: the groups and their order, by role; the tab of each page; the next task, before and after the current one is
  done; the auditor's menu; the operator portal's shell unchanged.
- Browser: from the home through two tasks without going back, at 1280 pixels and at 375 with the bottom bar; axe on both.

## Part 2: the records (#844)

**Problem.** No place shows every register and how it stands. The home lists only the ones that need something. The menu
has names without a state, under three headings, with the ones nobody needs folded in "More records". On a phone,
"Records" opens that same menu over the page. Whoever asks "what do we have, and what is missing?" opens them one by one.

**The page** (`/app/records`) is one table. Its order is the menu's, by Compliance, Risks, People and Audit, and never
changes with the state, so a register is always in the same place. Each row has the sentence and the badge that the
register's own page leads with, from the same functions. The registers that no followed framework asks for and that hold
nothing close the table, under "Not asked for yet".

**First, one sentence:** how many need action, and how many that a followed framework may ask for are empty. With an
answer missing there is no figure. It says "may ask for" because unsigned mappings count (`console-navigation.md`).

**The menu** gives way in part. In the place Records it has "All records" and Frameworks, then the registers in use or
asked for in one list, then the organization's own entries. The three headings and "More records" go. The registers in
use keep their entry: going from Suppliers to Risks stays one press. What nothing asks for is only on the page.

An auditor keeps the menu of `console-navigation.md` and reaches the page from the home and the search.

### Acceptance criteria

- [ ] Every register is there once, in the fixed order, with its own page's sentence and badge.
- [ ] The first sentence waits for every answer. If one fails, its row says so, the rest are shown and there is no total.
- [ ] An empty register says so, and says when a followed framework may ask for it. One that holds only what the row does
  not count (a committee, a privacy profile) says it is in use.
- [ ] A register is put aside only when it is empty and nothing asks for it. If that cannot be known, none is.
- [ ] The first record of a register brings its entry to the menu, without a reload.
- [ ] The menu's entry of a register that was put aside is there while its page, or one of its records, is open.
- [ ] The place Audit keeps Audits for whoever has places, asked for or not.
- [ ] On a phone, Records at the foot opens the page. On a desktop, pressing Records only changes the menu, as before: it
  closes no task and loses nothing that was being written.
- [ ] The home's Records links to the page. The search finds it, and changing organization stays on it.
- [ ] It says nothing about a register being complete or a requirement being met (ADR-005).

### Out of scope

- The records inside each register: they stay in its page and in the search.
- Moving Audits out of the place Audit: the page links to it.

### Test plan

- Unit: order, put aside or not, the first sentence with all, with one failing and with none pending; the menu by role.
- Browser: from the menu and from the foot of a phone to the page and to a register; axe at 1280 and 375.

## Part 3: the rehearsal on the document (#744)

**Problem.** A rehearsal lists its questions apart from what they are about, so the person goes to another page to see
what was declared and what was attached. An auditor reads the document and stops at a sentence.

**What the page shows.** Each measure of the sample opens on its page of the dossier as it reads today: the declaration
and its reason, then each control with its result and its evidence. An objection sits in the margin beside the sentence
it objects to, and both carry the same number:

| Objection | Sentence |
|---|---|
| `unanswered`, `gap_without_plan` | the declaration |
| `review_says_no`, `review_expired`, `check_fails` | the result of the control it names |
| `no_evidence` | "no evidence", in the first control |
| `only_words` | the first piece with no link and no file |
| `old_evidence` | the piece of the date it names |

An objection about another record (a supplier, a training) and what the guide asks for come below: no sentence of the
document says them. The questions stay as they were fixed when the rehearsal started; only the document is of today.

### Acceptance criteria

- [ ] Each measure shows its declaration, reason, controls and evidence, from the same function as the dossier.
- [ ] An objection to something written there is beside it, with the same number as the marked sentence. If that sentence
  is not there (a control left the framework, evidence came later, or only the assessment cites it), the objection is on the declaration; it is never lost.
- [ ] Every question is answered where it is: "I can show it", "I cannot show it", or a task, by role as before.
- [ ] On a phone the objection comes right after its sentence, and nothing scrolls sideways.
- [ ] A measure whose document cannot be read, or that left the framework, still shows and takes its questions.
- [ ] `GET /audit-rehearsals/{id}/document` answers contributors only, for the sample only, and records no
  `framework.dossier_viewed`: rehearsing is not reading the dossier. It needs no `evidence_export`: nothing leaves.
- [ ] The mark is never colour alone, and it never says that a measure passes or fails (ADR-005).

### Test plan

- Postgres: the document's measures equal the dossier's; roles, another organization, no audit event.
- Unit: where each kind lands, the numbers, the fallback without a document.
- Browser: answering from the margin at 1280 and 375, light and dark, axe.
