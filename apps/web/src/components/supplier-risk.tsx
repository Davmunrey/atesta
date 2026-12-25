"use client";

import { useLocale, useTranslations } from "next-intl";
import type { Question, SupplierRiskLevel, SupplierRisk } from "@/lib/api/supplier-assessments";
import { Badge } from "@atesta/ui/badge";
import { percent } from "@atesta/ui/format";

const STATE = { low: "riskLow", medium: "riskMedium", high: "riskHigh", very_high: "riskVeryHigh" } as const satisfies Record<SupplierRiskLevel, string>;

/** `named` says "Riesgo alto" where nothing beside it says that the level is a risk. */
export function RiskBadge({ level, named = false }: { level: SupplierRiskLevel; named?: boolean }) {
  const t = useTranslations("assessments.risk");
  return <Badge state={STATE[level]}>{t(`${named ? "named" : "levels"}.${level}`)}</Badge>;
}

/** The level with everything behind it (supplier-assessment spec): both factors and why, and each answer that adds to the gap. */
export function RiskExplanation({ risk, questions }: { risk: SupplierRisk; questions: Question[] }) {
  const t = useTranslations("assessments.risk");
  const s = useTranslations("routines.suppliers");
  const locale = useLocale();
  return <div className="risk-explanation">
    <p className="supplier-risk-result"><RiskBadge level={risk.level} /><span>{t("product", { exposure: risk.exposure, gap: risk.gap_level, score: risk.score })}</span></p>
    <dl className="risk-factors">
      <div><dt>{t("exposure")}</dt><dd><strong className="tabular-nums">{t("ofFour", { value: risk.exposure })}</strong>
        <span>{t(risk.personal_data ? "exposureWithData" : "exposureNoData", { criticality: s(`criticalities.${risk.criticality}`), points: risk.exposure - Number(risk.personal_data) })}</span></dd></div>
      <div><dt>{t("gap")}</dt><dd><strong className="tabular-nums">{t("ofFour", { value: risk.gap_level })}</strong>
        <span>{t("gapWhy", { percent: percent(locale, risk.gap_percent) })}{risk.raised_by_essential ? <> {t("raised")}</> : null}</span></dd></div>
    </dl>
    <h3>{t("contributions")}</h3>
    {risk.contributions.length === 0 ? <p className="text-sm">{t("noGap")}</p>
      : <ol className="risk-contributions">{risk.contributions.map((c) => <li key={c.question}>
        <span className="wrap-anywhere">{t("question", { number: c.question })}. {questions[c.question - 1]?.text}</span>
        <span className="tabular-nums">{percent(locale, c.percent)}</span>
      </li>)}</ol>}
    <details className="risk-method"><summary>{t("method")}</summary>
      <ul>{(["exposure", "gap", "levels", "essential", "result"] as const).map((k) => <li key={k}>{t(`rules.${k}`, { ten: percent(locale, 10), thirty: percent(locale, 30), sixty: percent(locale, 60) })}</li>)}</ul>
      <p>{t("notADecision")}</p>
    </details>
  </div>;
}
