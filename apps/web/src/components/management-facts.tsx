"use client";

import Link from "next/link";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import type { ObjectiveSummary, RegisterFacts, RiskFact } from "@/lib/api/governance";
import { orgObjective } from "@/lib/org";
import { Badge } from "@atesta/ui/badge";
import { percent } from "@atesta/ui/format";
import { useDay } from "./record-facts";
import { isoToday } from "./supplier-form";

/** A value with its unit, and a target as "at least 90 %". */
export function useAmounts() {
  const t = useTranslations("governance.objectives");
  const format = useFormatter();
  const locale = useLocale();
  const amount = (value: number, unit: string) => unit === "%" ? percent(locale, value) : `${format.number(value, { maximumFractionDigits: 2 })} ${unit}`;
  return { amount, target: (o: Pick<ObjectiveSummary, "direction" | "target" | "unit">) => t(`targets.${o.direction}`, { value: amount(o.target, o.unit) }) };
}

const OUTCOME_STATE = { achieved: "objectiveAchieved", not_achieved: "objectiveNotAchieved", dropped: "objectiveDropped" } as const;

/** Closed with its outcome, past its date, or its last value against the target a person set. */
export function ObjectiveStatus({ objective: o }: { objective: ObjectiveSummary }) {
  const t = useTranslations("governance.objectives");
  if (o.outcome) return <Badge state={OUTCOME_STATE[o.outcome]}>{t(`outcomes.${o.outcome}`)}</Badge>;
  if (o.due_on < isoToday()) return <Badge state="objectiveOverdue">{t("pastDate")}</Badge>;
  if (o.on_target === null) return <Badge state="objectiveUnmeasured">{t("noValue")}</Badge>;
  return <Badge state={o.on_target ? "objectiveOnTarget" : "objectiveOffTarget"}>{t(o.on_target ? "onTarget" : "offTarget")}</Badge>;
}

/** The objectives, each with its last value against its target. `orgId` links each one to its page. Kept figures (`live` false)
 *  say how an objective ended, never a state that depends on today. */
export function ObjectivesTable({ objectives, label, orgId, live = true }: { objectives: ObjectiveSummary[]; label: string; orgId?: string; live?: boolean }) {
  const t = useTranslations("governance.objectives");
  const day = useDay();
  const { amount, target } = useAmounts();
  const g = useTranslations("governance");
  const states = live || objectives.some((o) => o.outcome);
  return <div className="table-region" role="region" aria-label={g("tableOf", { name: label })} tabIndex={0}><table className="w-full text-left">
    <thead><tr><th scope="col">{t("objective")}</th><th scope="col">{t("last")}</th><th scope="col">{t("target")}</th><th scope="col">{t("dueOn")}</th>{states ? <th scope="col">{t("status")}</th> : null}</tr></thead>
    <tbody>{objectives.map((o) => <tr key={o.id}>
      <td data-label={t("objective")}>{orgId ? <Link href={orgObjective(orgId, o.id)} className="text-link underline">{o.title}</Link> : o.title}<span className="block text-sm text-muted">{o.indicator}</span></td>
      <td data-label={t("last")} className="tabular-nums">{o.last ? <>{amount(o.last.value, o.unit)}<span className="block text-sm text-muted">{day(o.last.measured_on)}</span></> : <span className="text-muted">{t("noValue")}</span>}</td>
      <td data-label={t("target")} className="tabular-nums">{target(o)}</td>
      <td data-label={t("dueOn")}>{day(o.due_on)}</td>
      {states ? <td data-label={t("status")}>{live || o.outcome ? <ObjectiveStatus objective={o} /> : null}</td> : null}
    </tr>)}</tbody>
  </table></div>;
}

/** The open risks by category and those above management's limit; no overall figure (ADR-005). */
function RegisterList({ register: r }: { register: RegisterFacts }) {
  const t = useTranslations("governance.risks");
  const k = useTranslations("risks");
  const english = useLocale() === "en";
  return <>
    {r.categories.length > 0 ? <ul className="dossier-list">{r.categories.map((c) => <li key={c.category}><strong>{k(`categories.${c.category}`)}</strong>: {[
      t("open", { count: c.open }),
      c.above === null ? t("noLimit") : c.above > 0 ? t("above", { count: c.above }) : c.unevaluated === 0 && t("within"), // an unevaluated risk may exceed it
      c.unevaluated > 0 && t("unevaluated", { count: c.unevaluated }),
      c.review_overdue > 0 && t("late", { count: c.review_overdue }),
    ].filter(Boolean).join(" · ")}</li>)}</ul> : null}
    {r.above.length > 0 ? <><p>{t("aboveTitle")}</p><ul className="dossier-list">{r.above.map((x, i) => <li key={i}><strong>{x.title}</strong>: {t("aboveLine", { category: k(`categories.${x.category}`), level: english ? x.en : x.es, treatment: k(`evaluation.treatments.${x.treatment}`) })}</li>)}</ul></> : null}
    {r.undecided > 0 ? <p>{t("undecided", { count: r.undecided })}</p> : null}
  </>;
}

/** Everything on risk that a report or a review shows: the register, then the analyses of systems. */
export function RiskSection({ register, risks }: { register: RegisterFacts | null; risks: RiskFact[] }) {
  const t = useTranslations("governance.risks");
  return <>
    {register ? <RegisterList register={register} /> : null}
    {register && risks.length > 0 ? <p>{t("analyses")}</p> : null}
    {risks.length > 0 ? <RiskFacts risks={risks} /> : null}
  </>;
}

/** Each analysis with its residual risk by the levels of its own method; no overall figure (ADR-005). */
function RiskFacts({ risks }: { risks: RiskFact[] }) {
  const t = useTranslations("governance.risks");
  const english = useLocale() === "en";
  const format = useFormatter();
  const day = useDay();
  return <ul className="dossier-list">{risks.map((r) => <li key={r.id}>
    <strong>{r.title}</strong> ({r.method_name}): {r.levels.length > 0
      ? format.list(r.levels.map((l) => t("level", { level: english ? l.en : l.es, threats: l.threats })), { type: "conjunction" }) : t("noLevels")}.{" "}
    {r.accepted_on && r.review_on ? t(r.overdue ? "reviewOverdue" : "accepted", { accepted: day(r.accepted_on), review: day(r.review_on) }) : t("notAccepted")}
    {r.incomplete > 0 ? <> {t("incomplete", { count: r.incomplete })}</> : null}
  </li>)}</ul>;
}
