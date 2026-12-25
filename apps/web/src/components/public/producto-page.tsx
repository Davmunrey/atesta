"use client";

import { useTranslations } from "next-intl";
import type { ComponentType } from "react";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { BrandMark } from "@atesta/ui/brand-mark";
import { ApiView, AssistantView, DossierView, IncidentView, MeasureView, RecordsView } from "@/components/landing/moment-views";
import { VIEWS } from "@/components/landing/breadth";
import { AnswersCard } from "@/components/landing/rehearsal-story";
import { ViewFrame } from "@/components/landing/view-frame";
import { PageIndex } from "@/components/public/page-index";
import fixture from "@/content/landing-fixture.json";
import { legalEntity } from "@/content/legal-entity";
import type { HeroMeasure } from "@/lib/catalog/ens-story";

type Section = { id: string; key: string; View: ComponentType<{ measure: HeroMeasure }>; register?: boolean };
/** The product in chapters (A9, issue 711), at the anchors the header menus use. A register takes its name and its
 *  line from the home's own (A7), so the two never differ. */
const CHAPTERS: { key: "assess" | "run" | "respond" | "prove" | "integrate"; sections: Section[] }[] = [
  { key: "assess", sections: [{ id: "autoevaluacion", key: "assess", View: MeasureView }] },
  { key: "run", sections: [
    { id: "plan", key: "plan", View: VIEWS.plan, register: true },
    { id: "riesgos", key: "risks", View: VIEWS.risks, register: true },
    { id: "proveedores", key: "suppliers", View: VIEWS.suppliers, register: true },
    { id: "registros", key: "routines", View: RecordsView },
    { id: "continuidad", key: "continuity", View: VIEWS.continuity, register: true },
    { id: "auditorias", key: "audits", View: VIEWS.audits, register: true },
    { id: "gobierno", key: "governance", View: VIEWS.governance, register: true },
    { id: "privacidad", key: "privacy", View: VIEWS.privacy, register: true },
  ] },
  { key: "respond", sections: [{ id: "incidentes", key: "incidents", View: IncidentView }] },
  { key: "prove", sections: [
    { id: "simulacro", key: "simulacro", View: () => <AnswersCard /> },
    { id: "dossier", key: "dossier", View: DossierView },
    { id: "informe", key: "report", View: VIEWS.report, register: true },
  ] },
  { key: "integrate", sections: [{ id: "asistente", key: "assistant", View: AssistantView }, { id: "api", key: "api", View: ApiView }] },
];
const SECTIONS = CHAPTERS.flatMap((c) => c.sections);
const POINTS = ["p1", "p2", "p3"] as const;

/** /producto (landing-legal amendment A3): each capability with its product view. The
 *  self-assessment is the shared measure sheet the landing's hero shows (A4). */
export function ProductoPage({ measure }: { measure: HeroMeasure }) {
  const t = useTranslations("producto");
  const landing = useTranslations("landing");
  const registers = useTranslations("landing.breadth");
  const mail = `mailto:${legalEntity.email}`;
  return (
    <main id="content" tabIndex={-1} className="landing product-page">
      <section className="page-hero" aria-labelledby="producto-title">
        <div className="page-hero-copy">
          <h1 id="producto-title" className="landing-title">{t.rich("title", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")}</p>
          <div className="landing-actions"><a href={mail} className="landing-cta">{landing("requestAccess")}</a><a href="/ens" className="landing-signin">{t("ens")}</a></div>
        </div>
        <PageIndex items={CHAPTERS.map((c) => ({ id: c.sections[0]!.id, label: t(`chapters.${c.key}`) }))} />
      </section>

      {SECTIONS.map(({ id, key, View, register }) => (
        <section key={id} id={id} className={`product-section${register ? " product-register" : ""}`} aria-labelledby={`${id}-title`}>
          <div className="product-copy">
            <h2 id={`${id}-title`} className="landing-h2">{register ? registers(`${key as "plan"}.title`) : t(`${key as "assess"}.title`)}</h2>
            <p className="product-body">{register ? registers(`${key as "plan"}.line`) : t(`${key as "assess"}.body`)}</p>
            {key === "simulacro" ? <p><a href="/simulacro" className="landing-signin">{t("simulacro.link")}</a></p>
              : register ? null : <ul className="product-points">{POINTS.map((p) => <li key={p}>{t(`${key as "assess"}.${p}`)}</li>)}</ul>}
          </div>
          <div className="product-view">{register
            ? <ViewFrame label={registers(`${key as "plan"}.title`)} context={fixture.organization}><div className="lv-body"><View measure={measure} /></div></ViewFrame>
            : key === "simulacro" ? <figure aria-label={t("simulacro.title")}><View measure={measure} /><figcaption className="story-sample">{landing("sample")}</figcaption></figure>
            : <View measure={measure} />}</div>
        </section>
      ))}

      <section className="landing-close" aria-labelledby="producto-close">
        <BrandMark className="landing-close-seal" />
        <h2 id="producto-close" className="landing-close-title">{t("close")}</h2>
        <a href={mail} className="landing-cta landing-cta-ink">{landing("requestAccess")}</a>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
