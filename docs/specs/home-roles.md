# Spec: the home by role, one measure on its own, and missing evidence (2026-12-24)

- Issues: #618 (home by role), #619 (one measure on its own), #620 (implemented measures without evidence).
- Builds on `rbac.md`, `readiness-cockpit.md`, `home-goals.md` and `guided-work.md`.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one).
  The owner asked for improvements "como si fueras un cliente" on 2026-12-24 and left the choices to Claude.

## Problem

Walking the console as each kind of person showed three gaps. An auditor's main button offered to assess measures, which
they cannot do, and the page asked for a list the API refuses them. A member with one task saw the whole organization's.
A link to one measure landed in a page of up to 14,857 px. And 18 of the 24 measures marked as implemented in the demo had
no evidence, which nobody was told.

## Acceptance criteria

**Home by role (#618)**

| Role | First region | Main button |
| --- | --- | --- |
| Owner, admin | The organization's tasks | The framework's next step |
| Member | Their own measures due or overdue, and the legal clocks of incidents | "Ver mi trabajo" |
| Auditor | What their access is, with a link to the dossier of each framework underway | "Abrir el dossier" |

- [ ] An auditor's home does not ask for `/my-work`.
- [ ] The checklist and the first steps show only to who can do them, an owner or an admin.

**One measure on its own (#619)**
- [ ] `/app/framework?org=…&framework=…&measure=<code>` shows that measure open, with a link to all of them. It can be
  shared and reloaded. A code the framework does not have shows the whole register.
- [ ] Mi trabajo, the home, the search and the assistant link there. `#req-<code>` keeps opening a row in the register.

**Implemented without evidence (#620)**
- [ ] The register filters the measures that apply, are implemented and have no evidence, with their count.
- [ ] The home tells an admin how many each framework has, with a link that opens the register with that filter on.

## Design notes

Evidence belongs to the common control (ADR-011), so a measure has evidence when any of its controls has a piece, or when
its latest assessment cites one. It is a recorded fact: it changes no state and no score, and it does not say that the
evidence is enough (ADR-005). Hiding what a role cannot do is a hint; the API decides.

## Out of scope

- Judging whether the evidence is recent or sufficient.
- An owner for routines: a member still finds them in Mi trabajo (`home-goals.md`).

## Test plan

Database test for the count, the mark, the citation and isolation; unit tests for each role's home, the measure alone and
the filter; one browser test that opens a measure from its link at 1280 and 375 pixels.
