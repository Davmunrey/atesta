import pages from "@/content/pages.json";
import type messages from "../../messages/en.json";

/** The public site's own address: canonical links and the site map use it (security.txt names it too). */
export const ORIGIN = "https://atesta.cloud";
export type PageKey = keyof typeof messages.meta;
/** Every public page a search engine may list (landing-legal amendment A9). A private-link page is not here. */
export const SITE = pages as { path: string; key: PageKey; /** The page above it: its breadcrumb (A11). */ parent?: string; /** Its own picture for a shared link, in `public/brand`. */ image?: string }[];

/** From the page under the home down to `path`, in order. */
export function trailTo(path: string): (typeof SITE)[number][] {
  const page = SITE.find((p) => p.path === path);
  if (!page) throw new Error(`${path} is not in content/pages.json`);
  return page.parent ? [...trailTo(page.parent), page] : [page];
}
