import { useFormatter, useLocale, useTimeZone, useTranslations } from "next-intl";
import type { Report } from "@/lib/api/report";
import type { Block, Cell, DocumentFile, Table } from "@/lib/document";
import { localDay } from "@/lib/document/dates";

const DONE = ["measures_assessed", "assessments_reviewed", "evidence_by_people", "evidence_by_tools", "policies_approved",
  "access_reviews_closed", "trainings_closed", "incidents_recorded", "incidents_closed", "deadlines_met", "suppliers_reviewed", "people_joined"] as const;

/** The words of the monthly report, shared by the page and by the files made from it. */
export function useReportText() {
  const t = useTranslations("report");
  const due = useTranslations("cockpit.attention.due");
  const format = useFormatter();
  const english = useLocale() === "en";
  const day = (iso: string, dateStyle: "medium" | "long") => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle, timeZone: "UTC" });
  return {
    month: (value: string) => format.dateTime(new Date(`${value}-01T12:00:00Z`), { month: "long", year: "numeric", timeZone: "UTC" }),
    done: (done: Report["done"]): [string, number][] => DONE.filter((k) => done[k] > 0).map((k) => [t(`lines.${k}`), done[k]]),
    assessed: (f: Report["frameworks"][number]) => t("ofTotal", { done: f.assessed, total: f.total - f.to_confirm }),
    review: (f: Report["frameworks"][number]) => f.review_on ? day(f.review_on, "medium") : t("noReview"),
    due: (i: Report["due"][number]) => i.kind === "incident_clock" && i.clock && i.due_at
      ? due("incident_clock", { clock: english ? i.clock.en : i.clock.es, framework: i.clock.framework, title: i.title,
        when: due(i.overdue ? "clockOverdue" : "clockRunning", { time: format.dateTime(new Date(i.due_at), { dateStyle: "medium", timeStyle: "short" }) }) })
      : due(i.kind as "policy_review", { title: i.title, date: i.due_on ? day(i.due_on, "long") : "" }),
  };
}

/** The monthly report as a file (document-downloads spec): the page's data and order, in its language. */
export function useReportDocument() {
  const t = useTranslations("report");
  const f = useTranslations("download");
  const d = useTranslations("dossier");
  const format = useFormatter();
  const text = useReportText();
  const zone = useTimeZone();
  const lang = useLocale() === "en" ? "en" : "es";
  return (report: Report, orgName: string): DocumentFile => {
    const month = text.month(report.month);
    const done = text.done(report.done);
    const due = report.due.map(text.due);
    const dueOn = (i: Report["due"][number]): Cell => i.due_at ? { date: localDay(i.due_at, zone) } : i.due_on ? { date: i.due_on } : null;
    const title = `${t("title")} · ${month}`;
    const status: Table = { name: t("status"), columns: [t("framework"), t("assessed"), t("implemented"), t("overdue"), t("review")],
      rows: report.frameworks.map((x) => [x.name, text.assessed(x), x.implemented, x.overdue, text.review(x)]) };
    const heading = (value: string): Block => ({ kind: "heading", level: 1, text: value });
    return {
      name: `${t("title")} ${orgName}`, stamp: report.month, lang, title,
      subtitle: `${orgName} · ${f("generated", { date: format.dateTime(new Date(report.generated_at), { dateStyle: "long" }) })}`,
      notice: t("notCertification"), notes: [`${t("status")}: ${t("statusHelp")}`],
      blocks: [
        heading(t("done", { month })), done.length > 0 ? { kind: "facts", items: done } : { kind: "text", text: t("nothingDone") },
        heading(t("status")), { kind: "text", text: t("statusHelp") },
        report.frameworks.length > 0 ? { kind: "table", table: status } : { kind: "text", text: t("noFrameworks") },
        heading(t("due")), due.length > 0 ? { kind: "list", items: due } : { kind: "text", text: t("nothingDue") },
        heading(d("signature")), { kind: "signature", labels: [d("signer.name"), d("signer.role"), d("signer.date"), d("signer.sign")] },
      ],
      sheets: [
        { name: t("done", { month }), columns: [f("item"), f("value")], rows: done },
        { name: t("status"), columns: [t("framework"), t("assessed"), f("total"), t("implemented"), t("overdue"), t("review")],
          rows: report.frameworks.map((x) => [x.name, x.assessed, x.total - x.to_confirm, x.implemented, x.overdue, x.review_on ? { date: x.review_on } : null]) },
        { name: t("due"), columns: [f("item"), f("date")], rows: report.due.map((i, n): Cell[] => [due[n]!, dueOn(i)]) },
      ],
      flat: { name: title, columns: [f("section"), f("item"), f("detail"), f("value")], rows: [
        ...done.map(([label, n]): Cell[] => [t("done", { month }), label, null, n]),
        ...report.frameworks.flatMap((x): Cell[][] => [[t("assessed"), x.assessed], [f("total"), x.total - x.to_confirm], [t("implemented"), x.implemented], [t("overdue"), x.overdue],
          [t("review"), x.review_on ? { date: x.review_on } : null]].map(([label, value]) => [t("status"), x.name, label as string, value as Cell])),
        ...report.due.map((i, n): Cell[] => [t("due"), due[n]!, null, dueOn(i)]),
      ] },
    };
  };
}
