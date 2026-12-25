import type { MetadataRoute } from "next";
import { ORIGIN } from "@/lib/site";

export const dynamic = "force-static";

/** The console is for signed-in people. Private-link pages stay out with their own `noindex`, which a
 *  search engine only reads if it may open them. */
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", allow: "/", disallow: ["/app", "/auth", "/api"] }, sitemap: `${ORIGIN}/sitemap.xml` };
}
