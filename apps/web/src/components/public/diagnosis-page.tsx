"use client";

import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { CopyButton } from "@/components/copy-button";
import { legalEntity } from "@/content/legal-entity";
import { PageTrail } from "@/components/public/page-trail";
import type { EnsCatalog } from "@/lib/catalog/ens";
import { applicableGroups, asSheet } from "@/lib/diagnosis";
import { type Answers, CategoryQuestions } from "./category-questions";

/** /ens-check (landing-legal amendment A7, issue 686): five questions, then the measures the
 *  official table asks for. The answers live in this component only: nothing is stored or sent. */
export function DiagnosisPage({ catalog }: { catalog: EnsCatalog }) {
  const t = useTranslations("ensCheck");
  const ens = useTranslations("ens");
  const landing = useTranslations("landing");
  const [answers, setAnswers] = useState<Answers | null>(null);
  // Someone who answered on /ens came for the list, so it is what they see first.
  const result = useRef<HTMLElement>(null);
  const [arrived, setArrived] = useState(false);
  useEffect(() => { if (arrived) result.current?.scrollIntoView?.(); }, [arrived]);
  const category = answers?.category ?? null;
  const groups = answers && category ? applicableGroups(catalog, answers.picked, Object.keys(answers.flow.categoryByLevel)) : null;
  const total = catalog.frameworks.reduce((n, f) => n + f.groups.reduce((m, g) => m + g.measures.length, 0), 0);
  const count = groups?.reduce((n, g) => n + g.measures.length, 0) ?? 0;
  const subject = category ? landing("mail.subjectCategory", { category }) : landing("mail.subject");
  const mail = `mailto:${legalEntity.email}?subject=${encodeURIComponent(subject)}`;
  return (
    <main id="content" tabIndex={-1} className="landing diagnosis-page">
      <section className="page-hero diagnosis" aria-labelledby="diagnosis-title">
        <div className="page-hero-copy diagnosis-copy">
          <PageTrail path="/ens-check" />
          <h1 id="diagnosis-title" className="landing-title">{t.rich("title", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")}</p>
          <dl className="diagnosis-scale">{(["low", "medium", "high"] as const).map((k) => <div key={k}><dt>{t(`scale.${k}.level`)}</dt><dd>{t(`scale.${k}.harm`)}</dd></div>)}</dl>
          <p className="lv-legend">{t("scale.source")}</p>
        </div>
        <CategoryQuestions onAnswers={setAnswers} onRestored={(a) => { setAnswers(a); setArrived(true); }} after={<a href="#result" className="landing-cta diagnosis-jump">{t("see", { count })}</a>} />
      </section>

      {groups && category ? <section ref={result} id="result" className="page-band diagnosis-result" aria-labelledby="result-title">
        <div className="page-band-copy">
          <h2 id="result-title" className="landing-h2">{t("result", { count, total })}</h2>
          <p className="product-body">{t.rich("category", { category, c: (chunks) => <strong lang="es">{chunks}</strong> })}</p>
          <p className="lv-legend">{t("note")}</p>
          <CopyButton text={asSheet([ens("measures.code"), ens("measures.measure"), t("rule")], groups)} label={t("copy")} />
        </div>
        <div className="diagnosis-groups">{groups.map((group) => (
          <details key={group.prefix} className="ens-group" open>
            <summary><span className="lv-code">{group.prefix}</span> <span lang="es">{group.title}</span> <span className="ens-count">{ens("measures.count", { count: group.measures.length })}</span></summary>
            <ul className="diagnosis-list">{group.measures.map((m) => <li key={m.code}>
              <a href={m.source} className="lv-code">{m.code}</a><span lang="es">{m.title}</span><span lang="es" className="diagnosis-rule">{m.rule}</span>
            </li>)}</ul>
          </details>
        ))}</div>
      </section> : null}

      <section className="landing-close landing-close-accent" aria-labelledby="diagnosis-close">
        <h2 id="diagnosis-close" className="landing-close-title">{t("close.title")}</h2>
        <div>
          <p className="landing-close-body">{t("close.body")}</p>
          <div className="landing-actions"><a href={mail} className="landing-cta">{landing("requestAccess")}</a></div>
          <p className="landing-close-mail">{legalEntity.email}</p>
        </div>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
