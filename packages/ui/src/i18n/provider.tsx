"use client";

import { type AbstractIntlMessages, NextIntlClientProvider } from "next-intl";
import { type ReactNode, useSyncExternalStore } from "react";
import { LOCALE } from "./locale";

const noSubscription = () => () => {};
const browserTimeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;
// The export is prerendered in UTC; React re-renders after hydration with the browser's time zone.
const prerenderedTimeZone = () => "UTC";

/** Each app passes its own messages (AGENTS.md, i18n). */
export function I18nProvider({ messages, children }: { messages: AbstractIntlMessages; children: ReactNode }) {
  const timeZone = useSyncExternalStore(noSubscription, browserTimeZone, prerenderedTimeZone);
  return (
    <NextIntlClientProvider locale={LOCALE} messages={messages} timeZone={timeZone}>
      {children}
    </NextIntlClientProvider>
  );
}
