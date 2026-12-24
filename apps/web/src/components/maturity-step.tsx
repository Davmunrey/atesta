"use client";

import { useLocale, useTranslations } from "next-intl";
import { useId } from "react";
import { maturityCsvUrl, useMaturity, type MaturityReport, type Register } from "@/lib/api/register-hooks";
import { Fact, Facts } from "@atesta/ui/facts";
import { LoadError, Loading } from "@atesta/ui/page-frame";
import { percent } from "@atesta/ui/format";
import { useGuideReference } from "./expected-evidence";

type Scale = NonNullable<Register["maturity_scale"]>;
type Index = NonNullable<MaturityReport["maturity"]>;

/** The two indices of the pack's guide, from levels people recorded (status-report-exchange spec).
 *  A figure with levels missing says so: it is never shown as final. */
export function MaturityStep({ orgId, frameworkKey, scale }: { orgId: string; frameworkKey: string; scale: Scale }) {
  const t = useTranslations("register.maturity");
  const locale = useLocale();
  const cite = useGuideReference();
  const query = useMaturity(orgId, frameworkKey);
  const report = query.data;
  const figure = (name: "maturity" | "compliance", index: Index) => <Fact label={t(name)}>
    <strong className="tabular-nums">{index.value === null ? "—" : percent(locale, index.value)}</strong>{" "}
      <span className="text-sm text-muted">{t(index.rated < index.total ? "partial" : "complete", { rated: index.rated, count: index.total, target: percent(locale, index.target) })}</span>
  </Fact>;
  return <>
    <h3>{t("title")}</h3>
    <p className="text-sm text-muted">{t("help")}</p>
    {query.isPending ? <Loading label={t("loading")} /> : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <>
      {report!.maturity && report!.compliance ? <div className="mt-3"><Facts>
        {figure("maturity", report!.maturity)}
        {figure("compliance", report!.compliance)}
      </Facts></div> : <p>{t("noCategory")}</p>}
      {report!.undecided > 0 ? <p className="text-sm text-muted">{t("undecided", { count: report!.undecided })}</p> : null}
    </>}
    <p className="export-links"><a className="dashboard-button" href={maturityCsvUrl(orgId, frameworkKey, locale)} download>{t("csv")}</a></p>
    <p className="mt-3 text-sm text-muted">{t("source", { refs: scale.refs.map(cite).join("; ") })} {scale.reviewed_by ? null : t("candidate")}</p>
  </>;
}

/** The level of one measure, chosen by a person; Atesta never proposes one (ADR-005). */
export function MaturityField({ scale, value, onChange }: { scale: Scale; value: string | null; onChange: (value: string | null) => void }) {
  const t = useTranslations("register.maturity");
  const label = useMaturityLabel(scale);
  const id = useId();
  return <>
    <label htmlFor={id}>{t("level")}</label>
    <select id={id} value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
      <option value="">{t("noLevel")}</option>
      {scale.levels.map((l) => <option key={l.key} value={l.key}>{label(l.key)}</option>)}
    </select>
  </>;
}

export function useMaturityLabel(scale: Scale | null | undefined) {
  const english = useLocale() === "en";
  return (key: string) => {
    const level = scale?.levels.find((l) => l.key === key);
    return level ? `${level.key} · ${english ? level.en : level.es}` : key;
  };
}
