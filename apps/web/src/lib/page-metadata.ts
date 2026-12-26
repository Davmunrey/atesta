import type { Metadata } from "next";
import messages from "../../messages/en.json";
import { SITE } from "./site";

/** The picture beside a shared link (launch-readiness spec, issue 801), drawn by scripts/share-image.ts. */
const picture = (name: string, says: string) => ({ url: `/brand/${name}.png`, width: 1200, height: 630, alt: `${messages.brand.name}. ${says}` });

/** A page's title, description and canonical address (A9). Only for server files: a client one would
 *  carry the messages twice. */
export function pageMetadata(path: string): Metadata {
  const page = SITE.find((p) => p.path === path);
  if (!page) throw new Error(`${path} is not in content/pages.json`);
  const { title, description } = messages.meta[page.key];
  // A page with its own picture shows its title there; the rest share the home's headline.
  const image = page.image ? picture(page.image, title) : picture("share", messages.landing.headline.replace(/<\/?hl>/g, ""));
  return { title, description, alternates: { canonical: path }, openGraph: { title, description, url: path, siteName: messages.brand.name, locale: "en_GB", type: "website", images: [image] }, twitter: { card: "summary_large_image", title, description, images: [image] } };
}
