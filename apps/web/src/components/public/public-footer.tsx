"use client";

import { useTranslations } from "next-intl";
import { legalEntity } from "@/content/legal-entity";
import { BrandMark } from "@atesta/ui/brand-mark";
import { CHECKS, DOCS, FRAMEWORKS, LINKS, PAGES } from "./site-map";

/** The public footer (A3): a full map of the public site on ink, with the honest proof. Plain
 *  anchors, so navigations are document loads that View Transitions can morph. */
export function PublicFooter() {
  const t = useTranslations("public");
  const brand = useTranslations("brand");
  const legal = useTranslations("footer");
  const cookies = useTranslations("cookies");
  const service = useTranslations("status");
  return <footer className="public-footer">
    <div className="public-footer-inner">
      <div className="public-footer-brand">
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a document load lets View Transitions morph the page (A3) */}
        <a href="/" className="brand-lockup public-footer-lockup"><BrandMark /><span className="brand-word">{brand("name")}</span></a>
        <p>{brand("tagline")}</p>
        <p>{brand("say")}</p>
        <p>{t("footer.tagline")}</p>
        <p><a href={`mailto:${legalEntity.email}`} className="public-footer-link">{legalEntity.email}</a></p>
      </div>
      <nav className="public-footer-map" aria-label={legal("label")}>
        { }
        <div><h2>{t("footer.product")}</h2><ul>{PAGES.product ? <li><a href="/product">{t("nav.product")}</a></li> : null}<li><a href="/audit-rehearsal">{t("nav.items.rehearsal.title")}</a></li>
          {LINKS.map((l) => <li key={l.key}><a href={l.href}>{t(`nav.${l.key}`)}</a></li>)}<li><a href="/auditors">{t("nav.items.auditors.title")}</a></li></ul></div>
        <div><h2>{t("nav.frameworks")}</h2><ul>{FRAMEWORKS.map((f) => <li key={f.key}><a href={f.href}>{t(`nav.names.${f.key}`)}</a></li>)}</ul></div>
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a document load, as every public link */}
        <div><h2>{t("footer.tools")}</h2><ul>{CHECKS.map((c) => <li key={c.href}><a href={c.href}>{t("nav.selfCheck", { name: t(`nav.names.${c.key}`) })}</a></li>)}<li><a href="/ens-check">{t("nav.diagnosis")}</a></li><li><a href="/frameworks">{t("nav.compare")}</a></li><li><a href="/verify">{t("footer.verify")}</a></li></ul></div>
        <div><h2>{t("footer.resources")}</h2><ul>{DOCS.map((d) => <li key={d.key}><a href={d.href}>{t(`nav.items.${d.key}.title`)}</a></li>)}<li><a href="/status">{service("title")}</a></li><li><a href="/contact">{t("footer.contact")}</a></li></ul></div>
        <div><h2>{t("footer.legal")}</h2><ul>
          <li><a href="/legal-notice">{legal("notice")}</a></li><li><a href="/privacy">{legal("privacy")}</a></li><li><a href="/terms">{legal("terms")}</a></li><li><a href="/cookies">{cookies("title")}</a></li></ul></div>
      </nav>
    </div>
  </footer>;
}
