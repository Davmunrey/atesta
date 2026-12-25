import type { Metadata } from "next";
import messages from "../../messages/en.json";
import { SITE } from "./site";

/** A page's title, description and canonical address (A9). Only for server files: a client one would
 *  carry the messages twice. */
export function pageMetadata(path: string): Metadata {
  const page = SITE.find((p) => p.path === path);
  if (!page) throw new Error(`${path} is not in content/pages.json`);
  const { title, description } = messages.meta[page.key];
  return { title, description, alternates: { canonical: path }, openGraph: { title, description, url: path, siteName: messages.brand.name, locale: "en_GB", type: "website" } };
}
