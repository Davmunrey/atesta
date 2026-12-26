# Spec: Public landing and legal pages

- Requirement ids: none yet (owner request, 13/11/2026)
- Status: built: the code is in `main` (2026-12-25; the criteria below were not checked again one by one).
  The site is not published, and its legal pages are drafts until a lawyer reviews them. Approved (the owner delegated design and product decisions on 13/11/2026: "Tú decides
  siempre")
- ADRs: ADR-005 (AI never decides pass/fail), ADR-007 (EU only), ADR-011 (common controls),
  ADR-012 (tenant isolation)
- Depends on: web-shell (static export, i18n, CSP, tokens); scanner-connectors (real product
  views)

## Problem

A security lead or owner of a Spanish SME that sells to the public sector lands on the site. The
page has to show, without explaining, that the product is powerful: one screen with the ENS and
NIS2 position of their organization, built from their own systems. Today the public page is a
placeholder with a sign-in button. Spanish law also requires an aviso legal, the information on
how personal data is processed, and information on cookies before the site goes public.

## Decisions (13/11/2026, delegated by the owner)

| Id | Decision | Reason |
|---|---|---|
| L1 | The landing is product-led: the product views are the argument. No explanatory or trust copy on the landing (read-only access, EU hosting and the AI rules live in the legal pages and in sales material) | Owner direction: "quiero que el producto hable por sí solo" |
| L2 | The first real product screen is the overview with per-framework scores | It runs the whole pipeline (connector, scanner, common controls, framework scores); the evidence pack builds on the same data |
| L3 | The landing is not deployed publicly until every product view on it is rendered from data recorded from the real product against a test tenant | Showing a product that does not exist yet as if it did may be a misleading commercial practice (Ley 3/1991 de Competencia Desleal, art. 5; candidate, to be confirmed by the lawyer review) |
| L4 | Palette A on paper: ink `#141414`, paper `#F4F1EA`, highlighter `#FFE58A` in the product, yellow `#FFD23F` on ink for the closing CTA, stamp blue `#23389A`. Public pages are light only (`color-scheme: light`) | Design canvas version 6; market analysis (yellow is unclaimed in the category) |
| L5 | Typefaces: Newsreader for display, IBM Plex Sans for text and product UI, IBM Plex Mono for codes and hashes. All SIL OFL | Editorial, non-generic display type; Plex is legible at UI sizes |
| L6 | Positioning (owner, 23/11/2026, relayed by the coordinator; #308): one product and one brand, sold as plans and modules. The lead message is the ENS: prepare and keep it without a full-time consultant, for SMEs that sell to the public sector. NIS2, RGPD, LOPDGDD and DORA appear only as "también cubre", by plan. Consultancies get at most one short secondary line, never a second hero. No prices | The ENS is what the first buyers must show to public-sector clients; the other frameworks are add-ons, not separate products |
| L7 | The product moments show only what the console ships (#313): the official text and self-assessment of one ENS measure, the records an auditor asks for, and the dossier ready to sign. The scan across frameworks and the assistant join the page when they ship | L3 applies to each view, not only to the fixture's origin: the web app has no connector flow and the AI module no endpoint yet |

## Acceptance criteria

Visual system

- [ ] Colours come from `src/styles/tokens.css` (L4). No other colour literals in components.
- [ ] The three typefaces (L5) are self-hosted. The browser makes no request to Google Fonts or
      any other third party.
- [ ] Every text and background pair used meets WCAG 2.2 AA (4.5:1 body, 3:1 large text and UI);
      the pairs are listed in a test with their computed ratio. Text never animates below that
      ratio.

Content

- [ ] Sections, in order: header (wordmark, language switcher, "Entrar", "Solicitar acceso");
      hero (one ENS headline per L6, the CTA, the overview screen), then a "también cubre" line
      naming NIS2, RGPD, LOPDGDD and DORA and one short line for consultancies (#308); three product moments (L7), each a headline of at most six words
      next to a product view (the official text and self-assessment of one ENS measure, the
      records an auditor asks for, the dossier ready to sign); closing headline with the CTA; footer
      with the legal links.
- [ ] Copy budget: at most 60 words of marketing copy on the page, product views and footer
      excluded. No subtitles, eyebrow labels, section paragraphs or taglines.
- [ ] No price, no customer logos, no testimonials, and no figures outside the product views.
- [ ] Product views are React components fed by one fixture, `src/content/landing-fixture.json`.
      The fixture has an `origin` field: `illustrative` until L3 is met, then `recorded` with the
      scan id and date of the test-tenant run it was exported from. It holds no customer data.
- [ ] ENS measure codes and names shown in the product views are copied from RD 311/2022,
      anexo II (BOE-A-2022-7191).
- [ ] Main CTA "Solicitar acceso": `mailto:` to the contact address in `src/content/legal-entity.ts`.
      The address is hello@atesta.cloud (owner, 23/11/2026). Any value still marked PENDIENTE
      is a placeholder, and `check-legal` blocks a release while one is left. Secondary:
      "Entrar" (sign-in). No form until a form spec exists.
- [ ] The product name is one message key (`brand.name`). Internal identifiers (`atesta_api`,
      cookie names) do not change with the brand.
- [ ] ES first, EN second (rule 11); `lang` set on `<html>`; the existing locale switcher.

Motion

- [ ] CSS only: keyframes, transitions and scroll-driven animations (`animation-timeline:
      view()` and `scroll()`). No animation library and no animation script, so the CSP hash list
      does not grow.
- [ ] Motion comes from the product itself: score rings fill, counters count, matrix cells mark,
      timeline entries arrive, the export bar completes and the stamp lands. Nothing loops, so
      nothing moves for more than five seconds on its own (WCAG 2.2.2 does not apply).
- [ ] Every element's resting style is its final, readable state. Browsers without scroll-driven
      animations show the page complete and static.
- [ ] Only `transform`, `translate`, `scale`, `opacity`, `stroke-dashoffset` and registered
      custom properties are animated. CLS under 0.1; the hero headline is the LCP element and
      paints without waiting for any animation (LCP under 2.5 s on the CI e2e profile).
- [ ] `prefers-reduced-motion: reduce` stops every animation and transition.
- [ ] Motion tokens in `tokens.css`: ease-out `cubic-bezier(.215, .61, .355, 1)`; 200 ms for
      hover, 700 to 1400 ms for entrances; entrance distance 24 to 28 px.

Amendment A1: brand identity and a fuller page (#323). Status: **accepted (owner, 23/11/2026).**
The owner asked on 23/11/2026 for a confident, recognisable brand at the level of the large
compliance players, original rather than copied. A1 replaces the 60-word copy budget and the section
list above; every other criterion stays.

- [ ] Copy budget: at most 200 words of marketing copy on the page, product views and footer
      excluded (unit test). Claims honesty is unchanged: no "certificado", no "cumple", no logos
      of customers, testimonials or figures other than facts of the product or the law (73
      measures in RD 311/2022, anexo II).
- [ ] Sections, in order:
      1. the hero (ENS headline, the request, the overview);
      2. the problem;
      3. how it works, in four steps. "Conecta tus sistemas" carries a visible "Próximamente" tag
         and no product view until the connect flow ships (#221; owner, 23/11/2026);
      4. the three product moments (L7);
      5. the frameworks it covers, the ENS first and the rest "según el plan";
      6. one line for consultancies;
      7. the closing request.
- [ ] Brand system:
      - **Mark:** an original seal, an ink ring around three ledger lines with the middle one on
        the highlighter, as SVG in the repository.
      - **Lockup:** the mark beside the live wordmark.
      - **Motif:** the highlighter stroke, used on one phrase of the hero headline, on the lead figure
        of the hero's overview, on the section dividers and as the tab of every product frame.
      - **Layout:** from 80rem the hero is one viewport, the headline left and the overview right,
        running past the fold; "how it works" sits on a full-bleed ink band.
      - DESIGN.md records it.
- [ ] Every product view is labelled "Datos de ejemplo" / "Sample data" while the fixture's
      origin is `illustrative`.

Amendment A2: scrollytelling (#356). Status: **accepted** (owner direction, 23/11/2026; the
constraints below were agreed with the coordinator the same day). It refines A1's sections 3 and 4.

**Pinned "how it works"**
- [ ] **Desktop (64rem and up, motion allowed):** the four steps scroll on the left while one
      sticky product frame on the right shows the state of the step in view, with an index
      counter ("02 / 04") and a thin progress bar. States crossfade.
- [ ] **Stages:** the stages are the product moments (L7), so the moments no longer have sections
      of their own. Connect has no product view, only its "Próximamente" state.
- [ ] **Phones and reduced motion:** the section is not pinned; each step is followed by its own
      static frame. The sticky frame is hidden from assistive technology, because the steps carry
      the meaning.

**Year of ENS and reveals**
- [ ] **Timeline:** "Un año de ENS" walks through a year of sample data (scope, assessment,
      quarterly access review, an incident with its notification clock, training, the auditor's
      dossier), labelled "Datos de ejemplo".
- [ ] **Reveals:** headlines and figures reveal with CSS scroll-driven animations (`animation-timeline:
      view()`) inside `@supports`; without support the page is complete and static.
- [ ] **Count-up:** the hero figures count up once and settle on the fixture's numbers; the
      document holds the final numbers.

**Marquee**
- [ ] **Controls:** the frameworks strip may run as a slow marquee only with a visible pause/play
      button (WCAG 2.2.2). It pauses on hover and focus and is stopped under reduced motion.
- [ ] **The one exception:** it is the single documented exception to "nothing moves for more than
      five seconds".

**Limits and checks**
- [ ] **Limits:** no scroll-jacking, no smooth-scroll or animation library, and no inline script or
      style (0 CSP hashes); bundled component JS (IntersectionObserver) is allowed.
- [ ] **Motion e2e:** the no-motion-after-5-seconds check excludes scroll timelines and the
      marquee, and each pinned stage is verified at fixed scroll positions.
- [ ] **Accessibility and performance e2e:** axe runs at 375, 1280 and 1440 px; CLS stays under
      0.1 and LCP is measured.

Amendment A3: the public site (#371 and following). Status: **accepted** (owner, 23/11/2026,
relayed by the coordinator). Research and direction: phase 1 and 2 notes kept outside the
repository (four reference sites rendered and measured; techniques mapped to original uses).

**Pages and chrome**
- [ ] **Pages:** the public site has the landing plus `/producto`, `/ens`, `/seguridad` and
      `/consultoras`, alongside the existing docs, legal, invitation, training and 404 pages.
- [ ] **Header:** every public page shares one header with menus (Producto, Docs; links for ENS,
      Seguridad and Consultoras once those pages exist).
- [ ] **Footer and transitions:** one full-map footer, and cross-document View Transitions with a
      plain-load fallback.

**Word budgets** (product views, official citations and legal texts excluded)
- [ ] `/`: 260 words.
- [ ] `/producto`: 450 words.
- [ ] `/ens`: 500 words.
- [ ] `/seguridad`: 400 words.
- [ ] `/consultoras`: 250 words.

**Honest proof** (owner, 23/11/2026)
- [ ] **No invented proof:** no famous-company logos, testimonials or invented figures.
- [ ] **Example data:** fictitious example companies are labelled "Datos de ejemplo".
- [ ] **Integrations:** Microsoft 365 and Google Workspace appear as "se conecta con", tagged
      "Próximamente", as names unless the vendor's logo guidelines are read and cited.
- [ ] **Proof strip:** it states only facts true at publish time:
      - 73 medidas con el texto oficial del BOE;
      - evidencias revisadas por el equipo de Atesta;
      - diseñado para alojarse en España (eu-south-2) until hosting is live;
      - solo lectura en tus sistemas;
      - ninguna IA decide si cumples.
- [ ] **No person's name on public pages:** the in-app reviewer display is unchanged.
- [ ] **Customer logos:** the section renders only from a data file whose every entry carries a
      written-permission reference. It starts empty, and `test_claims` enforces the reference.

**Motion and budgets**
- [ ] **CSS first:** CSS scroll-driven animations and View Transitions come before any library.
- [ ] **Libraries:** at most one motion library (Motion, MIT), pinned and older than 7 days.
      Budget: 90 KB gzip of extra JS on the landing, 30 KB on other public pages.
- [ ] **No smooth scroll:** no smooth-scroll library.
- [ ] **Unchanged:** every A1/A2 rule (light only, 0 CSP hashes, WCAG 2.2 AA with axe at 375, 1280
      and 1440 px, pause controls, CLS 0, LCP regression at most 10%, e2e at fixed scroll positions,
      the bottom-right corner free for the assistant).

A3, landing (#373):

**Hero**
- [ ] **Hero tabs:** the overview frame has tabs (Resumen, Autoevaluar, Rutinas, Incidente,
      Dossier) that switch on click or arrow keys, with no auto-advance.
- [ ] **Proof and integrations:** the proof strip and "Se conecta con" (Microsoft 365, Google
      Workspace, each "Próximamente", as names) follow the hero.

**Steps and frameworks**
- [ ] **Five steps:** the pinned steps are connect (Próximamente), assess, routines, incident and
      dossier.
- [ ] **Incident stage:** it shows a deadline whose progress bar fills once (no ticking clock)
      and a timestamped log.
- [ ] **Ring diagram:** "Una evidencia, muchos marcos" is an original SVG ring diagram with a text
      equivalent, revealed by a mask wipe.

**Motion**
- [ ] **No overshoot:** figures never overshoot their real value; the distribution bar settles on
      the spring token.

A3, /producto and /ens (#377):

**/producto**
- [ ] **One section per capability:** self-assessment, routines, incidents, dossier, assistant,
      and API and MCP, at the anchors the menus use (`#autoevaluacion`, `#rutinas`,
      `#incidentes`, `#dossier`, `#asistente`, `#api`).
- [ ] **Product views:** each section has a product view labelled "Datos de ejemplo".
      - The assistant view quotes reviewed expected evidence from the ENS pack, with its guide
        citation, and a test keeps it equal to the catalog.
      - The API view shows only real routes and MCP tool names.
- [ ] **Signature:** each view rises once as it enters, on a view timeline inside `@supports`,
      and is static under reduced motion.

**/ens**
- [ ] **What it is:** a lead on the ENS (Real Decreto 311/2022), its three categories and how the
      category follows from the highest level of the five dimensions.
- [ ] **Category chooser:** the assistant's own category flow, inline, with its citations. It loads
      the same static index, and an error leaves the rest of the page usable.
- [ ] **The 73 measures:** grouped by the official group titles.
      - Each row shows the code, the Spanish title (`lang="es"`), the official basis (category or
        dimensions) and the rule for BÁSICA/BAJO, MEDIA/MEDIO and ALTA/ALTO, verbatim.
      - Each code links to its BOE source.
      - All of it is read from `catalog/frameworks/ens_rd311_2022` at build time (rule 10), and a
        test checks the page renders all 73.
- [ ] **Narrow screens:** each group's table scrolls inside a focusable, labelled region; the page
      itself never overflows at 375 px.

**Site map**
- [ ] **Flags on:** `PAGES.producto` and `PAGES.ens` are on. The header and footer link to both
      pages, and the e2e public-pages sweep covers them.

A3, /seguridad and /consultoras (#381):

**/seguridad**
- [ ] **Not live yet:** the page says plainly that hosting is not live. The region reads
      "diseñada para desplegarse en AWS eu-south-2 (Aragón)" (owner, 23/11/2026).
- [ ] **What Atesta can touch:** a plain diagram with a text equivalent.
      - Your systems (Microsoft 365 and Google Workspace, both "Próximamente") go, read only, to
        one isolated scan container, then to Atesta.
      - No write path exists.
- [ ] **Residency:** the ADR-007 exceptions are named: sign-in email from Paris (EU), and
      CloudFront transit, encrypted and never stored.
- [ ] **Stored and never stored:** as SECURITY.md "Data handling" lists them. Retention is
      "published before the first customer".
- [ ] **How each rule holds:** read-only grants checked before every scan; Postgres RLS that
      returns nothing without a tenant; secrets scrubbed from logs; append-only audit events; no
      AI decides (ADR-005, a design rule).
- [ ] **No overclaiming:** no certification, pentest result or figure Atesta does not have.
      Statements about AWS name AWS as their subject.

**/consultoras**
- [ ] **One sign-in, many clients:** each client is an isolated organization, and an external
      auditor's access carries an expiry date (rbac spec).
- [ ] **Portfolio view:** a sample portfolio labelled "Datos de ejemplo", using the console's own
      column names. Its rows rise one after another on a view timeline, and are static under
      reduced motion.
- [ ] **No partner or customer claims.**

**Site map**
- [ ] **Flags on:** `PAGES.seguridad` and `PAGES.consultoras` are on, and the e2e sweep covers
      both.

A3, existing subpages (#384):

- [ ] **Index:** docs and legal pages share a compact hairline "En esta página" index (44 px rows),
      sticky below the header from 64rem.
- [ ] **Code blocks:** docs code blocks are ink blocks in mono. The MCP configuration has a
      visible copy button whose result, success or failure, is announced in a status region
      (modern-web-guidance copy-button, React fallback since Invoker Commands are not Baseline
      Widely available).
- [ ] **Single-message pages:** `/invite`, `/training`, `/unsubscribe` and the 404 show their
      message in a centred card with the seal.
- [ ] **404:** it says what may have happened, links home, to Producto and to ENS, and opens the
      assistant from a button in the card.

Amendment A4: one story, told once (#393). Status: **accepted** (owner, 24/11/2026, relayed by
the coordinator: scope "rehacer estructura", tone "directo y sobrio", both truthfulness fixes). An
impeccable critique found the landing repeated itself and read as generated copy. A4 replaces A1's
section list, A2's year timeline, stage counter and marquee, and A3's hero tabs, landing proof strip
and ring diagram. Every other criterion stays.

**Sections, in order**
- [ ] **Hero:** the ENS headline (at most 5rem), one line on what Atesta does, the request and "Ver
      cómo funciona". Below it, the one view only Atesta can show: one ENS measure as a paper
      document and the self-assessment beside it.
      - The document is the catalog's own text (rule 10): code, title, annex section, a contiguous
        excerpt of `official_text_es` with one clause highlighted, and a link to its BOE source.
        It is official text, so it is not labelled as sample data.
      - The self-assessment beside it uses the console's own fields (proposal for the level,
        applicability, implementation, notes) and one expected-evidence item from the reviewed
        guide with its citation. It carries the page's single "Datos de ejemplo" label in the hero.
      - No tab bar, no KPI grid and no badge row in the hero.
      - **One idiom** (owner, 24/11/2026): the measure is the console's requirement row, same
        structure, classes and labels, as a shared measure sheet (DESIGN.md). `/producto` shows the
        same sheet. No one-off styles; the mapping table below is a shared component too.
- [ ] **The problem:** one heading and one statement.
- [ ] **How it works** (ink band): assess, records, incidents, dossier, then connect, which comes
      last and keeps its "Próximamente" tag. Assess shows the overview; the others show their
      moment (L7). Connect has no frame. One "Datos de ejemplo" notice for the section, not one
      per frame. With motion on wide screens the frame pins beside the steps, with no counter
      and no progress bar; otherwise each step sits on its own row with its frame beside or
      below it, never in narrow columns.
- [ ] **Other frameworks:** one heading, one statement and one mapping table: one common control
      and the ENS measure, NIS2, RGPD and DORA requirements it answers. Rows are read at build
      time from `catalog/frameworks/*/mappings.yaml`, signed mappings only (`reviewed_by`
      present); the reviewer's name is never shown. The other frameworks are "módulos aparte";
      no plan or price wording. One line and a link for consultancies.
- [ ] **The close** (ink band): says what happens after writing to us, with the `mailto:` request.
      A visible seam separates it from the ink footer.

**Removed, and why**
- [ ] **Hero tabs, "Un año de ENS" and the frameworks marquee:** they repeated the steps.
- [ ] **The proof strip under the hero:** it stays in the footer only, once per page.
- [ ] **"Se conecta con" under the hero:** the connect step already says it.
- [ ] **The ring diagram:** concentric rings implied that frameworks nest inside each other.
- [ ] **The stage counter and progress bar:** the highlighted step title already says where you are.

**Copy**
- [ ] **Tone:** direct and sober. Each line states a task or a fact a security lead or an IT
      consultant would say. No aphorisms, puns, triads or taglines.
- [ ] **Jargon:** "eu-south-2", "MCP", "control común" and "rutinas" are explained in place or not used.
      "Rutinas" is not used: the term is "registros periódicos" across the site and the console (#423).
- [ ] **Banned:** a unit test keeps the replaced lines out of both message files (for example "El
      ENS no cabe en una hoja de cálculo", "Tu próxima auditoría, preparada.", "Míralo con tus
      propias medidas.", "Lo que Atesta puede tocar", "Sin fuente, no hay respuesta", "Según el
      plan").
- [ ] **Subpages:** the same pass applies to the hero title and line of `/producto`, `/ens`,
      `/seguridad` and `/consultoras`; their structure does not change.

**Truthfulness**
- [ ] **Proof strip:** "Guías de evidencia revisadas por el equipo de Atesta". The team reviewed the
      expected-evidence guides, not customer evidence.
- [ ] **Incident example:** the ENS duty, not NIS2. RD 311/2022, art. 33.7: private-sector
      organizations that provide services to public entities notify INCIBE-CERT of the incidents
      that affect them, and INCIBE-CERT informs the CCN-CERT
      (https://www.boe.es/buscar/act.php?id=BOE-A-2022-7191#a3-5, checked 24/11/2026 through the
      BOE open-data API). The RD sets no deadline in hours, so the example shows the incident record
      and its notes with no clock. The incident feature itself does not change.

**Craft**
- [ ] **Wrapping:** on public pages, words never break inside a word that could move to the next
      line (`overflow-wrap: break-word`). The console keeps `anywhere`, which lets long unbroken
      names shrink their grid cell. Paragraphs use `text-wrap: pretty`.
- [ ] **Figures:** KPI suffixes are small through their own class, never by shrinking the figure.
      Bars and figures use a non-overshooting ease; the overshooting spring token is removed.
- [ ] **Assistant launcher:** visible on ink and on paper. On phones it is compact and, where scroll
      timelines and motion are available, it stays faded until the hero has scrolled away. It never leaves the tab order, and focus
      always shows it.

**Unchanged budgets:** light only, 0 CSP hashes, WCAG 2.2 AA with axe at 375, 1280 and 1440 px,
reduced motion respected, the bottom-right corner free for the assistant, at most 260 words of
landing copy, and the motion library budget.

Amendment A5: no proof strip (#418). Status: **accepted** (owner, 24/11/2026, relayed by the
coordinator: "Me sobra la parte de abajo esta", on a screenshot of the footer strip). It
supersedes A3's proof-strip item and A4's proof-strip lines.
- [ ] **Removed:** no public page shows the proof strip; the component, its styles and its
      `public.proof` messages are deleted.
- [ ] **Facts kept in place:** the BOE text stays on the landing and /ens; read-only access, hosting
      and "no AI decides" stay on /seguridad.

Amendment A6: a scroll story told by the 73 measures (#588). Status: **accepted** (owner,
24/12/2026: "Rediseño completo de la landing, scrollytelling, historia, venta con neuro marketing",
then "Me encanta" on the preview). It replaces A4's section list and hero, L4's paper palette and
L5's display face on public pages, and A3's 260-word budget for the landing. The honesty rules
(L3, A3 "Honest proof", A5) and every accessibility and privacy criterion stay.

**The story: seven scenes, one set of objects**
- [ ] **The 73 tiles:** one tile per ENS measure, from the catalog. The same tiles go through all
      the scenes: loose (hero), out of the way (tender), in their three official groups (order),
      filtered by category (category), one opened (measure), coloured by state (progress) and
      gathered (dossier).
- [ ] **Tender:** quotes RD 311/2022, art. 2.3, in marked fragments of the text stored in
      `src/content/ens-article-2.json`, fetched from the BOE open-data API on 24/12/2026.
- [ ] **Category:** the visitor picks BÁSICA, MEDIA or ALTA and sees the most measures that can
      apply, counted from the official selection tables (52, 68 and 73) and labelled as a maximum.
      The choice goes into the subject of the access email and nowhere else.
- [ ] **Measure:** the official text beside the sample self-assessment (L7).
- [ ] **Progress:** a sample record whose counts add up to 73, labelled "Datos de ejemplo".
- [ ] **After the story:** the audit cycle (art. 31.1, at least every two years), the framework
      mapping table (A4), seven questions, and the close. The
      cost question gives no price (owner's decision, L6); it states the 14-day trial and the
      read-only access after it (operator-portal spec, owner answer 1).

**Persuasion without deception**
- [ ] **Used:** a concrete loss (the tender's deadline), a choice the visitor makes, visible progress,
      and answers to the usual objections before the request.
- [ ] **Not used:** testimonials, logos, invented figures, countdowns, scarcity, or a price.
- [ ] **Said on the page:** Atesta does not certify; connections are "Próximamente"; most mappings
      are drafts pending an ENS specialist's review; the product is not open to the public yet.
- [ ] **Copy budget:** at most 630 words, product views excluded (unit test).

**Motion**
- [ ] **Scroll drives it:** a sticky stage follows the page's own scroll. No scroll-jacking, no
      animation library, and no inline script or style (0 CSP hashes). The loop stops when the tiles
      have settled, and the stage says so (`data-moving`), so that checks measure it at rest (#651).
- [ ] **Still version:** reduced motion, no scripting, or a viewport under 30rem tall gets every
      scene as a static figure with the same content.
- [ ] **Assistive technology:** the stage is hidden from it; the scenes' text carries the meaning.
- [ ] **Assistant launcher:** on phones it waits until the story has scrolled away (it replaces A4's
      "until the hero").

**Look**
- [ ] **Palette:** public pages take the console's neutral palette, light only. Yellow stays the one
      brand colour: the highlighter, and the request on ink. On light ground the request is ink.
- [ ] **Two voices:** Atesta speaks in IBM Plex Sans (`--font-display`); the law's own words are set
      in Newsreader (`--font-law`). The wordmark stays in Newsreader.
- [ ] **Subpages:** `/producto`, `/ens`, `/seguridad` and `/consultoras` take the palette and the
      type; their structure does not change.

Amendment A7: the whole product, who it is for, and a self-diagnosis (#685, #686). Status:
**accepted** (owner, 25/12/2026: "La landing está preparada para vender como lo están las
rivales?"; on product and design, "Adelante con todo, tú siempre decides"). A6's story, look and
honesty rules stay.

**The registers beyond the ENS (#685)**
- [ ] After the audit cycle, one section shows six registers that are in `main`: risks, suppliers,
      internal audits, continuity, governance and the monthly report. Each is a product view (L7)
      with the console's own column names, states and sentences, read from the console's messages,
      over sample data. The section says "Datos de ejemplo" once.
- [ ] They are tabs: one row that scrolls on a phone, a column on a desktop. Selection follows focus
      with the arrow keys, Home and End. Without scripting the first view and every title are there.
- [ ] The section names the other registers, the plan of tasks and the audit rehearsal in a line, and
      the seven frameworks as drafts.
- [ ] A piece that is not in `main` is not shown or announced.

**Why Atesta (#685)**
- [ ] One section with a row for a company, a consultancy and an auditor: their situation, what they
      get, and the fact behind it. It takes the consultancies line out of the frameworks section.
- [ ] No comparison with a named product, no superlative, no invented figure.
- [ ] The questions add one about bringing an existing spreadsheet.

**Self-diagnosis, `/diagnostico` (#686)**
- [ ] The five questions of the pack's `scope_guide` (CCN-STIC 803), the same component and
      citations as the assistant and `/ens`, with the scale of harm beside them.
- [ ] The answers give one level per dimension. A measure whose basis is the category reads its rule
      at the category; one whose basis names dimensions reads it at the highest of those. It is the
      rule of `atesta_core.applicability.propose`, so the page and the console propose the same list.
- [ ] The result is the count, the category and the measures under their official groups, with the
      official title, a link to the BOE and the rule of the table ("aplica", "+ R1"). It can be copied
      as tab-separated text for a spreadsheet, and the access request carries the category.
- [ ] It says that it is orientative and that risks, assets or a profile can change the list. The
      page never says that the ENS applies to the visitor (that needs a legal reading).
- [ ] Nothing is stored or sent, and no account or email is asked for. `/ens` hands its five answers over
      in the URL fragment, which the browser does not send, so nobody answers twice. The page clears
      the fragment once it is read: no history, shared link or reload keeps the answers.
- [ ] The hero's "Ver cuáles me tocan", the category scene's "No sé mi categoría", the close and
      the site's menu lead there. `/ens` keeps its five questions and links to it.

**Copy budget:** the landing has at most 900 words, product views excluded; `/diagnostico` has 200.

Amendment A8: a home for the whole product, the ENS story on its own page and a page per framework
(#706, #707, #708). Status: **accepted** (owner, 25/12/2026: "En la landing vendes ENS, pero quizás toque
modificar todo al ser ahora GRC?", and "Dale dale" to the proposal). A6's look, motion and honesty rules stay.

**The home (#706)**
- [x] The story is an audit rehearsal (`audit-rehearsal.md`) in six scenes: hero, sample, question, answer, repeat,
      frameworks. Eighty sheets carry real requirement codes of five frameworks; ten of them are the sample.
- [x] The sample is the one that `atesta_core.rehearsal.draw` gives for the fixture's seed over the ENS measures of category MEDIA; a test checks it. The questions and answers use the console's own messages.
- [x] It says that a rehearsal does not predict the audit's result, uses no AI and gives no grade, and that the
      requests of an official guide exist only for the ENS.
- [x] The last scene lights up the requirements mapped to one common control. Those mappings are drafts and the scene
      says so. This replaces A4's table of signed mappings on the home.
- [x] Then one row per framework with a link to its page, the registers (A7) with three more (plan, policies, privacy),
      why Atesta, the questions and the close.

**/ens (#706)**
- [x] It opens with A6's story, whole: the same seven scenes, texts and still version, and the request keeps carrying the
      category. The audit cycle (art. 31.1) follows it. A3's categories, questions and list stay.

**A page per framework, `/marcos/<slug>` (#707)**
- [x] ISO 27001, NIS2, DORA and the GDPR. One component: the slug, the pack and the related packs are content
      (`content/frameworks.json`), the requirements come from the pack at build time (rules 9 and 10).
- [x] Each page has: what Atesta does for it (only what is in `main`), the requirements under their groups, what one
      record shares with the other frameworks, and the pack's own scope and limits.
- [x] Each says that the framework is a draft, and that its rehearsal raises objections to the records and has no
      requests from an official guide. The ISO page says that it holds no text of the standard.
- [x] The header has a "Normas" menu with the five and the self-diagnosis; the footer lists the same.

**/consultoras (#708)**
- [x] Several clients and any framework, the sample portfolio (A3), and a sample report cover with the consultancy's
      name and logo beside the Atesta name (`consultancy-brand.md`), with where they appear and who can remove them.

**Copy budget:** the home 1,100 words, product views excluded; `/ens` 800; each framework page 200 of its own; `/consultoras` 300.

Amendment A9: the whole site map (#711, #712, #713, #714, #722). Status: **accepted** (owner, 25/12/2026: "en la landing,
todas las páginas a poner, sitemap, absolutamente todo lo necesario"; what the pages say follows the specs they name).

- [x] **`/producto` (#711):** every module in `main`, in five chapters, each with its product view and sample data. A
      register takes its name and its line from the home's (A7). The Producto menu links the main ones.
- [x] **`/simulacro` (#712):** how the sample is drawn, what is objected to, the answers and what a rehearsal never does,
      as `audit-rehearsal.md` states them.
- [x] **Try one (#722):** `/simulacro` lets a visitor answer the sample company's four questions. What is missing becomes a
      task, in the console's own words. The answers stay in the page: nothing is stored or sent, and there is no score.
- [x] **`/auditores` (#712):** what the external auditor's role reads, asks and cannot do (`rbac.md`, `auditor-questions.md`).
- [x] **`/contacto` (#713):** four reasons, each with its mailbox: see Atesta, already a customer, a security flaw, my
      personal data. It says what the staff console does not show (ADR-017). Customers are
      told a reply takes 1 working day, Monday to Friday, Spanish time (owner, 25/12/2026); no other reason promises a time.
      The mailboxes must work before the page is public.
- [x] **`/ayuda` (#713):** seven topics at stable anchors (`empezar`, `personas`, `medidas`, `evidencias`, `auditor`, `prueba`,
      `salir`), so the console can link to them. Only what the product does today.
- [x] **Found and named (#714):** each page has its own title, description and canonical address; the title follows the
      language chosen. `sitemap.xml` and `robots.txt` are generated from `content/pages.json`. A page opened from a private
      link is `noindex`, and `robots.txt` does not block it, because a search engine must open it to read that.
- [ ] **Waiting for the owner:** prices, who is behind Atesta, the data processing agreement with its sub-processors, the
      service status page and customer cases. None is linked or announced until it exists.
- **Not planned:** a blog with nobody to write it, comparisons with competitors, and a page per integration before the
  connectors work.
- **Limit:** both languages share one address, so a search engine reads the Spanish one.

**Copy budget:** `/producto` 550 words.

Amendment A10: ISO 27001 and SOC 2 for whoever arrives without the ENS (#821). Status: **built** under the owner's
delegation of product decisions (24/12/2026: "Adelante con todo, tú siempre decides"). The home still opens with the
rehearsal of A8 and its ENS sample, because only the ENS has an official evidence guide in the catalog.

- [x] The menu, the footer, the home's list and its last scene go in the order of `content/frameworks.json`: ISO 27001,
      SOC 2, the ENS, NIS2, DORA and the GDPR. The home keeps 80 sheets, now of six frameworks.
- [x] **`/frameworks/soc-2`:** the component of A8 over the pack `soc2`. It says that the report is an independent
      auditor's (CPA), that a Type 2 covers a period, and that the pack is a draft without the text of the criteria.
- [x] **`/frameworks/<slug>/self-check`:** for each framework that lists requirement codes under `check` in that file; today,
      twelve of ISO 27001. Each question is the pack's own title and the evidence its own guide ends with, so no word of
      the standard is shown (rule 10, `reference-packs.md`). The answers are the rehearsal's: "I can show it" or "I cannot
      show it".
- [x] The result is the list of what is missing, to copy into a spreadsheet. No score, no percentage, no "ready". It says
      how many references it leaves out, that the guides await qualified review and that nothing is sent. Nothing is stored.
- [x] The sample rehearsal of `/audit-rehearsal` (A9, #722) is of ISO 27001, and the ISO page shows it too. Each question sits on a
      requirement mapped to the common control of the register it comes from.
- **Copy budget:** the self-check 200 words.

Amendment A11: less empty space, and pages that answer what people search for (#822). Status: **built** at the owner's
request (25/12/2026: "Prepárate a mejorar la presencia y la optimización de la web", and of the desktop pages, "Hay como
mucho hueco vacío no?").

- [x] **Space:** every public page takes the space between sections from one value, `--section-space` (4 rem at most, from
      7.5). Headings with short copy sit beside it, over content that takes the whole width; a question and its two answers
      share a line on a desktop. In the home's story the sample stands between the copy and the pile, and the card and the
      sample's sheets take the width they have.
- [x] **Nothing over anything** (the owner, 25/12/2026: "En los primeros tramos de scrolling se solapa todo"), in the stories
      of `/` and `/ens`. The first two scenes' copy shows once the sheets have made room, and the first holds at the top
      until the next scene. Loose sheets keep to their own cell, the pile is laid in courses, and both start under the
      measured copy. A link to the first scene stops where its copy is at rest. Sheets may still cross each other while
      they fall. `landing.spec.ts` reads the text against the sheets all along the scroll, at four sizes.
- [x] **Evidence beside each requirement:** `/frameworks/<slug>` shows the evidence the pack's own guide ends with, for every
      requirement of a pack that has guides (ISO 27001 and SOC 2 today). Our own words, marked as awaiting qualified review;
      never the standard's text (rule 10). A pack without guides keeps its list.
- [x] **`/frameworks`:** the six side by side: who each applies to, who checks it, what you get, its count and its official
      source, then where to start by what you are asked for. It says that it is a summary and not legal advice. The ENS row
      follows RD 311/2022, art. 38.1. It shows no count of requirements shared between frameworks while the mappings
      await review.
- [x] **Named in plain words:** the home says that Grulla is compliance software, in its title, its description and its first
      sentence. Titles name what the page answers.
- [x] **Breadcrumbs** on `/frameworks`, the pages under it and `/ens-check`, with the same steps as `BreadcrumbList` data. `/ens` opens
      with its story and shows none, so it declares none.
- [x] The ISO 27001 self-check has its own picture for a shared link, and the site an icon for a phone's home screen.
- **Not done, on purpose:** `llms.txt` or special markup for AI answers (Google's guide on AI features asks for neither: it
  asks for original content that is easy to find), a page per control written to rank, and `FAQPage` data.
- **Copy budget:** `/frameworks` 450 words.

Amendment A12: the home's story moves in every direction (#868). Status: **built** at the owner's request (26/12/2026: "La
landing es de scrollyteling vertical pero estaria bien dinamismo en todlos los angulos no?").

The reader still scrolls down, with the browser's own scroll. What moves on the stage changes direction, and each movement
tells its part of the story:

- [x] **From several sides:** the sheets arrive from the right, above and below on a desktop, and from the sides and below on a
      phone, turning in the air. None crosses the copy.
- [x] **Turned over:** a sheet of the sample turns over when it is drawn, when it is answered and when the answer changes, one
      after another. It changes its face edge on, so its code never reads backwards.
- [x] **Zoom in:** the card with the auditor's question opens out of the sheet that is asked about.
- [x] **Sideways:** the question, the answer and the repeat pass like a film, from right to left. A scene's copy and its card
      share one offset, so they never cross, and the ten sheets stay where they are: it is the same sample.
      Copy taller than a short phone's half goes up with the scroll before it leaves, so its last line is read.
- [x] **Zoom out:** the last card draws back and the sheets of the six frameworks come in from the edges to their map.
- [x] **At rest nothing leans:** every sheet and card lies flat when its scene is in place.
- [x] Nothing crosses the copy, no card crosses another and the page never scrolls sideways, all along the scroll
      (`landing.spec.ts`). Only transform and opacity move. The still version is the same as before.
- `/ens` shares the engine: its sheets also arrive from several sides and turn in the air. Its scenes stay as they were.

Legal pages (Spanish is the binding version)

- [ ] Until the owner supplies the identity and a lawyer reviews the texts, both pages open with a
      visible draft notice, mark every clause as a draft pending legal review, and show the
      PENDIENTE placeholders of `src/content/legal-entity.ts`; no identity data is invented and no
      clause reads as final (owner, 23/11/2026; #316). `check-legal` blocks a release meanwhile.

- [ ] `/aviso-legal` shows the information in LSSI art. 10.1 a), b), e) and g): name or company
      name, address, email and another direct contact channel, registry details (if a company),
      NIF, codes of conduct (none). 10.1 f) does not apply while no price is shown.
- [ ] `/privacidad` gives the information in RGPD art. 13.1 and 13.2 for each processing:
      controller and contact; DPO (only if appointed); purposes and legal basis; legitimate
      interests where art. 6.1 f) is the basis; recipients (processors such as AWS in
      eu-south-2); international transfers (none intended outside the EU/EEA; state the
      safeguards if a processor's contract allows one); retention; rights under arts. 15 to 22;
      complaint to the AEPD; whether giving the data is required; automated decisions (none:
      ADR-005). The first layer next to any data collection follows LOPDGDD art. 11.2.
- [ ] `/cookies` lists every cookie the site and app set, with purpose and duration: the
      language preference (chosen by the user) and the sign-in session cookies (strictly
      necessary). Both are exempt from consent under LSSI art. 22.2 as read by the AEPD guide
      (May 2024, "cookies de preferencias o personalización" chosen by the user, and cookies
      needed to provide a service the user requested). With no analytics or third-party
      cookies there is no consent banner. Adding any non-exempt cookie requires this spec to
      change first.

Release gates (for the deploy job, not CI, so drafts can merge; by hand until #788)

- [ ] `pnpm check-legal` fails while any field of the legal identity file (name, NIF, address,
      registry, email) is empty.
- [ ] `pnpm check-landing` fails while the landing fixture's `origin` is not `recorded` (L3).
- [ ] The legal texts are reviewed by a lawyer before the site is public. This spec does not
      replace legal advice.

### Release gate input contract

`pnpm check-legal` reads the named `legalEntity` export from
`src/content/legal-entity.ts`. It must be an object with non-blank string fields `name`,
`nif`, `address`, `registry` and `email`. `pnpm check-landing` reads
`src/content/landing-fixture.json`: `origin` must equal `recorded`, `scan_id` must be a
UUID and `scan_date` a real calendar date in `YYYY-MM-DD` form. These metadata checks
do not authenticate the recorded run or replace the lawyer's review.

Both commands accept one optional input file path for isolated verification. Defaults resolve
relative to the web package, regardless of the caller's working directory. Missing, unreadable,
malformed or incomplete input exits with code 1 and field names only, never the input values.
Unexpected arguments also fail closed. Run both commands before uploading a public release;
keep them separate from `build` and CI so drafts can still merge. The deploy workflow does not run
them yet (#788).
Until the landing implementation supplies these files, both gates intentionally block release.

## Out of scope

- Terms of service and the processor agreement (DPA, RGPD art. 28) for customers: separate
  documents, needed before the first contract.
- A trust or security page (read-only access, EU hosting, AI rules): separate spec if sales
  needs one.
- Contact form, newsletter, analytics, blog, pricing page.
- Trademark clearance of the product name (see the trademark report).

## Design notes

Design canvas: the owner's Claude design artifact, boards "Landing · el producto" (version 6),
"Paletas" and "Legal". Earlier directions were rejected by the owner on 13/11/2026: a dark SaaS
landing with bento grid, marquee and trust claims ("AI slop"), then an "expediente" page built on
stamps and trust claims ("no quiero dar explicaciones").

Tokens (L4; WCAG ratios computed 13/11/2026):

| Pair | Ratio |
|---|---|
| ink `#141414` on paper `#F4F1EA` | 16.33:1 |
| muted `#55514A` on paper | 6.99:1 |
| muted on white | 7.89:1 |
| ok `#1A6B43` on `#E4F3E8` | 5.66:1 |
| bad `#A3241C` on `#FBE8E5` | 6.29:1 |
| not evaluated `#55514A` on `#EEEBE4` | 6.63:1 |
| ink on highlighter `#FFE58A` | 14.76:1 |
| yellow `#FFD23F` on ink | 12.76:1 |
| stamp `#23389A` on paper | 8.85:1 |

Motion references (owner request, 13/11/2026: "efecto wow" like Clay, Vanta, Revolut, Nike and
Apple). Measured on 13/11/2026 with headless Chromium at 1440 x 900, by sampling computed styles
while scrolling. These are techniques to borrow, not designs to copy:

| Site | Stack | Measured | Taken for Atestas |
|---|---|---|---|
| clay.com | Webflow, GSAP + ScrollTrigger, 10 videos, 5 sticky elements | `cubic-bezier(.215, .61, .355, 1)` at 0.3 s; continuous logo marquee; scroll-scrubbed scale | Ease-out token; scroll-scrubbed scale of the overview screen |
| vanta.com | Webflow, GSAP + ScrollTrigger | Cards rise 24 px with opacity 0 to 1; real product UI fragments | 24 px entrance; real product UI as the argument |
| apple.com/es | No animation library | `cubic-bezier(.4, 0, .6, 1)` at 0.32 s; one product per screen | One product view per section, generous whitespace |
| nike.com/es | No animation library | Full-bleed media, very large headlines | Very large display headlines |
| revolut.com | Not measured | The site served a bot check to the headless browser; it was not bypassed | Nothing |

Files: `src/app/(public)/page.tsx`; `src/components/landing/` (overview, framework matrix, change
timeline, pack export, assistant); `src/content/landing-fixture.json`;
`src/content/legal-entity.ts`; `src/app/(public)/aviso-legal/`, `privacidad/`, `cookies/`;
`scripts/check-legal.ts`, `scripts/check-landing.ts`; messages in `messages/{es,en}.json`;
tokens in `src/styles/tokens.css`. The CSP hash list grows only with a new inline script
(budget: 1,783 characters, CloudFront limit).

Sources (official texts saved 13/11/2026):

- LSSI-CE, Ley 34/2002, arts. 10 and 22: BOE consolidated text, BOE-A-2002-13758, via the BOE
  open-data API.
- LOPDGDD, LO 3/2018, art. 11: BOE-A-2018-16673, via the BOE open-data API.
- RGPD, Reglamento (UE) 2016/679, art. 13: DOUE-L-2016-80807 (BOE copy of the DOUE).
- AEPD, "Guía sobre el uso de las cookies", updated May 2024:
  https://www.aepd.es/guias/guia-cookies.pdf
- ENS, Real Decreto 311/2022, anexo II: BOE-A-2022-7191, block `ai-2`, via the BOE open-data API.

## Test plan

| Test | Proves |
|---|---|
| Unit: every message key exists in ES and EN; `brand.name` used, no literal name in components | i18n, one-line rename |
| Unit: contrast table for every token pair used | WCAG AA |
| Unit: no colour literal outside `tokens.css` | Tokens only |
| Unit: marketing copy on the landing is at most 60 words | Copy budget |
| Unit: every ENS code in the fixture exists in the catalog with the same name | Official names |
| Unit: `check-legal` and `check-landing` fail on an incomplete input and pass on a full one | Release gates |
| e2e (Playwright + axe): landing, aviso legal, privacidad, cookies in ES and EN, no violations | Accessibility |
| e2e: the page loads with no request to a third-party host and sets no cookie before the user acts | No banner needed |
| e2e: CSP blocks an injected inline script on the landing | Security headers |
| e2e: with `prefers-reduced-motion: reduce`, `document.getAnimations()` has no running animation | Reduced motion |
| e2e: five seconds after load, no animation is still running | No looping motion |
| e2e: CLS under 0.1 and LCP under 2.5 s on the landing (Performance API) | Performance |
