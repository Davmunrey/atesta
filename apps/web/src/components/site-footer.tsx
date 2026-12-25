"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

export function SiteFooter() {
  const t = useTranslations();
  return (
    <footer className="site-footer">
      <span>{t("brand.name")} · {t("footer.readiness")}</span>
      <nav aria-label={t("footer.label")}>
        <Link href="/legal-notice" className="underline">{t("footer.notice")}</Link>
        <Link href="/privacy" className="underline">{t("footer.privacy")}</Link>
        <Link href="/terms" className="underline">{t("footer.terms")}</Link>
        <Link href="/cookies" className="underline">{t("cookies.title")}</Link>
      </nav>
    </footer>
  );
}
