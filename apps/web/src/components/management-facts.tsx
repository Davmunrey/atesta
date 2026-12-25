"use client";

import Link from "next/link";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import type { ObjectiveSummary, RegisterFacts, RiskFact } from "@/lib/api/governance";
import { orgObjective } from "@/lib/org";
import { Badge } from "@atesta/ui/badge";
import { percent } from "@atesta/ui/format";
import { type Entry, useManagementText, useObjectiveState } from "@/lib/management-text";
import { useDay } from "./record-facts";

/** A value with its unit, and a target as "at least 90 %". */
export function useAmounts() {
  const t = useTranslations("governance.objectives");
  const format = useFormatter();
  const locale = useLocale();
  const amount = (value: number, unit: string) => unit === "%" ? percent(locale, value) : `${format.number(value, { maximumFractionDigits: 2 })} ${unit}`;
  return { amount, target: (o: Pick<ObjectiveSummary, "direction" | "target" | "unit">) => t(`targets.${o.direction}`, { value: amount(o.target, o.unit) }) };
}

export function ObjectiveStatus({ objective }: { objective: ObjectiveSummary }) {
  const { state, text } = useObjectiveState()(objective);
  return <Badge state={state}>{text}</Badge>;
}

/** The objectives, each with its last value against its target. `orgId` links each one to its page. Kept figures (`live` false)
 *  say how an objective ended, never a state that depends on today. */
export function ObjectivesTable({ objectives, label, orgId, live = true }: { objectives: ObjectiveSummary[]; label: string; orgId?: string; live?: boolean }) {
  const t = useTranslations("governance.objectives");
  const day = useDay();
  const { amount, target } = useAmounts();
  const g = useTranslations("governance");
  const states = live || objectives.some((o) => o.outcome);
  return <div className="table-region" role="group" aria-label={g("tableOf", { name: label })} tabIndex={0}><table className="w-full text-left">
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

/** Titles and what each says, as a list. */
function Entries({ entries }: { entries: Entry[] }) {
  return entries.length === 0 ? null : <ul className="dossier-list">{entries.map(([title, detail], i) => <li key={i}><strong>{title}</strong>: {detail}</li>)}</ul>;
}

/** Everything on risk that a report or a review shows: the open risks by category, those above
 *  management's limit, then the analyses of systems; no overall figure (ADR-005). */
export function RiskSection({ register, risks }: { register: RegisterFacts | null; risks: RiskFact[] }) {
  const t = useTranslations("governance.risks");
  const text = useManagementText();
  return <>
    {register ? <>
      <Entries entries={text.categories(register)} />
      {register.above.length > 0 ? <><p>{t("aboveTitle")}</p><Entries entries={text.above(register)} /></> : null}
      {register.undecided > 0 ? <p>{t("undecided", { count: register.undecided })}</p> : null}
    </> : null}
    {register && risks.length > 0 ? <p>{t("analyses")}</p> : null}
    <Entries entries={text.analyses(risks)} />
  </>;
}
