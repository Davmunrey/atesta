"use client";

import { useTranslations } from "next-intl";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { BrandMark } from "@atesta/ui/brand-mark";
import { PageIndex } from "@/components/public/page-index";

/** The topics are anchors the console links to: a renamed one breaks those links. */
export const HELP_TOPICS = [
  { id: "start", questions: ["q1", "q2", "q3"] }, { id: "people", questions: ["q1", "q2", "q3", "q4"] }, { id: "measures", questions: ["q1", "q2", "q3"] },
  { id: "evidence", questions: ["q1", "q2", "q3"] }, { id: "auditor", questions: ["q1", "q2", "q3", "q4"] }, { id: "trial", questions: ["q1", "q2"] },
  { id: "leaving", questions: ["q1", "q2", "q3", "q4", "q5"] },
] as const;

/** /help (landing-legal amendment A9, issue 713): what the product does today, by topic. */
export function HelpPage() {
  const t = useTranslations("help");
  return (
    <main id="content" tabIndex={-1} className="landing help-page">
      <section className="page-hero" aria-labelledby="help-title">
        <div className="page-hero-copy">
          <h1 id="help-title" className="landing-title">{t.rich("title", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")}</p>
          <div className="landing-actions"><a href="/contact" className="landing-cta">{t("contact")}</a></div>
        </div>
        <PageIndex items={HELP_TOPICS.map(({ id }) => ({ id, label: t(`topics.${id}.title`) }))} />
      </section>

      {HELP_TOPICS.map(({ id, questions }) => <section key={id} id={id} className="page-band framework-split help-topic" aria-labelledby={`${id}-title`}>
        <h2 id={`${id}-title`} className="landing-h2">{t(`topics.${id}.title`)}</h2>
        <div className="landing-questions">{questions.map((q) => <details key={q}>
          <summary>{t(`topics.${id}.${q as "q1"}.q`)}</summary>
          <p>{t.rich(`topics.${id}.${q as "q1"}.a`, { link: (chunks) => <a href="/verify" className="text-link underline">{chunks}</a> })}</p>
        </details>)}</div>
      </section>)}

      <section className="landing-close" aria-labelledby="help-close">
        <BrandMark className="landing-close-seal" />
        <h2 id="help-close" className="landing-close-title">{t("close")}</h2>
        <a href="/contact" className="landing-cta landing-cta-ink">{t("contact")}</a>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
