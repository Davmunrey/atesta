import pages from "@/content/pages.json";
import type messages from "../../messages/es.json";

/** The public site's own address: canonical links and the site map use it (security.txt names it too). */
export const ORIGIN = "https://atesta.cloud";
export type PageKey = keyof typeof messages.meta;
/** Every public page a search engine may list (landing-legal amendment A9). A private-link page is not here. */
export const SITE = pages as { path: string; key: PageKey }[];
