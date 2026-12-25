import { useFormatter, useLocale, useTranslations } from "next-intl";
import type { ObjectiveSummary, RegisterFacts, RiskFact } from "@/lib/api/governance";
import { useAmounts } from "@/components/management-facts";
import { isoToday } from "@/lib/today";

/** What a record is called, and what it says. */
export type Entry = [title: string, detail: string];

const OUTCOME = { achieved: "objectiveAchieved", not_achieved: "objectiveNotAchieved", dropped: "objectiveDropped" } as const;

/** Closed with its outcome, past its date, or its last value against the target a person set. A document reads it on
 *  the day it was generated: opened a year later, a signed copy still says what it said (verifiable-dossier spec). */
export function useObjectiveState() {
  const t = useTranslations("governance.objectives");
  return (o: ObjectiveSummary, today = isoToday()) => o.outcome ? { state: OUTCOME[o.outcome], text: t(`outcomes.${o.outcome}`) }
    : o.due_on < today ? { state: "objectiveOverdue", text: t("pastDate") } as const
    : o.on_target === null ? { state: "objectiveUnmeasured", text: t("noValue") } as const
    : { state: o.on_target ? "objectiveOnTarget" : "objectiveOffTarget", text: t(o.on_target ? "onTarget" : "offTarget") } as const;
}

/** The words for risks and objectives, shared by the pages that show them and the files made from them. */
export function useManagementText() {
  const t = useTranslations("governance.risks");
  const k = useTranslations("risks");
  const g = useTranslations("governance.objectives");
  const format = useFormatter();
  const english = useLocale() === "en";
  const { amount, target } = useAmounts();
  const state = useObjectiveState();
  const day = (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  return {
    /** The open risks by category. */
    categories: (r: RegisterFacts): Entry[] => r.categories.map((c) => [k(`categories.${c.category}`), [
      t("open", { count: c.open }),
      c.above === null ? t("noLimit") : c.above > 0 ? t("above", { count: c.above }) : c.unevaluated === 0 && t("within"), // an unevaluated risk may exceed it
      c.unevaluated > 0 && t("unevaluated", { count: c.unevaluated }),
      c.review_overdue > 0 && t("late", { count: c.review_overdue }),
    ].filter(Boolean).join(" · ")]),
    /** Those above management's limit. */
    above: (r: RegisterFacts): Entry[] => r.above.map((x) => [x.title, t("aboveLine", { category: k(`categories.${x.category}`), level: english ? x.en : x.es, treatment: k(`evaluation.treatments.${x.treatment}`) })]),
    /** Each analysis with its residual risk by the levels of its own method. */
    analyses: (risks: RiskFact[]): Entry[] => risks.map((r) => [`${r.title} (${r.method_name})`, [
      `${r.levels.length > 0 ? format.list(r.levels.map((l) => t("level", { level: english ? l.en : l.es, threats: l.threats })), { type: "conjunction" }) : t("noLevels")}.`,
      r.accepted_on && r.review_on ? t(r.overdue ? "reviewOverdue" : "accepted", { accepted: day(r.accepted_on), review: day(r.review_on) }) : t("notAccepted"),
      r.incomplete > 0 && t("incomplete", { count: r.incomplete }),
    ].filter(Boolean).join(" ")]),
    objective: (o: ObjectiveSummary, today?: string): Entry => [`${o.title} (${o.indicator})`, [
      `${g("last")}: ${o.last ? `${amount(o.last.value, o.unit)} (${day(o.last.measured_on)})` : g("noValue")}`,
      `${g("target")}: ${target(o)}`, `${g("dueOn")}: ${day(o.due_on)}`, ...(o.last || o.outcome ? [state(o, today).text] : []),
    ].join(" · ")],
  };
}
