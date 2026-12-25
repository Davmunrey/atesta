"use client";

import { useTranslations } from "next-intl";
import { type ReactNode, useState } from "react";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { BrandMark } from "@atesta/ui/brand-mark";
import { IncidentView, RecordsView } from "@/components/landing/moment-views";
import { Story } from "@/components/landing/story";
import { CATEGORIES, type CategoryIndex } from "@/components/landing/story-parts";
import { SampleLabelled } from "@/components/landing/view-frame";
import { CategoryQuestions } from "@/components/public/category-questions";
import { legalEntity } from "@/content/legal-entity";
import type { EnsCatalog } from "@/lib/catalog/ens";
import type { EnsStoryCatalog } from "@/lib/catalog/ens-story";
import { toFragment } from "@/lib/diagnosis";

const rule = (value: string) => (value === "aplica" ? "applies" : value === "n.a." ? "none" : "reinforced");

/** /ens (landing-legal amendments A3 and A8): the story of the 73 measures (A6), the audit cycle, then the
 *  categories, the questions and the whole list, every official word read from the catalog pack at build
 *  time (CLAUDE.md rule 10). The request carries the category the visitor picked. */
export function EnsPage({ catalog, story }: { catalog: EnsCatalog; story: EnsStoryCatalog }) {
  const t = useTranslations("ens");
  const landing = useTranslations("landing");
  const [levels, setLevels] = useState("");
  const [category, setCategory] = useState<CategoryIndex | null>(null);
  const subject = category === null ? landing("mail.subject") : landing("mail.subjectCategory", { category: CATEGORIES[category] });
  const mail = `mailto:${legalEntity.email}?subject=${encodeURIComponent(subject)}`;
  const total = catalog.frameworks.reduce((n, f) => n + f.groups.reduce((m, g) => m + g.measures.length, 0), 0);
  const es = (chunks: ReactNode) => <strong lang="es">{chunks}</strong>;
  return (
    <main id="content" tabIndex={-1} className="landing landing-story ens-page">
      <Story catalog={story} category={category ?? 1} onCategory={setCategory} mail={mail} />

      <section className="landing-band landing-cycle" aria-labelledby="cycle-title">
        <div className="landing-band-copy">
          <h2 id="cycle-title" className="landing-h2">{t("cycle.title")}</h2>
          <div>
            <p className="landing-statement">{t("cycle.body")}</p>
            <p className="story-source"><a href="https://www.boe.es/buscar/act.php?id=BOE-A-2022-7191#a3-3">{t("cycle.source")}</a> <span className="story-sample">{landing("sample")}</span></p>
          </div>
        </div>
        <SampleLabelled.Provider value><div className="landing-cycle-views"><RecordsView /><IncidentView /></div></SampleLabelled.Provider>
      </section>

      <section id="categorias" className="page-band ens-categories" aria-labelledby="categories-title">
        <div className="page-band-copy">
          <h2 id="categories-title" className="landing-h2">{t("categories.title")}</h2>
          <p className="product-body">{t("categories.body")}</p>
        </div>
        <ol className="ens-scale">{catalog.columns.map((column) => {
          const [category = "", level = ""] = column.split(" · ");
          return <li key={column} data-category={category}><span>{t.rich("categories.step", { level, category, l: es, c: es })}</span></li>;
        })}</ol>
      </section>

      <section id="categoria" className="page-band ens-chooser" aria-labelledby="chooser-title">
        <div className="page-band-copy">
          <h2 id="chooser-title" className="landing-h2">{t("chooser.title")}</h2>
          <p className="product-body">{t("chooser.body")}</p>
          <p className="lv-legend">{t("chooser.note")}</p>
        </div>
        <CategoryQuestions onAnswers={({ picked }) => setLevels(toFragment(picked))} after={<a href={`/diagnostico#${levels}`} className="text-link underline">{t("chooser.measures")}</a>} />
      </section>

      <section id="medidas" className="page-band ens-measures" aria-labelledby="measures-title">
        <div className="page-band-copy">
          <h2 id="measures-title" className="landing-h2">{t("measures.title", { count: total })}</h2>
          <p className="product-body">{t("measures.body")} <a href={catalog.source} className="text-link underline">{t("source")}</a></p>
        </div>
        <div className="ens-frameworks">{catalog.frameworks.map((framework, f) => (
          <div key={framework.prefix} className="ens-framework">
            <h3 className="ens-framework-title"><span className="lv-code">{framework.prefix}</span> <span lang="es">{framework.title}</span></h3>
            {framework.groups.map((group, g) => (
              <details key={group.prefix} className="ens-group" open={f === 0 && g === 0}>
                <summary>{group.prefix === framework.prefix ? null : <><span className="lv-code">{group.prefix}</span> <span lang="es">{group.title}</span> </>}<span className="ens-count">{t("measures.count", { count: group.measures.length })}</span></summary>
                <div className="table-region ens-table" role="region" tabIndex={0} aria-label={`${group.prefix} · ${group.title}`}>
                  <table>
                    <thead><tr>
                      <th scope="col">{t("measures.code")}</th><th scope="col">{t("measures.measure")}</th><th scope="col">{t("measures.dimensions")}</th>
                      {catalog.columns.map((column) => <th key={column} scope="col" lang="es">{column}</th>)}
                    </tr></thead>
                    <tbody>{group.measures.map((m) => (
                      <tr key={m.code}>
                        <th scope="row"><a href={m.source} className="lv-code">{m.code}</a></th>
                        <td lang="es">{m.title}</td>
                        <td lang="es" data-label={t("measures.dimensions")}>{m.dimensions}</td>
                        {m.rules.map((value, n) => <td key={n} lang="es" data-rule={rule(value)} data-label={catalog.columns[n]}>{value}</td>)}
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
              </details>
            ))}
          </div>
        ))}</div>
      </section>

      <section className="landing-close" aria-labelledby="ens-close">
        <BrandMark className="landing-close-seal" />
        <h2 id="ens-close" className="landing-close-title">{t("close")}</h2>
        <div className="landing-actions"><a href={mail} className="landing-cta landing-cta-ink">{landing("requestAccess")}</a><a href="/producto" className="landing-signin">{t("product")}</a></div>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
