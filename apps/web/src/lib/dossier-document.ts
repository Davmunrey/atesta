import { useFormatter, useLocale, useTimeZone, useTranslations } from "next-intl";
import { useGuideReference } from "@/components/expected-evidence";
import { useSpan } from "@/components/duration";
import type { Dossier } from "@/lib/api/dossier";
import type { Block, Cell, DocumentFile, Item, Table } from "@/lib/document";
import { localDay } from "@/lib/document/dates";
import { type Entry, useManagementText } from "@/lib/management-text";
import { isoToday } from "@/lib/today";

type Requirement = Dossier["requirements"][number];
type Control = Requirement["controls"][number];
type Routines = Dossier["routines"];
/** The words of the dossier, shared by the page and by the files made from it. */
export function useDossierText() {
  const t = useTranslations("dossier");
  const observations = useTranslations("framework.observations");
  const review = useTranslations("framework.review");
  const states = useTranslations("register.states");
  const actions = useTranslations("correctiveActions");
  const supplier = useTranslations("routines.suppliers");
  const audit = useTranslations("routines.audits");
  const service = useTranslations("routines.continuity");
  const risk = useTranslations("risks");
  const privacy = useTranslations("privacy");
  const span = useSpan();
  const management = useManagementText();
  const format = useFormatter();
  const english = useLocale() !== "es";
  const day = (v: string, dateStyle: "medium" | "long" = "medium") =>
    format.dateTime(new Date(v.length === 10 ? `${v}T00:00:00Z` : v), { dateStyle, ...(v.length === 10 ? { timeZone: "UTC" } : {}) });
  /** Whoever recorded something, with their role today (issue 812). Whoever left has neither, and whoever gave no name only a role. */
  const who = (p: Control["reviewed_by"]) => !p ? null : !p.role ? t("someoneGone") : p.name ? t("person", { name: p.name, role: t(`people.${p.role}`) }) : t("unnamed", { role: t(`people.${p.role}`) });
  /** What became of the accounts to remove, each counted once (issues 815 and 858). A copy issued before says nothing about it. */
  const removals = ({ removals_read: read = 0, removals_contradicted: active = 0, ...r }: Routines["access_reviews"][number]) => r.revoke === 0 || (r.removals_pending as number | undefined) === undefined ? [] : [
    read > 0 ? t("accessRead", { read, revoke: r.revoke }) : null, active > 0 ? t("accessContradicted", { count: active }) : null,
    r.removed - read - active > 0 || read + active === 0 ? t("accessRemovals", { removed: r.removed - read - active, revoke: r.revoke }) : null, r.kept_after_all > 0 ? t("accessKept", { count: r.kept_after_all }) : null,
    r.removals_pending > 0 ? t("accessUnproved", { count: r.removals_pending }) : null].filter((x) => x !== null);
  const next = (on: string | null) => on ? ` · ${t("nextReview", { date: day(on) })}` : "";
  return {
    day,
    who,
    assessed: (r: Requirement) => r.assessed_by && r.assessed_at ? t("assessedBy", { who: who(r.assessed_by)!, date: day(r.assessed_at) }) : null,
    title: (x: { title_es: string | null; title_en: string | null }) => (english && x.title_en ? x.title_en : x.title_es) ?? "",
    implementation: (row: Dossier["applicability"][number]) => row.decision === "not_applicable" ? states("not_applicable") : row.implementation ? states(row.implementation) : states("pending"),
    counts: (c: NonNullable<Dossier["summary"]["counts"]>): [string, number][] => ([["total", c.total - c.to_confirm], ["assessed", c.assessed], ["implemented", c.implemented], ["partial", c.partial],
      ["notImplemented", c.not_implemented], ["notApplicable", c.not_applicable], ["toConfirm", c.to_confirm], ["overdue", c.overdue]] as const)
      .filter(([k, v]) => k !== "toConfirm" || v > 0).map(([k, v]) => [t(`counts.${k}`), v]),
    pending: (r: Dossier["summary"]["routines"]): string[] => ([
      ["policiesDue", r.policies_due], ["policiesUnapproved", r.policies_unapproved], ["accessReviewsOverdue", r.access_reviews_overdue], ["accessRemovals", r.access_removals_pending ?? 0], ["accessContradicted", r.access_removals_contradicted ?? 0],
      ["trainingsUnclosed", r.trainings_unclosed], ["incidentClocksOverdue", r.incident_clocks_overdue],
      ["suppliersDue", r.suppliers_due], ["suppliersUnreviewed", r.suppliers_unreviewed], ["supplierDocumentsDue", r.supplier_documents_due],
      ["auditsDue", r.audits_due], ["auditFindingsWithoutAction", r.audit_findings_without_action],
      ["continuityUnapproved", r.continuity_unapproved], ["continuityReviewsDue", r.continuity_reviews_due],
      ["continuityUntested", r.continuity_untested], ["continuityTestsDue", r.continuity_tests_due], ["riskReviewsDue", r.risk_reviews_due],
      ["registerRisksDue", r.register_risks_due], ["registerRisksUnevaluated", r.register_risks_unevaluated],
      ["privacyRequestsOverdue", r.privacy_requests_overdue], ["privacyRegisterDue", r.privacy_register_due],
      ["impactAssessmentsUndecided", r.impact_assessments_undecided], ["breachesUndocumented", r.breaches_undocumented],
      ["supplierAssessmentsPending", r.supplier_assessments_pending], ["supplierFollowupsDue", r.supplier_followups_due],
    ] as const).filter(([, n]) => n > 0).map(([k, n]) => t(`pending.${k}`, { count: n })),
    action: (a: Dossier["summary"]["corrective_actions"][number]): Entry => [a.title, [actions(`status.${a.status}`), a.requirement_code,
      a.due_on ? `${actions("due")}: ${day(a.due_on, "long")}` : null].filter(Boolean).join(" · ")],
    /** How much evidence a measure shows, and how recent. One statement can support several controls. */
    pieces: (r: Requirement) => {
      const found = r.controls.flatMap((c) => c.evidence).filter((e) => e.scan_status !== "threats_found");
      const count = new Set(found.map((e) => JSON.stringify([e.collected_at, e.title, e.statement, e.sha256]))).size;
      if (count === 0) return t(r.has_evidence ? "citedOnly" : "noPieces");
      const said = t(r.controls.some((c) => c.evidence_total > c.evidence.length) ? "piecesOrMore" : "pieces", { count, date: day(found.map((e) => e.collected_at).sort((a, b) => Date.parse(a) - Date.parse(b)).at(-1)!) });
      return outdated(r) ? t("oldMark", { pieces: said }) : said;
    },
    /** A manual control's result is the reviewer's, with its date and how long it holds (issue 668). */
    control: (c: Control) => {
      if (!c.manual) {
        const result = observations(c.observed_status ?? "missing");
        return c.observed_status && c.observed_at ? t("observed", { result, date: day(c.observed_at) }) : result;
      }
      if (!c.review) return t("notReviewed");
      const facts = { result: review(`status.${c.review.status}`), date: day(c.review.reviewed_at), until: day(c.review.valid_until) };
      return t(c.review.expired ? "reviewExpired" : "reviewed", facts);
    },
    /** What the scans of the period said of an automated control (issue 871). A copy issued before says nothing about it. */
    readings: (c: Control, period: Dossier["period"]) => {
      if (c.manual || !period) return null;
      const r = c.readings;
      if (!r) return t("notRead", { months: period.months });
      const failing = r.failures.map((s) => s.until ? t("stretch", { since: day(s.since), until: day(s.until) }) : t("stretchOpen", { since: day(s.since) }));
      const list = format.list([...(r.stretches > failing.length ? [t("stretchesEarlier", { count: r.stretches - failing.length })] : []), ...failing], { type: "conjunction" });
      return [
        t("readings", { count: r.readings, first: day(r.first_at), last: day(r.last_at) }),
        r.failed > 0 ? t("readingsFailed", { count: r.failed, stretches: r.stretches, list }) : t("noneFailed"),
        r.empty > 0 ? t("readingsEmpty", { count: r.empty }) : null, r.to_judge > 0 ? t("readingsToJudge", { count: r.to_judge }) : null,
        t("gap", { days: Math.round((Date.parse(r.gap_until) - Date.parse(r.gap_from)) / 86_400_000), from: day(r.gap_from), until: day(r.gap_until) }),
      ].filter(Boolean).join(" ");
    },
    /** How many of the automated controls were read in the period, and how many failed at some point. */
    period: ({ period: p }: Pick<Dossier, "period">) => p && p.controls > 0 ? [t("periodRead", { months: p.months, read: p.read, controls: p.controls }), p.read > 0 ? t("periodFailed", { failed: p.failed }) : null].filter(Boolean).join(" ") : null,
    reviewer: (c: Control) => c.manual && c.reviewed_by ? t("reviewedBy", { who: who(c.reviewed_by)! }) : null,
    /** What the reviewer wrote. */
    rationale: (c: Control) => c.manual ? c.review?.rationale ?? null : null,
    /** An uploaded document: its name and hash, and what the malware scan leaves in doubt. */
    file: (e: Control["evidence"][number]) => e.file_name === null ? null : [t("file", { name: e.file_name, sha256: e.sha256 ?? "" }),
      e.scan_status === "threats_found" ? t("fileBlocked") : e.scan_status === "no_threats_found" ? null : t("fileUnchecked")].filter(Boolean).join(" "),
    /** The dossier lists the newest pieces of each control; it never cuts them in silence. */
    more: (c: Control) => c.evidence_total > c.evidence.length ? t("moreEvidence", { shown: c.evidence.length, total: c.evidence_total }) : null,
    citation: (c: Control) => !c.manual || !c.review ? null : c.review.evidence.length === 0 ? t("reviewCitesNone")
      : t("reviewCites", { count: c.review.evidence.length, titles: format.list(c.review.evidence.map((e) => e.title), { type: "conjunction" }) }),
    /** Of the measures that apply, what each rests on (issue 824). */
    support: ({ requirements }: Pick<Dossier, "requirements">) => {
      const all = requirements.filter((r) => r.decision === "applies").map(supportOf);
      const of = (kind: Support) => all.filter((s) => s === kind).length;
      return all.length > 0 ? t("support", { count: all.length, read: of("read"), recorded: of("recorded"), none: of("none") }) : null;
    },
    /** Whether whoever recorded the security officer's review was reading their own work (issue 813). */
    overlap: ({ review_overlap: o }: Dossier["summary"]) => o && o.by_reviewer > 0 ? t("reviewOverlap", { own: o.by_reviewer, assessed: o.assessed }) : null,
    /** What an external auditor asked for and concluded (issue 825). A copy issued before has none. */
    samples: ({ samples }: Pick<Dossier, "samples">) => (samples ?? []).map((s) => {
      const said = (state: (typeof s.measures)[number]["state"]) => s.measures.filter((m) => m.state === state).map((m) => m.code);
      return { id: s.id, title: s.title, how: `${day(s.created_at)} · ${t(s.method === "drawn" ? "sampleDrawn" : "sampleChosen", { count: s.measures.length, of: s.population.length })}`,
        states: (["insufficient", "open", "sufficient"] as const).map((state) => ({ state, codes: said(state), text: t(`sampled.${state}`, { count: said(state).length }) })).filter((x) => x.codes.length > 0) };
    }),
    /** Every kind of record, in the page's order, with its entries, as they stood when the dossier was generated. */
    records: ({ policies, access_reviews, trainings, incidents, suppliers, audits, continuity, risks, risk_analyses, processing_activities, privacy_requests, objectives, meetings }: Routines, generated_at: string): { heading: string; none: string; entries: { id: string; entry: Entry }[] }[] => [
      { heading: t("policies"), none: t("none"), entries: policies.map((p) => ({ id: p.id, entry: [p.title,
        (p.latest ? t("policyApproved", { version: p.latest.version, approver: p.latest.approver_name, date: day(p.latest.approved_on) }) : t("policyUnapproved")) + next(p.next_review_on)] })) },
      { heading: t("accessReviews"), none: t("none"), entries: access_reviews.map((r) => ({ id: r.id, entry: [`${r.title} (${r.system})`,
        [t("accessReviewClosed", { total: r.total, keep: r.keep, revoke: r.revoke, date: day(r.closed_at!) }), ...removals(r)].join(" · ")] })) },
      { heading: t("trainings"), none: t("none"), entries: trainings.map((c) => ({ id: c.id, entry: [c.title, t("trainingClosed", { count: c.acknowledged, shared: c.completed === undefined ? 0 : c.acknowledged - (c.completed ?? 0), date: day(c.closed_at!) })] })) },
      { heading: t("incidents"), none: t("none"), entries: incidents.map((i) => ({ id: i.id, entry: [i.title, t("incidentClosed", { aware: day(i.aware_at), date: day(i.closed_at!) })] })) },
      { heading: t("suppliers"), none: t("noSuppliers"), entries: suppliers.map((x) => ({ id: x.id, entry: [`${x.name} (${x.service})`, [
        t("supplierFacts", { criticality: supplier(`criticalities.${x.criticality}`) }), supplier("inForce", { contracts: x.contracts, certificates: x.certificates }),
        x.expired > 0 ? supplier("expiredCount", { count: x.expired }) : null,
        x.last_review ? t("supplierReviewed", { date: day(x.last_review.reviewed_on), outcome: supplier(`outcomes.${x.last_review.outcome}`) }) : supplier("unreviewed"),
      ].filter(Boolean).join(" · ") + next(x.next_review_on)] })) },
      { heading: t("audits"), none: t("noAudits"), entries: audits.map((x) => ({ id: x.id, entry: [`${x.title} (${x.scope})`, x.report ? [
        t("auditConcluded", { date: day(x.report.finished_on), auditor: x.report.auditor }), t("auditIndependence", { text: x.report.independence }),
        audit("findingCounts", { major: x.major, minor: x.minor, observations: x.observations }), x.without_action > 0 ? audit("withoutAction", { count: x.without_action }) : null,
      ].filter(Boolean).join(" · ") + `\n${x.report.conclusion}` : audit("plannedFor", { date: day(x.planned_on) })] })) },
      { heading: t("continuity"), none: t("noContinuity"), entries: continuity.map((x) => ({ id: x.id, entry: [`${x.name} (${x.purpose})`, [
        service("objectives", { rto: span(x.rto_minutes), rpo: span(x.rpo_minutes) }),
        x.approval ? service("approvedBy", { name: x.approval.approver_name, date: day(x.approval.approved_on) }) : service("unapproved"),
        x.last_test ? service("testedOn", { date: day(x.last_test.tested_on), outcome: service(`outcomes.${x.last_test.outcome}`) }) : service("untested"),
        x.last_test && x.last_test.recovery_minutes !== null ? service("measuredRecovery", { time: span(x.last_test.recovery_minutes) }) : null,
        x.last_test && x.last_test.data_loss_minutes !== null ? service("measuredLoss", { time: span(x.last_test.data_loss_minutes) }) : null,
      ].filter(Boolean).join(" · ")] })) },
      { heading: t("risks"), none: t("none"), entries: risks.map((x) => ({ id: x.id, entry: [`${x.title} (${risk(`categories.${x.category}`)})`, x.evaluation ? [
        t("riskEvaluated", { treatment: risk(`evaluation.treatments.${x.evaluation.treatment}`), date: day(x.evaluation.evaluated_on) }),
        x.above_appetite === null ? null : t(x.above_appetite ? "riskAbove" : "riskWithin"),
      ].filter(Boolean).join(" · ") + next(x.evaluation.review_on) : risk("states.unevaluated")] })) },
      { heading: t("riskAnalyses"), none: t("none"), entries: risk_analyses.map((x) => ({ id: x.id, entry: [`${x.title} (${x.method_name})`,
        t("riskAccepted", { threats: x.threats, approver: x.acceptance!.approver_name, date: day(x.acceptance!.accepted_on) }) + next(x.acceptance!.review_on)] })) },
      { heading: t("processingActivities"), none: t("none"), entries: processing_activities.map((x) => ({ id: x.id, entry: [`${x.name} (${privacy(`roles.${x.role}`)})`,
        [x.purpose, privacy(`impactStates.${x.impact.state}`), x.missing.length > 0 ? privacy("missingCount", { count: x.missing.length }) : privacy("nothingMissing")].join(" · ")] })) },
      { heading: t("privacyRequests"), none: t("none"), entries: privacy_requests.map((x) => ({ id: x.id, entry: [x.reference,
        t(x.late ? "privacyRequestLate" : "privacyRequestAnswered", { received: day(x.received_on), answered: day(x.answered_on!), due: day(x.due_on) })] })) },
      // Governance is optional: its headings appear once there is something under them (governance spec).
      ...(objectives.length > 0 ? [{ heading: t("objectives"), none: "", entries: objectives.map((x) => ({ id: x.id, entry: management.objective(x, isoToday(new Date(generated_at))) })) }] : []),
      ...(meetings.length > 0 ? [{ heading: t("meetings"), none: "", entries: meetings.map((x) => ({ id: x.id, entry: [`${x.title} (${day(x.held_on)})`,
        `${t("meetingApproved", { approver: x.approval!.approver_name, date: day(x.approval!.approved_on) })} · ${t("meetingDecisions", { count: x.decisions })}`] as Entry })) }] : []),
    ],
  };
}

/** Implemented with no evidence, as the home and the framework page count it (home-roles spec). */
export const unevidenced = (r: Requirement) => r.decision === "applies" && r.implementation === "implemented" && !r.has_evidence;

/** Implemented, while the review in force of one of its controls says it is not (issue 672). Grulla
 *  names the contradiction; which of the two is right is for the organization to settle (ADR-005). */
export const contradicted = (r: Requirement) => r.decision === "applies" && r.implementation === "implemented"
  && r.controls.some((c) => c.manual && c.review !== null && !c.review.expired && c.review.status === "fail");

/** Implemented, on evidence over a year old the day the dossier was generated (issue 814). */
export const outdated = (r: Requirement) => r.old_evidence === true;

/** Implemented, with nobody but its author behind it: assessed, reviewed and proved by one person (issue 813). */
export const alone = (r: Requirement) => r.one_person === true;

/** Implemented, with an automated control that failed in some reading of the period (issue 871). */
export const failedInPeriod = (r: Requirement) => r.decision === "applies" && r.implementation === "implemented" && r.controls.some((c) => (c.readings?.failed ?? 0) > 0);

/** Whether the dossier has a row for a measure, to link to. */
export const hasRow = (r: Requirement) => r.controls.length > 0 || Boolean(r.expected_evidence);

export type Support = "read" | "recorded" | "none";
/** What a measure rests on (issue 824): a check that Grulla read from a connected system, only what somebody
 *  or another tool recorded, or nothing. A copy issued before says it too: it is all in its controls. */
export function supportOf(r: Requirement): Support {
  if (r.controls.some((c) => !c.manual && (c.observed_status === "pass" || c.observed_status === "fail"))) return "read";
  return r.has_evidence || r.controls.some((c) => c.evidence.some((e) => e.scan_status !== "threats_found") || c.review !== null) ? "recorded" : "none";
}

/** What an auditor would ask about first, in order; only the kinds that have a measure. */
export const doubts = (requirements: Requirement[]) => ([["contradicted", contradicted], ["failedInPeriod", failedInPeriod], ["unevidenced", unevidenced], ["oldEvidence", outdated], ["onePerson", alone]] as const)
  .map(([kind, test]) => ({ kind, requirements: requirements.filter(test) })).filter((d) => d.requirements.length > 0);

export type EvidenceGroup = { id: string; prefix: string; title: string; lang?: "es"; requirements: Requirement[] };

/** The measures that show evidence or what to look for, under the framework's own headings. They
 *  keep the official order they come in: a new group starts wherever the heading changes. */
export function evidenceGroups(d: Dossier, english: boolean): EvidenceGroup[] {
  const headings = new Map(d.groups_es.map((g) => [g.prefix, g]));
  const groups: EvidenceGroup[] = [];
  for (const r of d.requirements) {
    if (!hasRow(r)) continue;
    const prefix = r.code.includes(".") ? r.code.slice(0, r.code.lastIndexOf(".")) : r.code;
    if (groups.at(-1)?.prefix !== prefix) {
      const heading = headings.get(prefix);
      const id = `dossier-group-${groups.length + 1}`;
      groups.push(!heading ? { id, prefix, title: prefix, requirements: [] }
        : english && heading.title_en ? { id, prefix, title: heading.title_en, requirements: [] } : { id, prefix, title: heading.title, lang: "es", requirements: [] });
    }
    groups.at(-1)!.requirements.push(r);
  }
  return groups;
}

/** The dossier as a file (document-downloads spec): the page's data and order, in its language. */
export function useDossierDocument() {
  const t = useTranslations("dossier");
  const f = useTranslations("download");
  const expected = useTranslations("expectedEvidence");
  const cite = useGuideReference();
  const text = useDossierText();
  const zone = useTimeZone();
  const lang = useLocale() === "es" ? "es" : "en";
  return (d: Dossier, orgName: string): DocumentFile => {
    const { counts, review, corrective_actions, routines } = d.summary;
    const records = text.records(d.routines, d.generated_at);
    const doubted = doubts(evidenceGroups(d, lang === "en").flatMap((g) => g.requirements))
      .map((x) => `${t(x.kind, { count: x.requirements.length })} ${x.requirements.map((r) => r.code).join(", ")}`);
    const applicability: Table = { name: t("applicability"), columns: [t("code"), t("measure"), t("decision"), t("implementation"), t("justification")],
      rows: d.applicability.map((r) => [r.code, r.title_es, t(`decisions.${r.decision}`), text.implementation(r), r.justification]) };
    const evidence = (r: Requirement): Cell[][] => r.controls.flatMap((c) => {
      const control: Cell[] = [text.title(c), [text.control(c), text.readings(c, d.period), text.reviewer(c), text.rationale(c), text.citation(c), text.more(c)].filter(Boolean).join("\n")];
      return c.evidence.length === 0 ? [[...control, null, null, null, null, null, null]]
        : c.evidence.map((e): Cell[] => [...control, { date: localDay(e.collected_at, zone) }, t(`sources.${e.source_type}`), text.who(e.recorded_by), e.title, e.statement ?? text.file(e), e.reference_url]);
    });
    const evidenceColumns = [f("control"), f("controlState"), f("date"), f("source"), f("recordedBy"), f("title"), f("text"), f("link")];
    const rows = new Map(d.applicability.map((r) => [r.code, r]));
    const reviewText = review ? [t("reviewBy", { name: review.reviewer_name, role: review.reviewer_role, date: text.day(review.reviewed_on, "long") }), text.overlap(d.summary), review.conclusions].filter(Boolean).join("\n") : t("noReview");
    const pending = text.pending(routines);
    const support = text.support(d);
    const period = text.period(d);
    const samples = text.samples(d);
    const list = (items: Item[], none: string): Block => items.length > 0 ? { kind: "list", items } : { kind: "text", text: none };

    const requirement = (r: Requirement): Block[] => [
      { kind: "heading", level: 3, text: `${r.code} ${text.title(r)}` },
      ...[text.assessed(r)].filter((x) => x !== null).map((x): Block => ({ kind: "text", text: x })),
      ...(r.expected_evidence ? [
        { kind: "text", text: `${expected("title", { count: r.expected_evidence.items.length })}. ${r.expected_evidence.reviewed_by && r.expected_evidence.reviewed_on
          ? expected("reviewed", { name: r.expected_evidence.reviewed_by, date: text.day(r.expected_evidence.reviewed_on, "long") }) : expected("candidate")}` },
        { kind: "list", items: r.expected_evidence.items.map((i) => `${lang === "en" ? i.en : i.es} (${cite(i.ref)})`) },
      ] satisfies Block[] : []),
      ...r.controls.flatMap((c): Block[] => [
        { kind: "facts", items: [[text.title(c), text.control(c)]] },
        ...[text.readings(c, d.period), text.reviewer(c), text.rationale(c), text.citation(c), text.more(c)].filter((x) => x !== null).map((x): Block => ({ kind: "text", text: x })),
        list(c.evidence.map((e) => ({ text: `${text.day(e.collected_at)} · ${[t(`sources.${e.source_type}`), text.who(e.recorded_by)].filter(Boolean).join(" · ")}\n${e.title}. ${e.statement ?? text.file(e)}`, link: e.reference_url })), t("noEvidence")),
      ]),
    ];

    const action = (a: (typeof corrective_actions)[number]) => [text.action(a).join(" · "), a.status !== "open" ? a.history[0]?.note : null].filter(Boolean).join("\n");
    const expectedTable: Table = { name: expected("sheet"), columns: [t("code"), t("measure"), expected("item"), expected("guide")],
      rows: d.requirements.flatMap((r) => (r.expected_evidence?.items ?? []).map((i): Cell[] => [r.code, text.title(r), lang === "en" ? i.en : i.es, cite(i.ref)])) };
    const none = evidenceColumns.map(() => null);
    const evidenceRows = (r: Requirement) => r.controls.length > 0 ? evidence(r) : [none];
    const summaryRows: Cell[][] = [
      ...(counts ? text.counts(counts).map(([label, n]): Cell[] => [label, n]) : []),
      ...(support ? [[t("supportTitle"), support]] : []),
      ...(period ? [[t("period"), period]] : []),
      [t("review"), reviewText], ...pending.map((p): Cell[] => [t("routinesState"), p]), ...doubted.map((x): Cell[] => [t("evidence"), x]),
      ...corrective_actions.map((a): Cell[] => [t("correctiveActions"), action(a)]),
    ];
    return {
      name: `${t("title")} ${d.framework_name} ${orgName}`, stamp: localDay(d.generated_at, zone), lang,
      title: `${t("title")} · ${d.framework_name}`,
      subtitle: `${orgName} · ${f("generated", { date: text.day(d.generated_at, "long") })}`,
      notice: [d.framework_status === "draft" ? t("notValidated") : null, t("notCertification")].filter(Boolean).join(" "), notes: [t("summaryHelp")],
      blocks: [
        { kind: "heading", level: 1, text: t("summary") },
        { kind: "text", text: t("summaryHelp") },
        counts ? { kind: "facts", items: text.counts(counts) } : { kind: "text", text: t("noRequirements") },
        ...[support, period].filter((x) => x !== null).map((x): Block => ({ kind: "text", text: x })),
        { kind: "heading", level: 2, text: t("review") }, { kind: "text", text: reviewText },
        ...(corrective_actions.length > 0 ? [{ kind: "heading", level: 2, text: t("correctiveActions") },
          { kind: "list", items: corrective_actions.map(action) }] satisfies Block[] : []),
        { kind: "heading", level: 2, text: t("routinesState") }, list(pending, t("routinesClear")),
        { kind: "heading", level: 1, text: t("applicability") }, { kind: "table", table: applicability },
        { kind: "heading", level: 1, text: t("evidence") }, { kind: "text", text: t("evidenceHelp") },
        ...doubted.map((x): Block => ({ kind: "text", text: x })),
        ...evidenceGroups(d, lang === "en").flatMap((g): Block[] => [{ kind: "heading", level: 2, text: g.title === g.prefix ? g.prefix : `${g.title} (${g.prefix})` }, ...g.requirements.flatMap(requirement)]),
        ...(samples.length > 0 ? [{ kind: "heading", level: 1, text: t("samples") }, { kind: "text", text: t("samplesHelp") },
          ...samples.flatMap((s): Block[] => [{ kind: "heading", level: 2, text: s.title }, { kind: "text", text: s.how },
            { kind: "list", items: s.states.map((x) => `${x.text}: ${x.codes.join(", ")}`) }])] satisfies Block[] : []),
        { kind: "heading", level: 1, text: t("routines") },
        ...records.flatMap((r): Block[] => [{ kind: "heading", level: 2, text: r.heading }, list(r.entries.map(({ entry }) => entry.join(": ")), r.none)]),
        { kind: "heading", level: 1, text: t("closing") },
        { kind: "facts", items: [[t("version"), d.framework_version], [t("catalog"), d.catalog_version ?? "—"]] },
        { kind: "signature", labels: [t("signer.name"), t("signer.role"), t("signer.date"), t("signer.sign")] },
      ],
      sheets: [
        { name: t("summary"), columns: [f("item"), f("value")], rows: summaryRows },
        applicability,
        { name: t("evidence"), columns: [t("code"), t("measure"), f("assessedBy"), ...evidenceColumns], rows: d.requirements.flatMap((r) => evidenceRows(r).map((e): Cell[] => [r.code, text.title(r), text.who(r.assessed_by), ...e])) },
        ...(expectedTable.rows.length > 0 ? [expectedTable] : []),
        ...(samples.length > 0 ? [{ name: t("samples"), columns: [t("sample"), f("detail"), t("sampleState"), t("code")],
          rows: samples.flatMap((s) => s.states.flatMap((x) => x.codes.map((code): Cell[] => [s.title, s.how, t(`sampledState.${x.state}`), code]))) }] : []),
        { name: t("routines"), columns: [f("record"), f("title"), f("detail")], rows: records.flatMap((r) => r.entries.map(({ entry }): Cell[] => [r.heading, ...entry])) },
      ],
      flat: { name: t("title"), columns: [...applicability.columns, f("assessedBy"), ...evidenceColumns], rows: d.requirements.flatMap((r) => {
        const row = rows.get(r.code);
        const measure: Cell[] = [r.code, text.title(r), t(`decisions.${r.decision as "applies"}`), row ? text.implementation(row) : null, r.justification, text.who(r.assessed_by)];
        return evidenceRows(r).map((e): Cell[] => [...measure, ...e]);
      }) },
    };
  };
}
