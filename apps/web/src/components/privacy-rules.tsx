"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import { type ReactNode, useId, useState } from "react";
import type { PrivacyRules, Rule } from "@/lib/api/privacy";

/** A day as written, or the local day of a moment. */
export function useDay() {
  const format = useFormatter();
  return (iso: string) => iso.length > 10 ? format.dateTime(new Date(iso), { dateStyle: "medium" }) : format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** A rule in the reader's language: Atesta's label, its citation and the official text. A text that
 *  exists only in Spanish stays in Spanish and says so (`lang`). */
export function useRule() {
  const english = useLocale() === "en";
  return (rule: Rule) => {
    const official = english ? rule.text_en ?? null : null;
    return { title: english ? rule.title_en : rule.title_es, cite: english ? rule.cite_en : rule.cite_es, text: official ?? rule.text_es, lang: english && !official ? "es" : undefined };
  };
}

export const ruleOf = (rules: Rule[] | undefined, key: string | null | undefined): Rule | undefined => rules?.find((r) => r.key === key);

/** The official text behind an option or a duty, one disclosure away. */
export function OfficialText({ rule, summary }: { rule: Rule | undefined; summary?: string }) {
  const t = useTranslations("privacy");
  const read = useRule();
  if (!rule) return null;
  const r = read(rule);
  return <div className="criteria"><details>
    <summary>{summary ?? t("whatItSays", { cite: r.cite })}</summary>
    <div lang={r.lang} className="criteria-text">{r.text.split("\n\n").map((p, i) => <p key={i}>{p}</p>)}</div>
    {summary ? <p className="text-sm text-muted">{r.cite}</p> : null}
  </details></div>;
}

/** A list of official options, with the text of the one chosen. */
export function RuleSelect({ label, name, rules, value, required, empty, onChange }: {
  label: ReactNode; name: string; rules: Rule[]; value?: string | null; required?: boolean; empty: string; onChange?: (key: string) => void;
}) {
  const id = useId();
  const read = useRule();
  const [chosen, setChosen] = useState(value ?? "");
  return <span className="routine-form-wide"><label htmlFor={id}>{label}</label>
    <select id={id} name={name} required={required} value={chosen} onChange={(e) => { setChosen(e.target.value); onChange?.(e.target.value); }}>
      <option value="" disabled={required}>{empty}</option>
      {rules.map((r) => { const o = read(r); return <option key={r.key} value={r.key}>{o.title} ({o.cite})</option>; })}
    </select>
    <OfficialText rule={ruleOf(rules, chosen)} /></span>;
}

/** What these pages are and are not: official texts, Atesta's own explanation, no legal review yet. */
export function LegalNotice({ rules }: { rules: PrivacyRules | undefined }) {
  const t = useTranslations("privacy");
  const english = useLocale() === "en";
  if (!rules) return null;
  return <div className="legal-notice" role="note">
    <p>{rules.reviewed_by ? t("reviewedBy", { name: rules.reviewed_by }) : t("pendingReview")}</p>
    <details><summary>{t("sources")}</summary>
      <ul className="dossier-list">{rules.sources.map((s) => <li key={s.url}><a href={s.url} className="text-link underline" rel="noopener noreferrer" target="_blank">{english ? s.name_en : s.name_es}</a></li>)}</ul>
    </details>
  </div>;
}
