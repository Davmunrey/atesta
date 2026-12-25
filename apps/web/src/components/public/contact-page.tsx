"use client";

import { useTranslations } from "next-intl";
import { legalEntity, SECURITY_EMAIL } from "@/content/legal-entity";

/** Where each reason goes. */
const REASONS = [
  { key: "demo", email: legalEntity.email, href: null },
  { key: "customer", email: legalEntity.email, href: "/ayuda" },
  { key: "security", email: SECURITY_EMAIL, href: "/.well-known/security.txt" },
  { key: "privacy", email: legalEntity.email, href: "/privacidad" },
] as const;

/** /contacto (landing-legal amendment A9, issue 713): four reasons to write, each with its channel. A customer gets
 *  a reply in one working day (owner, 2026-12-25); the other reasons promise no time. */
export function ContactPage() {
  const t = useTranslations("contacto");
  const service = useTranslations("status");
  return (
    <main id="content" tabIndex={-1} className="landing contact-page">
      <section className="page-hero page-hero-wide" aria-labelledby="contacto-title">
        <div className="page-hero-copy">
          <h1 id="contacto-title" className="landing-title">{t.rich("title", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")}</p>
        </div>
        <ul className="contact-reasons" aria-label={t("reasons")}>{REASONS.map(({ key, email, href }) => <li key={key} id={key}>
          <h2 className="landing-step-title">{t(`${key}.title`)}</h2>
          <p className="landing-step-body">{t(`${key}.body`)}</p>
          {key === "customer" ? <p className="landing-step-body"><strong>{t("customer.reply")}</strong> <a href="/estado" className="landing-signin">{service("title")}</a></p> : null}
          <p className="contact-channel">{href && key === "customer" ? <a href={href} className="landing-signin">{t(`${key}.link`)}</a> : null}
            <a href={`mailto:${email}?subject=${encodeURIComponent(t(`${key}.subject`))}`} className="contact-mail">{email}</a>
            {href && key !== "customer" ? <a href={href} className="landing-signin">{t(`${key}.link`)}</a> : null}</p>
        </li>)}</ul>
      </section>
      <section className="page-band framework-split" aria-labelledby="contacto-equipo">
        <h2 id="contacto-equipo" className="landing-h2">{t("staff.title")}</h2>
        <p className="product-body">{t("staff.body")}</p>
      </section>
    </main>
  );
}
