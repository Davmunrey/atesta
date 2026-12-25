import type { MetadataRoute } from "next";
import { ORIGIN, SITE } from "@/lib/site";

export const dynamic = "force-static";

export default function sitemap(): MetadataRoute.Sitemap {
  return SITE.map(({ path }) => ({ url: new URL(path, ORIGIN).href }));
}
