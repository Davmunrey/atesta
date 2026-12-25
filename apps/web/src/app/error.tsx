"use client";

import { useTranslations } from "next-intl";
import { PublicHeader } from "@/components/public-header";
import { PublicCard } from "@/components/public/public-card";
import { PublicFooter } from "@/components/public/public-footer";

/** A public page that broke (launch-readiness spec, issue 772), in the style of the page not found. */
export default function PublicError({ retry }: { error: unknown; retry: () => void }) {
  const t = useTranslations("broken");
  return (
    <div className="public-surface flex min-h-dvh flex-col bg-bg text-fg">
      <PublicHeader />
      <main id="content" tabIndex={-1} className="public-card-page">
        <PublicCard>
          <h1 className="page-title">{t("title")}</h1>
          <p role="alert">{t("body")}</p>
          <div><button type="button" className="button-primary" onClick={() => retry()}>{t("retry")}</button></div>
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a document load starts the page afresh */}
          <p><a href="/" className="text-link underline">{t("home")}</a></p>
        </PublicCard>
      </main>
      <PublicFooter />
    </div>
  );
}
