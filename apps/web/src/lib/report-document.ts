import { useFormatter, useTimeZone, useTranslations } from "next-intl";
import { leadFramework } from "@/components/getting-started";
import type { Report } from "@/lib/api/report";
import type { Block, Cell, DocumentFile, Table } from "@/lib/document";
import { localDay } from "@/lib/document/dates";
import { type Entry, useManagementText } from "@/lib/management-text";
import { orgContinuity, orgFramework, orgFrameworks, orgGovernance, orgHome, orgIncidents, orgPolicies, orgRiskAnalyses, orgRisks } from "@/lib/org";
import { reportOpening } from "@/lib/summaries";

export const DONE = ["measures_assessed", "assessments_reviewed", "evidence_by_people", "evidence_by_tools", "policies_approved",
  "access_reviews_closed", "trainings_closed", "incidents_recorded", "incidents_closed", "deadlines_met", "suppliers_reviewed", "audits_concluded", "continuity_tests", "minutes_approved",
  "privacy_requests_received", "privacy_requests_answered", "processing_registers_confirmed", "people_joined"] as const;

type Framework = Report["frameworks"][number];
type Done = Report["done"];
const total = (done: Done) => DONE.reduce((n, k) => n + done[k], 0);
/** The measures that count: all but those the scope excludes and nobody has confirmed (issue 621). */
const measures = (f: Framework) => f.total - f.to_confirm;
const latest = (f: Framework) => f.months.at(-1)!;

/** One statement of the opening: its message, its figures and the page its link opens. */
export type Statement = { key: Parameters<ReturnType<typeof useTranslations<"report">>["rich"]>[0]; values: Record<string, string | number>; href: (orgId: string) => string };

/** The words of the monthly report, shared by the page and by the files made from it. */
export function useReportText() {
  const t = useTranslations("report");
  const due = useTranslations("cockpit.attention.due");
  const format = useFormatter();
  const day = (iso: string, dateStyle: "medium" | "long") => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle, timeZone: "UTC" });
  const month = (value: string, short = false) => format.dateTime(new Date(`${value}-01T12:00:00Z`), short ? { month: "short", year: "2-digit", timeZone: "UTC" } : { month: "long", year: "numeric", timeZone: "UTC" });
  /** How the measures implemented moved since the end of the month before. */
  const change = (f: Framework) => {
    const n = latest(f).implemented - f.months.at(-2)!.implemented;
    return t(n === 0 ? "same" : n > 0 ? "more" : "fewer", { value: Math.abs(n) });
  };
  const names = (r: Report) => format.list(r.not_started.map((f) => f.name), { type: "conjunction" });
  return {
    month, change,
    /** Said in place of the table while no framework is in progress. */
    noStatus: (r: Report) => r.not_started.length > 0 ? t("notStarted", { list: names(r) }) : t("noFrameworks"),
    /** The frameworks whose content is not validated, or nothing to say. */
    notValidated: (r: Report) => {
      const drafts = r.frameworks.filter((f) => f.status === "draft").map((f) => f.name);
      return drafts.length > 0 ? t("notValidated", { count: drafts.length, list: format.list(drafts, { type: "conjunction" }) }) : null;
    },
    /** When nothing got worse; the month it joined has none before to compare with. */
    worseNothing: (r: Report) => t(r.month <= r.joined_month ? "worseFirst" : "worseNothing"),
    /** What a director reads first: where we stand, what got worse, what needs a decision. */
    opening: (r: Report): { where: Statement; worse: Statement[]; decide: Statement[] } => {
      const o = reportOpening(r);
      const lead = r.frameworks.find((f) => f.key === leadFramework(r.frameworks)?.key);
      const now = lead && latest(lead);
      const decide = ([["decidePolicies", o.policies, orgPolicies], ["decidePlans", o.plans, orgContinuity], ["decideMinutes", o.minutes, orgGovernance],
        ["decideAbove", o.above, orgRisks], ["decideRisks", o.risks, orgRiskAnalyses], ["decideObjectives", o.objectives, orgGovernance]] as const)
        .filter(([, value]) => value > 0).map(([key, value, href]) => ({ key, values: { value }, href }));
      return {
        where: !lead || !now ? r.not_started[0] ? { key: "whereChosen", values: { list: names(r), framework: r.not_started[0].name }, href: (id) => orgFramework(id, r.not_started[0]!.key) }
          : { key: "whereNothing", values: {}, href: orgFrameworks }
          : now.implemented === 0 ? { key: "whereNone", values: { framework: lead.name, value: measures(lead) }, href: (id) => orgFramework(id, lead.key) }
          : { key: "whereText", values: { framework: lead.name, done: now.implemented, total: measures(lead), change: change(lead), bare: now.unevidenced }, href: (id) => orgFramework(id, lead.key) },
        worse: [
          ...o.fewer.map((f): Statement => ({ key: "worseFewer", values: { value: f.value, framework: f.name }, href: (id) => orgFramework(id, f.key) })),
          ...(o.incidents.now > o.incidents.before ? [{ key: "worseIncidents", values: o.incidents, href: orgIncidents } satisfies Statement] : []),
          ...(o.late > 0 ? [{ key: "worseLate", values: { value: o.late }, href: orgHome } satisfies Statement] : []),
        ],
        decide,
      };
    },
    /** What moved this month or the one before: the label, this month's figure and that one's. */
    done: (r: Report): [string, number, number][] => {
      const before = r.history.at(-1)!.done;
      return DONE.filter((k) => r.done[k] > 0 || before[k] > 0).map((k) => [t(`lines.${k}`), r.done[k], before[k]]);
    },
    nothingDone: (r: Report) => total(r.done) === 0,
    /** Six months of activity and of measures implemented; empty while there is nothing to compare. */
    trend: (r: Report): { month: string; activity: number; implemented: number[] }[] => !r.history.some((m) => total(m.done) > 0) ? []
      : [...r.history, { month: r.month, done: r.done }].map((m, i) => ({ month: month(m.month, true), activity: total(m.done), implemented: r.frameworks.map((f) => f.months[i]!.implemented) })),
    actions: (a: NonNullable<Report["actions"]>): [string, number][] => (["open", "overdue", "closed"] as const).map((k) => [t(`actionLines.${k}`), a[k]]),
    /** The one-page version says how many, never which: a title somebody wrote can name a person. */
    short: (r: Report): Entry[] => {
      const late = r.due.filter((d) => d.overdue).length;
      const undated = r.due.filter((d) => !d.overdue && !d.due_on && !d.due_at).length;
      const current = r.risks.filter((x) => x.accepted_on);
      const register = r.register_risks?.categories ?? [];
      const sum = (k: "open" | "unevaluated" | "review_overdue") => register.reduce((n, c) => n + c[k], 0);
      return [
        ...(register.length > 0 ? [[t("risks"), t("shortRegister", { open: sum("open"), above: r.register_risks!.above.length, unevaluated: sum("unevaluated"), late: sum("review_overdue") })] as Entry] : []),
        ...(r.risks.length > 0 ? [[t("shortAnalyses"), t("shortRisks", { current: current.length, late: current.filter((x) => x.overdue).length, open: r.risks.length - current.length })] as Entry] : []),
        ...(r.actions ? [[t("actions"), t("shortActions", r.actions)] as Entry] : []),
        ...(r.objectives.length > 0 ? [[t("objectives"), t("shortObjectives", { on: r.objectives.filter((o) => o.on_target).length, total: r.objectives.length })] as Entry] : []),
        [t("due"), t("shortDue", { soon: r.due.length - late - undated, late, undated })],
      ];
    },
    assessed: (f: Framework) => t("ofTotal", { done: latest(f).assessed, total: measures(f) }),
    unevidenced: (f: Framework) => latest(f).unevidenced > 0 ? t("unevidenced", { value: latest(f).unevidenced }) : null,
    review: (f: Framework) => f.review_on ? day(f.review_on, "medium") : t("noReview"),
    due: (i: Report["due"][number]) => i.kind === "incident_clock" && i.clock && i.due_at
      ? due("incident_clock", { clock: i.clock.en, framework: i.clock.framework, title: i.title,
        when: due(i.overdue ? "clockOverdue" : "clockRunning", { time: format.dateTime(new Date(i.due_at), { dateStyle: "medium", timeStyle: "short" }) }) })
      : i.kind === "control_worsened" ? due("control_worsened", { title: i.title_en ?? i.title, date: i.detected_on ? day(i.detected_on, "long") : "" })
      : due(i.kind === "privacy_register_review" && !i.due_on ? "privacy_register_unconfirmed" : i.kind as "policy_review", { title: i.title, date: i.due_on ? day(i.due_on, "long") : "" }),
  };
}

/** The monthly report as a file (document-downloads spec): the page's data and order, in its language
 *  and in the version it shows. */
export function useReportDocument() {
  const t = useTranslations("report");
  const f = useTranslations("download");
  const d = useTranslations("dossier");
  const r = useTranslations("governance.risks");
  const format = useFormatter();
  const text = useReportText();
  const management = useManagementText();
  const zone = useTimeZone();
  return (report: Report, orgName: string, short = false): DocumentFile => {
    const month = text.month(report.month);
    const opening = text.opening(report);
    const say = (s: Statement) => t.markup(s.key, { ...s.values, link: (chunks: string) => chunks });
    const essentials: Entry[] = [
      [t("where"), say(opening.where)], [t("worse"), opening.worse.length > 0 ? opening.worse.map(say).join("\n") : text.worseNothing(report)],
      [t("decide"), opening.decide.length > 0 ? t.markup("decideText", { list: () => format.list(opening.decide.map(say), { type: "conjunction" }) }) : t("decideNothing")],
    ];
    const done = text.done(report);
    const statusHelp = t(report.status_is_current ? "statusNow" : "statusEnd");
    const notValidated = text.notValidated(report);
    const status: Table = { name: t("status"), columns: [t("framework"), t("assessed"), t("implemented"), t("overdue"), t("review")],
      rows: report.frameworks.map((x) => [x.name, text.assessed(x), [`${latest(x).implemented} (${text.change(x)})`, text.unevidenced(x)].filter(Boolean).join("\n"), x.overdue, text.review(x)]) };
    const trend = short ? [] : text.trend(report);
    const trendTable: Table = { name: t("trend"), columns: [t("monthColumn"), t("activity"), ...report.frameworks.map((x) => t("implementedIn", { framework: x.name }))],
      rows: trend.map((m) => [m.month, m.activity, ...m.implemented]) };
    const register = report.register_risks;
    const risks: { label: string | null; entries: Entry[] }[] = short ? [] : [
      ...(register ? [{ label: null, entries: management.categories(register) }, { label: r("aboveTitle"), entries: management.above(register) },
        { label: null, entries: register.undecided > 0 ? [[r("undecided", { count: register.undecided }), ""] as Entry] : [] }] : []),
      { label: register ? r("analyses") : null, entries: management.analyses(report.risks) },
    ].filter((x) => x.entries.length > 0);
    const actions = short || !report.actions ? [] : text.actions(report.actions);
    const objectives = short ? [] : report.objectives.map((o) => management.objective(o));
    const due = short ? [] : report.due.map((i): [string, Cell] => [text.due(i), i.due_at ? { date: localDay(i.due_at, zone) } : i.due_on ? { date: i.due_on } : null]);
    const facts = short ? text.short(report) : [];
    const title = `${t("title")} · ${month}`;
    const heading = (value: string): Block => ({ kind: "heading", level: 1, text: value });
    const paragraph = (value: string): Block => ({ kind: "text", text: value });
    const line = ([name, detail]: Entry) => detail ? `${name}: ${detail}` : name;
    const when = (rows: readonly unknown[], blocks: Block[]) => rows.length > 0 ? blocks : [];
    const pairs = [f("item"), f("value")];
    const sheet = (rows: readonly unknown[], table: Table) => rows.length > 0 ? [table] : [];
    return {
      name: `${t("title")} ${orgName}`, stamp: report.month, lang: "en", title,
      subtitle: `${orgName} · ${f("generated", { date: format.dateTime(new Date(report.generated_at), { dateStyle: "long" }) })}`,
      notice: t("notCertification"), notes: [`${t("status")}: ${statusHelp}`, ...(notValidated ? [notValidated] : [])],
      blocks: [
        heading(t("opening")), { kind: "facts", items: essentials },
        heading(t("status")), paragraph(statusHelp), ...(notValidated ? [paragraph(notValidated)] : []), report.frameworks.length > 0 ? { kind: "table", table: status } : paragraph(text.noStatus(report)),
        heading(t("done", { month })), ...(text.nothingDone(report) ? [paragraph(t("nothingDone"))] : []),
        ...when(done, [{ kind: "facts", items: done.map(([label, n, before]) => [label, `${format.number(n)} (${t("before", { value: before })})`]) }]),
        ...when(facts, [heading(t("short")), { kind: "facts", items: facts }]),
        ...when(trend, [heading(t("trend")), { kind: "table", table: trendTable }]),
        ...when(risks, [heading(t("risks")), paragraph(t("asOfToday")), ...risks.flatMap((x): Block[] => [...(x.label ? [paragraph(x.label)] : []), { kind: "list", items: x.entries.map(line) }])]),
        ...when(actions, [heading(t("actions")), paragraph(t("actionsHelp")), { kind: "facts", items: actions }]),
        ...when(objectives, [heading(t("objectives")), paragraph(t("asOfToday")), { kind: "list", items: objectives.map(line) }]),
        ...(short ? [] : [heading(t("due")), due.length > 0 ? { kind: "list", items: due.map(([label]) => label) } as Block : paragraph(t("nothingDue"))]),
        heading(t("sign")), { kind: "signature", labels: [d("signer.name"), d("signer.role"), d("signer.date"), d("signer.sign")] },
      ],
      sheets: [
        { name: t("opening"), columns: pairs, rows: essentials },
        { name: t("status"), columns: [t("framework"), t("assessed"), f("total"), t("implemented"), f("unevidenced"), t("overdue"), t("review")],
          rows: report.frameworks.map((x) => [x.name, latest(x).assessed, measures(x), latest(x).implemented, latest(x).unevidenced, x.overdue, x.review_on ? { date: x.review_on } : null]) },
        { name: t("done", { month }), columns: [f("item"), f("value"), f("before")], rows: done },
        ...sheet(facts, { name: t("short"), columns: pairs, rows: facts }),
        ...sheet(trend, trendTable),
        ...sheet(risks, { name: t("risks"), columns: [f("item"), f("detail")], rows: risks.flatMap((x) => x.entries) }),
        ...sheet(actions, { name: t("actions"), columns: pairs, rows: actions }),
        ...sheet(objectives, { name: t("objectives"), columns: [f("item"), f("detail")], rows: objectives }),
        ...(short ? [] : [{ name: t("due"), columns: [f("item"), f("date")], rows: due }]),
      ],
      flat: { name: title, columns: [f("section"), f("item"), f("detail"), f("value")], rows: [
        ...essentials.map(([label, detail]): Cell[] => [t("opening"), label, detail, null]),
        ...report.frameworks.flatMap((x): Cell[][] => ([[t("assessed"), latest(x).assessed], [f("total"), measures(x)], [t("implemented"), latest(x).implemented], [f("unevidenced"), latest(x).unevidenced], [t("overdue"), x.overdue],
          [t("review"), x.review_on ? { date: x.review_on } : null]] satisfies [string, Cell][]).map(([label, value]) => [t("status"), x.name, label, value])),
        ...done.map(([label, n]): Cell[] => [t("done", { month }), label, null, n]),
        ...facts.map(([label, detail]): Cell[] => [t("short"), label, detail, null]),
        ...trend.flatMap((m): Cell[][] => [[t("trend"), m.month, t("activity"), m.activity], ...report.frameworks.map((x, i): Cell[] => [t("trend"), m.month, t("implementedIn", { framework: x.name }), m.implemented[i]!])]),
        ...risks.flatMap((x) => x.entries.map(([label, detail]): Cell[] => [t("risks"), label, detail || null, null])),
        ...actions.map(([label, n]): Cell[] => [t("actions"), label, null, n]),
        ...objectives.map(([label, detail]): Cell[] => [t("objectives"), label, detail, null]),
        ...due.map(([label, on]): Cell[] => [t("due"), label, null, on]),
      ] },
    };
  };
}
