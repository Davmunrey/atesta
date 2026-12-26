"use client";

import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { Icon } from "@atesta/ui/icons";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { CopyButton } from "@/components/copy-button";
import { legalEntity } from "@/content/legal-entity";
import type { SelfCheck } from "@/lib/catalog/frameworks";
import { PageTrail } from "./page-trail";
import { type Answers, ShowOrMissing } from "./show-or-missing";

/** /frameworks/<slug>/self-check (landing-legal amendment A10): could you show it, reference by reference, with the
 *  titles and the evidence of the pack's own guides. The same component for every framework (rule 9). It lists
 *  what is missing and never scores; the answers live in this component only. */
export function SelfCheckPage({ check }: { check: SelfCheck }) {
  const t = useTranslations("selfCheck");
  const r = useTranslations("rehearsal.try");
  const pages = useTranslations("frameworkPages");
  const landing = useTranslations("landing");
  const name = useTranslations("public.nav.names")(check.key as "nis2");
  const [answers, setAnswers] = useState<Answers>({});
  const list = useRef<HTMLDivElement>(null);
  const { questions, total } = check;
  const missing = questions.filter((q) => answers[q.code] === "missing");
  const answered = Object.keys(answers).length;
  const restart = () => { setAnswers({}); list.current?.querySelector("input")?.focus(); };
  // "6.2" alone is a date or a number to a spreadsheet; with the framework's name in front it stays text.
  const sheet = [[t("code"), t("subject"), t("evidence")], ...missing.map((q) => [`${name.replace("\u00a0", " ")} ${q.code}`, q.title, q.evidence])].map((row) => row.join("\t")).join("\n");
  const mail = `mailto:${legalEntity.email}?subject=${encodeURIComponent(pages("subject", { name }))}`;
  return (
    <main id="content" tabIndex={-1} className="landing self-check-page">
      <section className="page-hero diagnosis" aria-labelledby="check-title">
        <div className="page-hero-copy diagnosis-copy">
          <PageTrail path={`${check.href}/self-check`} />
          <h1 id="check-title" className="landing-title">{t.rich("title", { name, hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub", { count: questions.length })}</p>
          <p className="lv-legend self-check-note">{t("note", { asked: questions.length, total })}</p>
          <p><a href={`${check.href}#requirements`} className="landing-signin">{t("all", { total })}</a></p>
        </div>
        <div ref={list} className="rehearsal-try">
          <ShowOrMissing name="check" items={questions.map((q) => ({ code: q.code, text: q.title, detail: <>{t("show")} {q.evidence}</> }))} answers={answers} onAnswer={(code, answer) => setAnswers((before) => ({ ...before, [code]: answer }))} />
          <div className="rehearsal-result">
            {/* Only the count is announced: the list would be read whole after each answer. */}
            <div role="status">
              <p><strong>{r("progress", { answered, total: questions.length, missing: missing.length })}</strong></p>
              {answered === questions.length && missing.length === 0 ? <p>{t("clear", { rest: total - questions.length })}</p> : null}
            </div>
            {missing.length > 0 ? <><p className="story-card-label">{t("plan")}</p>
              <ul>{missing.map((q) => <li key={q.code}><Icon name="plan" size={18} /><span><span className="lv-code">{q.code}</span> {q.evidence}</span></li>)}</ul></> : null}
          </div>
          {missing.length > 0 ? <CopyButton text={sheet} label={t("copy")} /> : null}
          {answered > 0 ? <button type="button" className="landing-signin" onClick={restart}>{r("again")}</button> : null}
        </div>
      </section>

      <section className="landing-close landing-close-accent" aria-labelledby="check-close">
        <h2 id="check-close" className="landing-close-title">{t("close.title")}</h2>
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
