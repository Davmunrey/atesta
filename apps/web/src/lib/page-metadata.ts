import type { Metadata } from "next";
import messages from "../../messages/en.json";
import { SITE } from "./site";

/** The picture beside a shared link (launch-readiness spec, issue 801), drawn by scripts/share-image.ts. */
const image = { url: "/brand/share.png", width: 1200, height: 630, alt: `${messages.brand.name}. ${messages.landing.headline.replace(/<\/?hl>/g, "")}` };

/** A page's title, description and canonical address (A9). Only for server files: a client one would
 *  carry the messages twice. */
export function pageMetadata(path: string): Metadata {
  const page = SITE.find((p) => p.path === path);
  if (!page) throw new Error(`${path} is not in content/pages.json`);
  const { title, description } = messages.meta[page.key];
  return { title, description, alternates: { canonical: path }, openGraph: { title, description, url: path, siteName: messages.brand.name, locale: "en_GB", type: "website", images: [image] }, twitter: { card: "summary_large_image", title, description, images: [image] } };
}
