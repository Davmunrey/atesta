# Spec: one queue, two shelves and a rehearsal read on the document (2026-12-25)

- Issue: #733. Builds on `console-navigation.md`, `console-unification.md`, `work-plan.md` and `audit-rehearsal.md`.
- Requirement ids: none
- Status: approved. The owner asked for "3 rediseños a la plataforma" on 2026-12-25, compared three working mock-ups and
  chose "Cola + simulacro del Expediente": the home becomes one list of tasks, and the rehearsal is read on the
  document, with the objections in the margin.

## Problem

The menu has more than 20 entries, ordered by kind of record. A person who comes in for half an hour does not think in
records: they want what is next. The home lists the tasks, but the list is lost as soon as they open one of them. After
each task they go back to the home, look for the place they were at, and choose again.

## The three parts

Each part is its own pull request, and the console works after each one.

1. **The queue** (this spec's criteria). Three places instead of one long menu: Queue, Records, Audit.
2. **Records.** One page for the registers, with the state of each, in place of the menu's long list.
3. **The rehearsal on the document.** The auditor's questions sit in the margin of the dossier, next to the sentence they
   object to, and are answered there: "I can show it" or "I am missing it".

Parts 2 and 3 get their criteria here before they are built.

## Part 1: the queue

**The menu has three tabs.** They replace the sections of `console-navigation.md` as the first level; the sections stay
as headings inside them.

| Tab | Holds |
|---|---|
| Queue | What waits for this person, in order, and at its foot Home, My work and Plan |
| Records | Compliance, Risks, People, Organization, and "More records" |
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

**On a phone** the three places are a bar at the bottom. Queue opens the home, which has the whole list; Records and
Audit open the menu on that tab.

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
