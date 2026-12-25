import { useLocale } from "next-intl";

export type NamedOption = { code: string; es?: string | null; en?: string | null };

/** An option of an official list as a person reads it. Countries and currencies are ISO codes,
 *  named by the browser; a name the source has only in English is marked as such. */
export function useOptionName() {
  const locale = useLocale();
  return (option: NamedOption): { text: string; lang?: "en" } => {
    if (locale === "es" && option.es) return { text: option.es };
    if (option.en) return { text: option.en, lang: locale === "en" ? undefined : "en" };
    const iso = option.code.split(":").at(-1)!;
    const name = new Intl.DisplayNames(locale, { type: iso.length === 2 ? "region" : "currency" }).of(iso);
    return { text: name && name !== iso ? `${name} (${iso})` : iso };
  };
}

/** The title of catalog content in the reader's language. */
export function useTitle() {
  const english = useLocale() === "en";
  return (x: { title_es: string; title_en: string }) => english ? x.title_en : x.title_es;
}
