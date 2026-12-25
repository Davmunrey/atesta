"use client";

import { type AbstractIntlMessages, createTranslator, NextIntlClientProvider, useTimeZone, useTranslations } from "next-intl";
import { type ReactNode, useId } from "react";
import { LOCALE } from "@atesta/ui/i18n/locale";
import english from "../../messages/en.json";
import spanish from "../../messages/outgoing-es.json";

/** What an employee, an auditor or a client reads (english-only spec). Atesta itself is in English. */
export type OutgoingLanguage = "en" | "es";

/** The Spanish texts over the English ones, so a text that is missing reads in English and never as its key. */
function over(base: AbstractIntlMessages, top: AbstractIntlMessages): AbstractIntlMessages {
  return Object.fromEntries(Object.entries({ ...base, ...top }).map(([key, value]) => {
    const under = base[key];
    return [key, typeof value === "object" && typeof under === "object" ? over(under, value) : value];
  }));
}

const IN = {
  en: { locale: LOCALE, messages: english },
  es: { locale: "es", messages: over(english, spanish) as typeof english },
};

/** Its children speak that language, dates and numbers included. The caller marks the element with `lang`. */
export function InLanguage({ language, children }: { language: OutgoingLanguage; children: ReactNode }) {
  return <NextIntlClientProvider {...IN[language]} timeZone={useTimeZone()}>{children}</NextIntlClientProvider>;
}

/** Texts for something that leaves Atesta without being drawn on the page: a file or a message to copy. */
export const outgoing = (language: OutgoingLanguage) => createTranslator(IN[language]);

/** Which language a document is in. */
export function LanguageSelect({ label, value, onChange }: {
  label: string; value: OutgoingLanguage; onChange: (language: OutgoingLanguage) => void;
}) {
  const t = useTranslations("outgoing.names");
  const id = useId();
  return <span className="document-language"><label htmlFor={id}>{label}</label>
    <select id={id} className="field" value={value} onChange={(e) => onChange(e.target.value === "es" ? "es" : "en")}>
      {(["en", "es"] as const).map((l) => <option key={l} value={l}>{t(l)}</option>)}</select></span>;
}
