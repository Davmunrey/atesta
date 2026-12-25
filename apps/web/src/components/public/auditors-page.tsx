"use client";

import { useTranslations } from "next-intl";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { BrandMark } from "@atesta/ui/brand-mark";
import { DossierView } from "@/components/landing/moment-views";
import { PageIndex } from "@/components/public/page-index";

const POINTS = ["p1", "p2", "p3"] as const;
const CAN = ["c1", "c2", "c3"] as const;
const CANNOT = ["x1", "x2", "x3"] as const;

/** /auditors (landing-legal amendment A9, issue 712): what the external auditor's role reads, asks and cannot
 *  do, as `rbac.md` and `auditor-questions.md` say. */
export function AuditorsPage() {
  const t = useTranslations("auditors");
  return (
    <main id="content" tabIndex={-1} className="landing auditors-page">
      <section className="page-hero" aria-labelledby="auditors-title">
        <div className="page-hero-copy">
          <h1 id="auditors-title" className="landing-title">{t.rich("title", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")}</p>
          <div className="landing-actions"><a href="/contact" className="landing-cta">{t("contact")}</a></div>
        </div>
        <PageIndex items={[{ id: "access", label: t("how.title") }, { id: "permissions", label: t("access.title") }, { id: "judgement", label: t("judge.title") }]} />
      </section>

      <section id="access" className="page-band" aria-labelledby="access-title">
        <h2 id="access-title" className="landing-h2">{t("how.title")}</h2>
        <ul className="landing-steps">{POINTS.map((k) => <li key={k}>
          <h3 className="landing-step-title">{t(`how.${k}.title`)}</h3>
          <p className="landing-step-body">{t(`how.${k}.body`)}</p>
        </li>)}</ul>
      </section>

      <section id="permissions" className="page-band framework-split" aria-labelledby="permissions-title">
        <h2 id="permissions-title" className="landing-h2">{t("access.title")}</h2>
        <div className="sec-lists">
          <div><h3 className="sec-list-title">{t("access.can")}</h3><ul className="product-points">{CAN.map((k) => <li key={k}>{t(`access.${k}`)}</li>)}</ul></div>
          <div><h3 className="sec-list-title">{t("access.cannot")}</h3><ul className="product-points sec-never-list">{CANNOT.map((k) => <li key={k}>{t(`access.${k}`)}</li>)}</ul></div>
        </div>
      </section>

      <section id="judgement" className="page-band framework-split" aria-labelledby="judgement-title">
        <div className="page-band-copy">
          <h2 id="judgement-title" className="landing-h2">{t("judge.title")}</h2>
          <p className="product-body">{t("judge.body")}</p>
          <p className="product-body">{t.rich("judge.copy", { link: (chunks) => <a href="/verify" className="text-link underline">{chunks}</a> })}</p>
        </div>
        <div className="product-view"><DossierView /></div>
      </section>

      <section className="landing-close" aria-labelledby="auditors-close">
        <BrandMark className="landing-close-seal" />
        <h2 id="auditors-close" className="landing-close-title">{t("close")}</h2>
        <a href="/contact" className="landing-cta landing-cta-ink">{t("contact")}</a>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}
