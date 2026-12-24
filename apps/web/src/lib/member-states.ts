/**
 * EU Member States as the Publications Office codes them (ISO 3166-1 alpha-3). `region` is the
 * alpha-2 code Intl.DisplayNames takes. `lang` marks a measure's official title; a state that
 * publishes in several languages has "" (unknown, in HTML), because the source does not say which.
 */
const MEMBER_STATES: Record<string, { region: string; lang: string }> = {
  AUT: { region: "AT", lang: "de" }, BEL: { region: "BE", lang: "" }, BGR: { region: "BG", lang: "bg" }, CYP: { region: "CY", lang: "" },
  CZE: { region: "CZ", lang: "cs" }, DEU: { region: "DE", lang: "de" }, DNK: { region: "DK", lang: "da" }, ESP: { region: "ES", lang: "es" },
  EST: { region: "EE", lang: "et" }, FIN: { region: "FI", lang: "" }, FRA: { region: "FR", lang: "fr" }, GRC: { region: "GR", lang: "el" },
  HRV: { region: "HR", lang: "hr" }, HUN: { region: "HU", lang: "hu" }, IRL: { region: "IE", lang: "" }, ITA: { region: "IT", lang: "it" },
  LTU: { region: "LT", lang: "lt" }, LUX: { region: "LU", lang: "" }, LVA: { region: "LV", lang: "lv" }, MLT: { region: "MT", lang: "" },
  NLD: { region: "NL", lang: "nl" }, POL: { region: "PL", lang: "pl" }, PRT: { region: "PT", lang: "pt" }, ROU: { region: "RO", lang: "ro" },
  SVK: { region: "SK", lang: "sk" }, SVN: { region: "SI", lang: "sl" }, SWE: { region: "SE", lang: "sv" },
};

export const titleLang = (country: string): string => MEMBER_STATES[country]?.lang ?? "";

export function countryName(country: string, locale: string): string {
  const region = MEMBER_STATES[country]?.region;
  return (region && new Intl.DisplayNames([locale], { type: "region" }).of(region)) || country;
}
