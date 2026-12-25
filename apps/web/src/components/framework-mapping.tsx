"use client";

import { useLocale, useTranslations } from "next-intl";
import type { FrameworkMapping } from "@/lib/catalog/frameworks";

/**
 * One common control and the requirements it answers in each framework (DESIGN.md "Mapping table";
 * landing-legal A8), as a draft until a qualified person signs the mappings. A console data table
 * (`table-region`): it stacks by its own width on a phone. Titles stay in the source's language.
 */
export function FrameworkMappingTable({ mapping }: { mapping: FrameworkMapping }) {
  const t = useTranslations("landing.view.map");
  const english = useLocale() === "en";
  const control = english ? mapping.control.title_en : mapping.control.title_es;
  return <div className="table-region public-table" role="region" tabIndex={0} aria-label={t("caption", { control })}>
    <table>
      <caption>{t("caption", { control })}</caption>
      <thead><tr><th scope="col">{t("framework")}</th><th scope="col">{t("requirement")}</th></tr></thead>
      <tbody>{mapping.rows.map((row) => <tr key={row.framework}>
        <th scope="row">{t(`names.${row.framework as "nis2"}`)}</th>
        <td data-label={t("requirement")}><ul className="mapping-items">{row.items.map((r) => {
          const title = english && r.title_en ? r.title_en : r.title_es;
          return <li key={r.id}>{r.source ? <a href={r.source} className="lv-code">{r.label}</a> : <span className="lv-code">{r.label}</span>} <span lang={title === r.title_es ? "es" : "en"}>{title}</span></li>;
        })}</ul></td>
      </tr>)}</tbody>
    </table>
    <p className="text-sm text-muted">{t("note")}</p>
  </div>;
}
