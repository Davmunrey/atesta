"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { FrameworkMappingTable } from "@/components/framework-mapping";
import { PAGES } from "@/components/public/site-map";
import { legalEntity } from "@/content/legal-entity";
import type { LandingCatalog } from "@/lib/catalog/landing";
import { IncidentView, RecordsView } from "./moment-views";
import { Story } from "./story";
import { CATEGORIES, type CategoryIndex } from "./story-parts";
import { SampleLabelled } from "./view-frame";

const QUESTIONS = ["certify", "category", "decide", "connect", "review", "cost", "today"] as const;

/**
 * The public landing (landing-legal spec; amendment A6, issue 588): the story of the 73 measures,
 * then what keeps the record alive between audits, the other frameworks, the doubts a buyer has
 * before writing, and the request. The request carries the category the visitor picked.
 */
export function LandingPage({ catalog }: { catalog: LandingCatalog }) {
  const t = useTranslations("landing");
  const [category, setCategory] = useState<CategoryIndex | null>(null);
  const subject = category === null ? t("mail.subject") : t("mail.subjectCategory", { category: CATEGORIES[category] });
  const mail = `mailto:${legalEntity.email}?subject=${encodeURIComponent(subject)}`;
  return (
    <main id="content" tabIndex={-1} className="landing landing-story">
      <Story catalog={catalog} category={category ?? 1} onCategory={setCategory} mail={mail} />

      <section className="landing-band landing-cycle" aria-labelledby="cycle-title">
        <div className="landing-band-copy">
          <h2 id="cycle-title" className="landing-h2">{t("cycle.title")}</h2>
          <div>
            <p className="landing-statement">{t("cycle.body")}</p>
            <p className="story-source"><a href="https://www.boe.es/buscar/act.php?id=BOE-A-2022-7191#a3-3">{t("cycle.source")}</a> <span className="story-sample">{t("sample")}</span></p>
          </div>
        </div>
        <SampleLabelled.Provider value><div className="landing-cycle-views"><RecordsView /><IncidentView /></div></SampleLabelled.Provider>
      </section>

      <section className="landing-band landing-split" aria-labelledby="frameworks-title">
        <div className="landing-band-copy">
          <h2 id="frameworks-title" className="landing-h2">{t("frameworks.title")}</h2>
          <p className="landing-statement">{t("frameworks.body")}</p>
          <p className="landing-consultancies">{t("frameworks.consultancies")}{PAGES.consultoras
            ? <> <a href="/consultoras">{t("frameworks.consultanciesLink")}</a></> : null}</p>
        </div>
        <FrameworkMappingTable mapping={catalog.mapping} />
      </section>

      <section className="landing-band landing-split" aria-labelledby="questions-title">
        <h2 id="questions-title" className="landing-h2">{t("questions.title")}</h2>
        <div className="landing-questions">{QUESTIONS.map((key) => <details key={key}>
          <summary>{t(`questions.${key}.q`)}</summary>
          <p>{t(`questions.${key}.a`)}</p>
        </details>)}</div>
      </section>

      <section className="landing-close landing-close-accent" aria-labelledby="landing-close">
        <h2 id="landing-close" className="landing-close-title">{t("close.title")}</h2>
        <div>
          <p className="landing-close-body">{t("close.body")}</p>
          <a href={mail} className="landing-cta">{t("requestAccess")}</a>
          <p className="landing-close-mail">{legalEntity.email}</p>
        </div>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
