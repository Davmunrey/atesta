"use client";

import { useTranslations } from "next-intl";
import { Breadcrumbs } from "@atesta/ui/page-frame";
import { trailTo } from "@/lib/site";

/** Where a public page sits, from the home (landing-legal amendment A11). The same steps go to search engines as
 *  data (`lib/structured-data.ts`). */
export function PageTrail({ path }: { path: string }) {
  const t = useTranslations("public.crumbs");
  const trail = trailTo(path);
  return <Breadcrumbs plain crumbs={[{ label: t("home"), href: "/" }, ...trail.map((p, i) => ({ label: t(p.key as "ens"), href: i === trail.length - 1 ? undefined : p.path }))]} />;
}
