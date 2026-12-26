"use client";

import { fontVariables } from "@atesta/ui/fonts";
import { LANGUAGE } from "@atesta/ui/i18n/locale";
import messages from "../../messages/en.json";
import "./globals.css";

/** The root layout broke, and the texts' provider with it (launch-readiness spec, issue 772): nothing here depends on either. */
export default function GlobalError({ retry }: { error: unknown; retry: () => void }) {
  const t = messages.portal.broken;
  return (
    <html lang={LANGUAGE} className={fontVariables}>
      <body className="min-h-dvh bg-bg font-sans text-fg antialiased">
        <title>{messages.portal.title}</title>
        <main className="grid justify-items-start gap-4 p-6">
          <h1 className="page-title">{t.title}</h1>
          <p role="alert">{t.body}</p>
          <button type="button" className="button-primary" onClick={() => retry()}>{t.retry}</button>
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- the router may be what broke */}
          <p><a href="/" className="text-link underline">{t.back}</a></p>
        </main>
      </body>
    </html>
  );
}
