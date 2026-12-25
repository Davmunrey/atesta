"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { FrameworkMappingTable } from "@/components/framework-mapping";
import { legalEntity } from "@/content/legal-entity";
import type { LandingCatalog } from "@/lib/catalog/landing";
import { Breadth } from "./breadth";
import { IncidentView, RecordsView } from "./moment-views";
import { Story } from "./story";
import { CATEGORIES, type CategoryIndex } from "./story-parts";
import { SampleLabelled } from "./view-frame";

const QUESTIONS = ["certify", "category", "decide", "connect", "excel", "review", "cost", "today"] as const;
const READERS = ["company", "consultancy", "auditor"] as const;

/**
 * The public landing (landing-legal spec; amendment A6, issue 588): the story of the 73 measures,
 * then what keeps the record alive between audits, the other registers and frameworks, why Atesta for
 * each reader (A7, issue 685), the doubts a buyer has before writing, and the request. The request carries the category the visitor picked.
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

      <Breadth />

      <section className="landing-band landing-split" aria-labelledby="frameworks-title">
        <div className="landing-band-copy">
          <h2 id="frameworks-title" className="landing-h2">{t("frameworks.title")}</h2>
          <p className="landing-statement">{t("frameworks.body")}</p>
        </div>
        <FrameworkMappingTable mapping={catalog.mapping} />
      </section>

      <section className="landing-band landing-why" aria-labelledby="why-title">
        <h2 id="why-title" className="landing-h2">{t("why.title")}</h2>
        <ul>{READERS.map((key) => <li key={key}>
          <p className="why-who">{t(`why.${key}.who`)}</p>
          <div>
            <h3 className="why-claim">{t(`why.${key}.claim`)}</h3>
            <p className="why-body">{t(`why.${key}.body`)}{key === "consultancy" ? <> <a href="/consultoras">{t("why.consultancy.link")}</a></> : null}</p>
          </div>
        </li>)}</ul>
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
          <div className="landing-actions"><a href={mail} className="landing-cta">{t("requestAccess")}</a><a href="/diagnostico" className="landing-signin">{t("close.diagnosis")}</a></div>
          <p className="landing-close-mail">{legalEntity.email}</p>
        </div>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
