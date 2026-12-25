import { useLocale } from "next-intl";

export type NamedOption = { code: string; en?: string | null };

/** An option of an official list as a person reads it. Countries and currencies are ISO codes,
 *  named by the browser. */
export function useOptionName() {
  const locale = useLocale();
  return (option: NamedOption): { text: string } => {
    if (option.en) return { text: option.en };
    const iso = option.code.split(":").at(-1)!;
    const name = new Intl.DisplayNames(locale, { type: iso.length === 2 ? "region" : "currency" }).of(iso);
    return { text: name && name !== iso ? `${name} (${iso})` : iso };
  };
}

/** The title of catalog content in the reader's language. */
export function useTitle() {
  return (x: { title_es: string; title_en: string }) => x.title_en;
}
