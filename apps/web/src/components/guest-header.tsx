"use client";

import { useTranslations } from "next-intl";
import { BrandMark } from "@atesta/ui/brand-mark";
import { LocaleSwitcher } from "@atesta/ui/locale-switcher";

/** The header for someone who came to do one task through a link: who runs the page and the language. */
export function GuestHeader() {
  const t = useTranslations();
  return <header className="document-header">
    <a href="#content" className="skip-link">{t("app.skipContent")}</a>
    {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a document load, as in the public header */}
    <a href="/" className="brand-lockup" aria-label={t("cookies.home", { brand: t("brand.name") })}><BrandMark /><span className="brand-word">{t("brand.name")}</span></a>
    <LocaleSwitcher />
  </header>;
}
