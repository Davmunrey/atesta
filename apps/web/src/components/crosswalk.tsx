"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import type { Crosswalk } from "@/lib/api/register-hooks";
import { CatalogReference } from "./catalog-reference";
import { useGuideReference } from "./expected-evidence";
import { AssessmentState } from "./measure-sheet";

type Item = Crosswalk["items"][number];
export type CrosswalkLevel = Item["level"];
export type CrosswalkFilter = { framework: string; level: CrosswalkLevel } | null;
const levels = ["analogous", "partial", "none"] as const;

export function matchesCrosswalk(crosswalks: Crosswalk[], code: string, filter: CrosswalkFilter): boolean {
  if (!filter) return true;
  const items = crosswalks.find((c) => c.framework_key === filter.framework)?.items ?? [];
  return items.some((item) => item.code === code && item.level === filter.level);
}

/** What another framework already prepares (framework-crosswalk spec): the published guide's levels
 *  as filters over the measures below. Context only; it never changes an assessment. */
export function CrosswalkFilters({ crosswalk, value, onChange }: { crosswalk: Crosswalk; value: CrosswalkFilter; onChange: (value: CrosswalkFilter) => void }) {
  const t = useTranslations("crosswalk");
  const format = useFormatter();
  const english = useLocale() === "en";
  const name = crosswalk.framework_name;
  const active = value?.framework === crosswalk.framework_key ? value.level : null;
  // Only some teams come from the other framework: one line, which says what it filters while it does.
  return <details className="crosswalk row-section">
    <summary>{t("title", { name })}{active ? ` · ${t(`levels.${active}`)}` : null}</summary>
    <p className="text-sm text-muted">{t("intro", { name })} {crosswalk.readable ? null : t("closed", { name })}</p>
    <div role="group" aria-label={t("filter", { name })} className="requirement-filters">
      {levels.map((level) => <button key={level} type="button" className="dashboard-button" aria-pressed={active === level}
        onClick={() => onChange(active === level ? null : { framework: crosswalk.framework_key, level })}>
        {t(`levels.${level}`)} <span>{crosswalk.items.filter((item) => item.level === level).length}</span>
      </button>)}
    </div>
    <details className="row-section"><summary>{t("about")}</summary>
      <p className="text-sm">{english ? crosswalk.limits_en : crosswalk.limits_es}</p>
      <p className="text-sm text-muted">{crosswalk.reviewed_by && crosswalk.reviewed_on
        ? t("reviewed", { name: crosswalk.reviewed_by, date: format.dateTime(new Date(`${crosswalk.reviewed_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" }) })
        : t("candidate")}</p>
      <p className="text-sm">{t("source")}: <CatalogReference value={crosswalk.source} /></p>
    </details>
  </details>;
}

/** One measure's related references, with what the organization recorded for each. */
export function CrosswalkRow({ crosswalk, code }: { crosswalk: Crosswalk; code: string }) {
  const t = useTranslations("crosswalk");
  const cite = useGuideReference();
  const english = useLocale() === "en";
  const item = crosswalk.items.find((i) => i.code === code);
  if (!item) return null;
  const note = english ? item.note_en : item.note_es;
  return <details className="row-section crosswalk-row">
    <summary>{t("row", { name: crosswalk.framework_name, level: t(`levels.${item.level}`) })}</summary>
    <p className="text-sm">{t(`meaning.${item.level}`, { name: crosswalk.framework_name })}</p>
    {item.related.length > 0 ? <ul>{item.related.map((r) => <li key={r.code}>
      <span><span className="requirement-code">{r.code}</span> {english ? r.title_en : r.title_es}{r.main ? <span className="text-muted"> · {t("main")}</span> : null}</span>
      {!crosswalk.readable ? null : r.state ? <AssessmentState state={r.state} /> : <span className="text-sm text-muted">{t("unrecorded")}</span>}
    </li>)}</ul> : null}
    {note ? <p className="text-sm">{note}</p> : null}
    <p className="text-sm text-muted">{item.refs.map(cite).join("; ")}</p>
  </details>;
}
