"use client";

import { useTranslations } from "next-intl";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { AsksCard } from "@/components/landing/rehearsal-story";
import { PageIndex } from "@/components/public/page-index";
import { RehearsalTry } from "@/components/public/rehearsal-try";
import { legalEntity } from "@/content/legal-entity";
import type { HomeCatalog } from "@/lib/catalog/frameworks";

const POINTS = ["p1", "p2", "p3"] as const;
const MEASURES = ["m1", "m2", "m3", "m4", "m5"] as const;
const RECORDS = ["r1", "r2", "r3", "r4", "r5"] as const;
const NEVER = ["n1", "n2", "n3", "n4", "n5"] as const;

/** /simulacro (landing-legal amendment A9, issue 712): the rules of `audit-rehearsal.md`, for whoever wants to
 *  check them. The cards are the home's own; the copy beside each carries its meaning. */
export function RehearsalPage({ catalog }: { catalog: HomeCatalog }) {
  const t = useTranslations("simulacro");
  const landing = useTranslations("landing");
  const mail = `mailto:${legalEntity.email}?subject=${encodeURIComponent(landing("mail.subject"))}`;
  return (
    <main id="content" tabIndex={-1} className="landing rehearsal-page">
      <section className="page-hero" aria-labelledby="simulacro-title">
        <div className="page-hero-copy">
          <h1 id="simulacro-title" className="landing-title">{t.rich("title", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")}</p>
          <div className="landing-actions"><a href="#probar" className="landing-cta">{t("start")}</a>
            {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a document load, as in the public header */}
            <a href="/#como-funciona" className="landing-signin">{t("home")}</a></div>
        </div>
        <PageIndex items={[{ id: "probar", label: t("try.title") }, { id: "muestra", label: t("draw.title") }, { id: "preguntas", label: t("asks.title") }, { id: "respuestas", label: t("answer.title") }, { id: "limites", label: t("never.title") }]} />
      </section>

      <section id="probar" className="page-band framework-split" aria-labelledby="probar-title">
        <div className="page-band-copy">
          <h2 id="probar-title" className="landing-h2">{t("try.title")}</h2>
          <p className="product-body">{t("try.body")}</p>
          <p className="lv-legend">{t("try.note")}</p>
          <p><span className="story-sample">{landing("sample")}</span></p>
        </div>
        <RehearsalTry />
      </section>

      <section id="muestra" className="page-band" aria-labelledby="muestra-title">
        <h2 id="muestra-title" className="landing-h2">{t("draw.title")}</h2>
        <ul className="landing-steps">{POINTS.map((k) => <li key={k}>
          <h3 className="landing-step-title">{t(`draw.${k}.title`)}</h3>
          <p className="landing-step-body">{t(`draw.${k}.body`)}</p>
        </li>)}</ul>
      </section>

      <section id="preguntas" className="page-band framework-split" aria-labelledby="preguntas-title">
        <div className="page-band-copy">
          <h2 id="preguntas-title" className="landing-h2">{t("asks.title")}</h2>
          <p className="product-body">{t("asks.body")}</p>
          <p className="lv-legend">{t("asks.year")}</p>
        </div>
        <div className="rehearsal-rules">
          <AsksCard catalog={catalog} />
          <div className="sec-lists">
            <div><h3 className="sec-list-title">{t("asks.measures")}</h3><ul className="product-points">{MEASURES.map((k) => <li key={k}>{t(`asks.${k}`)}</li>)}</ul></div>
            <div><h3 className="sec-list-title">{t("asks.records")}</h3><ul className="product-points">{RECORDS.map((k) => <li key={k}>{t(`asks.${k}`)}</li>)}</ul></div>
          </div>
        </div>
      </section>

      <section id="respuestas" className="page-band framework-split" aria-labelledby="respuestas-title">
        <h2 id="respuestas-title" className="landing-h2">{t("answer.title")}</h2>
        <p className="product-body">{t("answer.body")}</p>
      </section>

      <section id="limites" className="page-band framework-split" aria-labelledby="limites-title">
        <h2 id="limites-title" className="landing-h2">{t("never.title")}</h2>
        <ul className="product-points sec-never-list">{NEVER.map((k) => <li key={k}>{t(`never.${k}`)}</li>)}</ul>
      </section>

      <section className="landing-close landing-close-accent" aria-labelledby="simulacro-close">
        <h2 id="simulacro-close" className="landing-close-title">{landing("close.title")}</h2>
        <div>
          <p className="landing-close-body">{landing("close.body")}</p>
          <div className="landing-actions"><a href={mail} className="landing-cta">{landing("requestAccess")}</a></div>
          <p className="landing-close-mail">{legalEntity.email}</p>
        </div>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
