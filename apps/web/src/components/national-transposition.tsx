"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import { Badge } from "@atesta/ui/badge";
import { Panel } from "@atesta/ui/page-frame";
import type { components } from "@/lib/api/schema";
import { countryName, titleLang } from "@/lib/member-states";
import { CatalogReference } from "./catalog-reference";
import { OfficialText } from "./measure-sheet";

type Transposition = components["schemas"]["Transposition"];
type MemberState = components["schemas"]["MemberStateStatus"];

/** Atesta's readers are in Spain: its line comes first, the other Member States on request. */
const READER = "ESP";

/** The national measures notified for a directive (nis2-transposition spec, issue 438): context
 *  with its date and source, never a requirement, a score or a claim that a country transposed it. */
export function NationalTransposition({ record }: { record: Transposition }) {
  const t = useTranslations("transposition");
  const locale = useLocale();
  const day = useDay();
  const reader = record.member_states.find((s) => s.country === READER);
  const others = record.member_states.filter((s) => s.country !== READER)
    .map((state) => ({ state, name: countryName(state.country, locale) })).sort((a, b) => a.name.localeCompare(b.name, locale));
  const context = record.national_context?.find((c) => c.country === READER);
  return <Panel title={t("heading")} description={t("caveat")} actions={record.reviewed_by ? null : <Badge severity="pending">{t("unreviewed")}</Badge>}>
    {reader ? <StateLine state={reader} name={countryName(READER, locale)} pulledOn={record.pulled_on} /> : null}
    {context ? <details className="catalog-disclosure"><summary>{t("context", { country: countryName(READER, locale) })}</summary>
      <p>{locale === "en" ? context.summary_en : context.summary_es}</p>
      {context.references?.length ? <><h3>{t("references")}</h3>
        <ul>{context.references.map((ref) => <li key={ref.id}><p lang={titleLang(READER)}>{ref.title}</p>
          <p className="text-sm text-muted"><span lang={titleLang(READER)}>{ref.section}</span> · <CatalogReference value={ref.url} /></p>
          <OfficialText text={ref.quote_es} lang="es" /></li>)}</ul></> : null}
      {context.authorities?.length ? <><h3>{t("authorities")}</h3>
        <ul>{context.authorities.map((a) => <li key={`${a.name}:${a.role}`}><span lang={titleLang(READER)}>{a.name} · {a.role}</span> · <CatalogReference value={a.source} /></li>)}</ul></> : null}
      <p className="text-sm text-muted">{t("checked", { date: day(context.checked_on) })}</p>
    </details> : null}
    <details className="catalog-disclosure"><summary>{t("others", { count: others.length })}</summary>
      <ul>{others.map(({ state, name }) => <li key={state.country}><StateLine state={state} name={name} pulledOn={record.pulled_on} /></li>)}</ul>
    </details>
    <p className="text-sm text-muted">{t("source", { date: day(record.pulled_on) })} · <a href={record.listing} className="text-link underline" target="_blank" rel="noopener noreferrer">{t("listing")}</a></p>
  </Panel>;
}

/** Dates in the record are calendar days: no time zone may move them. */
function useDay() {
  const format = useFormatter();
  return (value: string) => format.dateTime(new Date(`${value}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

function StateLine({ state, name, pulledOn }: { state: MemberState; name: string; pulledOn: string }) {
  const t = useTranslations("transposition");
  const day = useDay();
  if (!state.measures.length) return <p><strong>{name}</strong> · {t("noneNotified", { date: day(pulledOn) })}</p>;
  return <details><summary><strong>{name}</strong> · {t("notified", { count: state.measures.length })}</summary>
    <ul>{state.measures.map((m) => <li key={m.celex}>
      <a href={m.url} lang={titleLang(state.country)} className="text-link underline" target="_blank" rel="noopener noreferrer">{m.title}</a>
      <span className="block text-sm text-muted">{t("notifiedOn", { date: day(m.notified_on) })}</span></li>)}</ul>
  </details>;
}
