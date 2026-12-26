"use client";

import { useTranslations } from "next-intl";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { legalEntity } from "@/content/legal-entity";
import type { HomeCatalog } from "@/lib/catalog/frameworks";
import { CHECKS } from "@/components/public/site-map";
import { Breadth } from "./breadth";
import { RehearsalStory } from "./rehearsal-story";

const QUESTIONS = ["rehearsal", "certify", "several", "decide", "connect", "excel", "review", "cost", "today"] as const;
const READERS = ["company", "consultancy", "auditor"] as const;

/**
 * The public home (landing-legal spec; amendment A8, issue 706): an audit rehearsal told by the page's
 * scroll, a page for each framework, the registers (A7), why Grulla for each reader, the doubts a
 * buyer has before writing, and the request. The ENS has its own story on /ens.
 */
export function LandingPage({ catalog }: { catalog: HomeCatalog }) {
  const t = useTranslations("landing");
  const names = useTranslations("landing.view.map.names");
  const mail = `mailto:${legalEntity.email}?subject=${encodeURIComponent(t("mail.subject"))}`;
  return (
    <main id="content" tabIndex={-1} className="landing landing-story">
      <RehearsalStory catalog={catalog} mail={mail} />

      <section className="landing-band" id="frameworks" aria-labelledby="frameworks-list-title">
        <div className="landing-band-copy wide-head">
          <h2 id="frameworks-list-title" className="landing-h2">{t("frameworks.title")}</h2>
          <p className="landing-statement">{t("frameworks.body")}</p>
        </div>
        <div>
          <ul className="framework-links">{catalog.frameworks.map((f) => <li key={f.key}><a href={f.href}>
            <strong>{names(f.pack as "nis2")}</strong>
            <span>{t(`frameworks.lines.${f.pack as "nis2"}`)}</span>
            <small>{t("frameworks.count", { count: f.count })}</small>
          </a></li>)}</ul>
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a document load, as every public link */}
          <p className="story-note framework-links-note">{t("frameworks.note")} <a href="/frameworks">{t("frameworks.compare")}</a></p>
        </div>
      </section>

      <Breadth />

      <section className="landing-band landing-why" aria-labelledby="why-title">
        <h2 id="why-title" className="landing-h2">{t("why.title")}</h2>
        <ul>{READERS.map((key) => <li key={key}>
          <p className="why-who">{t(`why.${key}.who`)}</p>
          <div>
            <h3 className="why-claim">{t(`why.${key}.claim`)}</h3>
            <p className="why-body">{t(`why.${key}.body`)}{key === "consultancy" ? <> <a href="/consultancies">{t("why.consultancy.link")}</a></> : null}</p>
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
          <div className="landing-actions"><a href={mail} className="landing-cta">{t("requestAccess")}</a><a href={CHECKS[0]!.href} className="landing-signin">{t("close.diagnosis")}</a></div>
          <p className="landing-close-mail">{legalEntity.email}</p>
        </div>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
